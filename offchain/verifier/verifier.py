"""SaveSail verifier (PRD §7.2): period attestation payload + report from committed data.

Statistics are research/measure.py's functions, called on the committed (rounded) data, so the
verifier and the simulator are one implementation.

CLI: python3 verifier.py DATA_DIR CHAIN.json ENVELOPE.json OUT_DIR
  CHAIN.json: {"period": p, "groups_per_period": 60, "status": [byte per group], "snap_ops": hex,
               "snap_ctrl": hex, "prev_outcomes": [o0, ...], "price_micro_per_t": 750000000}
  OUT_DIR/payload_<p>.json (AttestationPayload fields), OUT_DIR/report_<p>.json (report_hash preimage)

Envelope "mode": "standard" (default) trains the baseline on pre-installation data (training.csv, PRD C16);
"newbuild" (C28) needs no training data: the SFOC curve is calibrated on the campaign hours, the baseline is
cross-fitted on the campaign's own OFF hours and the bound is the design-based interval (measure.newbuild_interval).

Envelope "sail" (C30-C32, v0.9.7) turns on net settlement: the sealed sail-feeder meter (power_<g>.csv, signed in
power_<g>.json with the meter key) gives the sail's electric power, the verifier deducts the generator fuel for it and
the stopped-sail air drag (measure.net_bound_kw, committed ranges, independent wind) and adds the deemed saving of
undeclared stops, then signs the rate whose settlement value is gross minus that (measure.net_rate). Without "sail"
the payload is the gross estimate (v0.9.6).
"""
import csv
import hashlib
import json
import os
import sys

import numpy as np
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "research"))
sys.path.insert(0, os.path.join(HERE, "..", "synth"))
import measure as m  # noqa: E402
from synth import DRAFT_REF_M, NO_OFF, merkle_root  # noqa: E402

FORMAT_VERSION = 1
MIN_TEST_GROUPS = 30
OUT_PAYER, OUT_INV = 1, 2
REQUIRED = ("speed_kn", "draft_m", "wind_ms", "wind_rel_deg", "hs_m", "shaft_kw", "fuel_kg")
STOPPED = ("OFF", "LOW")  # controller states of a stopped sail: OFF stands upright, LOW lowered flat (tilting sails)


def hour_pos(h, L):
    """Position of an hour in its L-hour block."""
    return np.asarray(h) % L


def read_csv(path):
    with open(path) as f:
        rows = list(csv.reader(f))
    return rows[0], rows[1:]


def lines_of(path):
    with open(path) as f:
        return f.read().splitlines()[1:]


def cols(header, rows, names, dtype=float):
    ix = [header.index(n) for n in names]
    return [np.array([dtype(r[i]) for r in rows]) for i in ix]


def acc_next(acc: bytes, group: int, root: bytes) -> bytes:
    return hashlib.sha256(acc + group.to_bytes(4, "little") + root).digest()


def status_unpack(b):
    return b & 0x07, (b >> 3) & 0x07, bool(b & 0x80)


class Verifier:
    def __init__(self, data_dir, envelope):
        self.dir = data_dir
        self.env = envelope
        self.c = dict(m.BASE, **envelope["model"])
        h, rows = read_csv(os.path.join(data_dir, "independent.csv"))
        hour, vind, uref, thref, href = cols(h, rows, ["hour", "speed_ind_kn", "wind_ms_ref", "wind_rel_deg_ref", "hs_m_ref"])
        self.ind = {int(t): (a, b, cc, d) for t, a, b, cc, d in zip(hour, vind, uref, thref, href)}
        self.key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(envelope["meter_public_key"]))
        self.sail = envelope.get("sail")
        self.nb = envelope.get("mode", "standard") == "newbuild"
        if self.nb:
            self._engine()
            self.kn, self.beta, self.model_coef = None, None, []
        else:
            self._train()

    def ind_cols(self, hours):
        a = np.array([self.ind[int(t)] for t in hours])
        return a[:, 0], a[:, 1] * np.cos(np.radians(a[:, 2])), a[:, 3], a[:, 1], a[:, 2]

    def _engine(self):
        """Engine shop-test curve (hash fixed in the envelope) and MCR (PRD C13, C22)."""
        path = os.path.join(self.dir, "engine_curve.csv")
        if self.env.get("engine_curve_sha256") and hashlib.sha256(open(path, "rb").read()).hexdigest() != self.env["engine_curve_sha256"]:
            raise SystemExit("engine curve differs from the envelope")
        eh, erows = read_csv(path)
        loads, vals = cols(eh, erows, ["load", "sfoc_rel"])
        self.shop = m.shop_curve(loads, vals)
        self.mcr = float(self.env["mcr_kw"])

    # ------------------------------------------------------------ training: model, placebo inputs, SFOC curve
    def _train(self):
        c = self.c
        h, rows = read_csv(os.path.join(self.dir, "training.csv"))
        hour, draft, fuel, shaft = cols(h, rows, ["hour", "draft_m", "fuel_kg", "shaft_kw"])
        hour = hour.astype(int)
        self.train_hours = hour
        if len(hour) < self.env["min_training_h"] * (1 - self.env["max_missing"]):
            raise SystemExit("training data below the campaign precondition (PRD C16)")
        V, Uh, Hs, _, _ = self.ind_cols(hour)
        D = draft / DRAFT_REF_M
        idx = np.arange(len(hour))
        self._engine()  # shop-test curve and MCR -> fuel/shaft calibration on the training hours
        self.ab = m.calibrate_sfoc(fuel, shaft, self.mcr, idx, self.shop)
        F = self.est_fuel(fuel, shaft)
        y = np.log(F)
        self.kn, self.beta = m.fit(c["model"], V, D, Uh, Hs, y, idx)
        # cross-fitted out-of-sample predictions on the full training timeline (missing hours weight 0)
        t0 = int(self.env["train_h"])
        L, G, K = c["L"], c["G"], c["pcf_k"]
        A, P, wt = np.zeros(t0), np.ones(t0), np.zeros(t0)
        fold = np.minimum((np.arange(t0) // (L * G)) * K // max(t0 // (L * G), 1), K - 1)
        for k in range(K):
            ev = fold[hour] == k
            kn, b = m.fit(c["model"], V, D, Uh, Hs, y, np.flatnonzero(~ev))
            P[hour[ev]] = m.predict(c["model"], kn, b, V[ev], D[ev], Uh[ev], Hs[ev])
        A[hour] = F
        wt[hour] = m.trans_weight(hour % L, c["trans"])  # C19 exclusion after each switch (may exceed one hour)
        self.placebo = (A, P, wt)
        # lengthened exclusion used when the campaign carryover check fires (C19 v0.9.6): one more whole hour
        self.placebo_x = (A, P, wt * (hour_pos(np.arange(t0), L) >= np.floor(c["trans"]) + 1))
        self.model_coef = [float(x) for x in self.beta]

    def pred(self, r, V, Uh, Hs):
        """Sail-free fuel prediction for one group's hours."""
        if self.nb:
            return self.nb_P[r["g"]]
        return m.predict(self.c["model"], self.kn, self.beta, V, r["D"], Uh, Hs)

    def _newbuild_fit(self, recs, unpaired, ng_all):
        """Newbuild mode (C28): SFOC calibration on every campaign hour with data (common to ON and OFF), baseline
        cross-fitted on the included groups' OFF hours without each block's transition hour, folds of contiguous groups."""
        c, K = self.c, self.c["pcf_k"]
        items = sorted(recs + unpaired, key=lambda r: r["g"])
        hour = np.concatenate([r["hour"] for r in items]).astype(int)
        fuel, shaft = np.concatenate([r["fuel"] for r in items]), np.concatenate([r["shaft"] for r in items])
        D = np.concatenate([r["D"] for r in items])
        g = np.concatenate([np.full(r["hour"].size, r["g"]) for r in items])
        rec_g = {r["g"] for r in recs}
        off = np.concatenate([r["off"] if r["g"] in rec_g else np.zeros(r["hour"].size, bool) for r in items])
        self.ab = m.calibrate_sfoc(fuel, shaft, self.mcr, np.arange(hour.size), self.shop)
        F = self.est_fuel(fuel, shaft)
        V, Uh, Hs, _, _ = self.ind_cols(hour)
        train = off & (hour % c["L"] != 0) & (m.trans_weight(hour % c["L"], c["trans"]) >= 1)  # no transition minutes
        P = m.cross_fit_off(F, V, D, Uh, Hs, train, (g * K) // ng_all, c["model"], K)
        self.nb_P = {int(k): P[g == k] for k in np.unique(g)}

    def camp_pos(self, hour):
        """Position of each campaign hour in its block (blocks start at train_h)."""
        return hour_pos(np.asarray(hour) - int(self.env["train_h"]), self.c["L"])

    def carryover(self, recs):
        """C19 v0.9.6 carryover check (Bojinov et al. 2023): inside OFF blocks, log(actual/predicted) of the first
        measured hour minus that of the rest, per included group; t below -carry_z means the sail's effect outlasts the
        exclusion. Same statistic as research/measure.py carry_t (lit_check.py: flags a 20-minute lag 99.75% of the time,
        no lag 0%)."""
        c = self.c
        fp = int(np.argmax(m.trans_weight(np.arange(c["L"]), c["trans"]) > 0))
        d = []
        for r in recs:
            off, first = r["off"], self.camp_pos(r["hour"]) == fp
            a = [(x * r["w"] * off * k).sum() for k in (first, ~first) for x in (r["F"], r["P"])]
            if min(a) > 0:
                d.append(np.log(a[0] / a[1]) - np.log(a[2] / a[3]))
        d = np.array(d)
        t = float(d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))) if len(d) > 2 else 0.0
        hit = len(d) >= MIN_TEST_GROUPS and t < -c["carry_z"]
        return dict(t=round(t, 4), groups=int(len(d)), flagged=bool(hit),
                    exclusion_h=float(np.floor(c["trans"]) + 1) if hit else float(c["trans"]))

    def power(self, g):
        """Sealed sail-feeder meter readings of group g (C30): {hour: kW} or None when missing or not validly signed."""
        path = os.path.join(self.dir, f"power_{g}.csv")
        if not os.path.exists(path) or not os.path.exists(os.path.join(self.dir, f"power_{g}.json")):
            return None
        lines = lines_of(path)
        meta = json.load(open(os.path.join(self.dir, f"power_{g}.json")))
        digest = hashlib.sha256(g.to_bytes(4, "little") + "\n".join(lines).encode()).digest()
        try:
            self.key.verify(bytes.fromhex(meta["sig"]), digest)
        except (InvalidSignature, KeyError, ValueError):
            return None
        if digest.hex() != meta.get("digest"):
            return None
        out = {}
        for ln in lines:
            h, kw = ln.split(",")
            out[int(h)] = float(kw)
        return out

    def est_fuel(self, fuel, shaft):
        """Fuel the estimator uses (C22): torque-meter shaft power through the calibrated SFOC curve."""
        return m.shaft_fuel(shaft, self.mcr, self.ab, self.shop) if self.c["fuel_src"] == "shaft" else fuel

    # ------------------------------------------------------------ one period
    def attest(self, chain):
        c, env = self.c, self.env
        p, gpp = int(chain["period"]), int(chain["groups_per_period"])
        status = chain["status"]
        L, G = c["L"], c["G"]
        prev = list(chain.get("prev_outcomes", []))
        rng_seed = int.from_bytes(hashlib.sha256(bytes.fromhex(chain["snap_ops"]) + p.to_bytes(2, "little")).digest()[:8],
                                  "little")
        # data commitments: recompute both accumulators and compare with the chain snapshot (acceptance 3)
        acc = [b"\x00" * 32, b"\x00" * 32]
        for g in range((p + 1) * gpp):
            for k, name in enumerate(("ops", "ctrl")):
                acc[k] = acc_next(acc[k], g, merkle_root(lines_of(os.path.join(self.dir, f"{name}_{g}.csv"))))
        if acc[0].hex() != chain["snap_ops"] or acc[1].hex() != chain["snap_ctrl"]:
            raise SystemExit("data accumulator does not match the chain snapshot; no payload (PRD 7.2-10 3)")

        groups = range((p + 1) * gpp)
        recs, excluded, report_groups, unpaired = [], {}, [], []
        meter_ok = True
        payer_miss = inv_miss = override_below = 0  # override_below stays 0 since v0.9.6 (C17: folds are not refusals)
        folds = []
        kg_on = kg_miss_payer = kg_miss_inv = 0.0
        # net settlement terms over every group whose ON fuel enters kg_on (C30-C32): cumulative, like the rate
        W_all = kwh_all = 0.0
        drag_rows, stop_rows, stops = [], [], []
        pw_hours = pw_mismatch = 0
        conflicts = []
        prev_off = True  # the block before the campaign is the ship without the sail: treat as a switch
        off_blocks = off_ok = 0
        observed = expected = 0
        for g in groups:
            off, missing, resolved = status_unpack(status[g])
            per = g // gpp
            h, rows = read_csv(os.path.join(self.dir, f"ops_{g}.csv"))
            ch, crows = read_csv(os.path.join(self.dir, f"ctrl_{g}.csv"))
            if any(name not in h for name in REQUIRED):
                rows = []  # a required input column is missing: every hour of the group counts as missing (C16)
            else:
                ix = [h.index(name) for name in REQUIRED]
                rows = [r for r in rows if all(r[i].strip() for i in ix)]
                h = h
            meter = json.load(open(os.path.join(self.dir, f"meter_{g}.json")))
            digest = hashlib.sha256("\n".join(r[-1] for r in rows).encode()).digest()
            try:
                self.key.verify(bytes.fromhex(meter["meter_sig"]), digest)
                sig_ok = digest.hex() == meter["meter_digest"]
            except InvalidSignature:
                sig_ok = False
            if not rows:
                h = ["hour", "group", "block", "w", *REQUIRED]
            hour, blk, w, vlog, draft, uo, tho, hso, shaft, fuel = cols(
                h, rows, ["hour", "block", "w", "speed_kn", "draft_m", "wind_ms", "wind_rel_deg", "hs_m", "shaft_kw", "fuel_kg"])
            hour, blk = hour.astype(int), blk.astype(int)
            cmd = {int(r[0]): r[3] for r in crows}
            state = {int(r[0]): r[4] for r in crows}
            override = {int(r[0]): r[6] == "1" for r in crows}
            code = {int(r[0]): r[6] for r in crows}
            ctrl_kw = {int(r[0]): float(r[5]) for r in crows}
            gh = L * G
            # settlement weights (C31 v0.9.7): every ON hour counts in full except the transition minutes right after an
            # OFF -> ON switch (the estimator's weights `w` stay as they are)
            blk_cmd = {}
            for t, v in sorted(cmd.items()):
                blk_cmd.setdefault((t - int(env["train_h"])) // L % G, v)
            first_off = {b: (blk_cmd.get(b - 1, "OFF") == "OFF") if b else prev_off for b in range(G)}
            prev_off = blk_cmd.get(G - 1, "ON") == "OFF"
            w_kg = np.where(np.array([first_off[int(b)] and cmd.get(int(t)) == "ON" for t, b in zip(hour, blk)], bool)
                            if len(hour) else np.zeros(0, bool), w, 1.0)
            kw = self.power(g) if self.sail else None
            if self.sail and per == p and kw is None and not missing:
                meter_ok = False  # sail-feeder meter missing or not validly signed: meter bit, adverse to the payer
            if per == p:
                expected += gh
                observed += len(rows)
                meter_ok &= sig_ok
            is_off = np.array([cmd[t] == "OFF" for t in hour], bool)
            on_state = np.array([state[t] == "ON" for t in hour], bool)
            # OFF compliance from the controller log (all hours, not only rows with data)
            viol = False
            if off != NO_OFF:
                off_hours = [t for t, v in cmd.items() if v == "OFF"]
                ok_blk = all(state[t] in STOPPED for t in off_hours)
                viol = not ok_blk
                if per == p:
                    off_blocks += 1
                    off_ok += ok_blk
            if self.sail and kw is not None:
                sb = float(self.sail["standby_max_kw"])
                hot = [t for t, v in cmd.items() if v == "OFF" and kw.get(t, 0.0) > sb and state[t] in STOPPED]
                if hot:  # the feeder meter sees the sail running while its own log says stopped (C32)
                    conflicts.append(dict(group=g, hours=len(hot)))
                if per == p:
                    ta, tr_ = self.sail["power_tol"]
                    for t in cmd:
                        if t in kw:
                            pw_hours += 1
                            pw_mismatch += abs(ctrl_kw[t] - kw[t]) > max(ta, tr_ * kw[t])
            # stops inside commanded-ON blocks (C17 + C33): declared safety folds (1) and controller faults (2) stay
            # intention to treat; a stop without either and below the storm reference is settled as if the sail ran
            for t in sorted(cmd):
                if cmd[t] == "ON" and state[t] in STOPPED and code.get(t, "0") != "1":
                    _, _, _, Ur, _ = self.ind_cols(np.array([t]))
                    kind = "fault" if code.get(t) == "2" else (
                        "weather" if float(Ur[0]) >= env["storm_wind_ref_ms"] else "undeclared")
                    stops.append((g, per, t, kind))
            folded = [t for t, v in override.items() if v and cmd[t] == "ON"]
            if folded and per == p:  # C17 v0.9.6: safety folds stay in the estimate (intention to treat); reported only
                V_, _, _, Ur, _ = self.ind_cols(np.array(folded))
                ship = [float(uo[hour == t][0]) for t in folded if (hour == t).any()]
                folds.append(dict(group=g, hours=len(folded), ship_wind_ms=round(max(ship), 2) if ship else None,
                                  ref_wind_ms=round(float(Ur.max()), 2),
                                  weather_criterion=bool(ship and max(ship) >= env["storm_wind_ms"]
                                                         and float(Ur.max()) >= env["storm_wind_ref_ms"])))
            on_fuel_w = float((fuel * w_kg * ~is_off).sum())
            # groups without a valid OFF block keep their commanded-ON hours for the estimate (C24)
            unp = dict(g=g, per=per, hour=hour, w=w, on=~is_off, D=draft / DRAFT_REF_M, shaft=shaft, fuel=fuel)
            if missing & 1:
                if per == p:
                    payer_miss += 1
                    kg_miss_payer += float((fuel * w_kg).sum())
                excluded[g] = "payer_missing"
                unpaired.append(dict(unp, kind="payer"))
                continue
            if missing & 2:
                if per == p:
                    inv_miss += 1
                    kg_miss_inv += float((fuel * w_kg).sum())
                excluded[g] = "investor_missing"
                unpaired.append(dict(unp, kind="investor"))
                continue
            # tilting sails count as lowered only when every OFF hour of the group is logged LOW (C30)
            off_hours_g = [t for t, v in cmd.items() if v == "OFF"]
            low = bool(off_hours_g) and all(state[t] == "LOW" for t in off_hours_g)
            net_in = dict(g=g, hour=hour, fuel=fuel, shaft=shaft, w_kg=w_kg, on=np.ones(len(hour), bool) if missing & 4
                          else ~is_off, kw=kw, low=low)
            if self.sail:
                drag_rows.append(net_in)
                W_all += float((fuel * w_kg * net_in["on"]).sum())
                if kw is not None:
                    kwh_all += sum(kw.get(int(t), 0.0) for t in hour)
                hix = {int(t): i for i, t in enumerate(hour)}
                stop_rows += [(fuel[hix[t]] * w_kg[hix[t]]) for (gg, _, t, kind) in stops if gg == g and kind == "undeclared"
                              and t in hix]
            if missing & 4:
                if per == p:
                    kg_on += float((fuel * w_kg).sum())
                excluded[g] = "verifier_missing"
                unpaired.append(dict(unp, kind="verifier"))
                continue
            if per == p:
                kg_on += on_fuel_w
            if viol:
                excluded[g] = "off_violation"
                unpaired.append(dict(unp, kind="payer"))
                continue
            if conflicts and conflicts[-1]["group"] == g:  # C32: the OFF block's evidence conflicts; nobody's violation
                excluded[g] = "power_conflict"
                unpaired.append(dict(unp, kind="verifier"))
                continue
            recs.append(dict(g=g, hour=hour, blk=blk, w=w, off=is_off, D=draft / DRAFT_REF_M, vlog=vlog, uo=uo, tho=tho,
                             hso=hso, shaft=shaft, fuel=fuel))

        if self.nb:
            self._newbuild_fit(recs, unpaired, (p + 1) * gpp)
        # cumulative estimate over included groups (PRD 7.2-3/4)
        S, q_on, q_off, cov = [], [], [], {k: ([], []) for k in ("speed", "draft", "headwind", "wave", "speed_x", "wind_x",
                                                                    "angle_x", "wave_x", "fuel_shaft")}
        allv = []
        for r in recs:
            V, Uh, Hs, Uref, thref = self.ind_cols(r["hour"])
            r["P"], r["F"] = self.pred(r, V, Uh, Hs), self.est_fuel(r["fuel"], r["shaft"])
            r.update(V=V, Uref=Uref, thref=thref, Href=Hs, uho=r["uo"] * np.cos(np.radians(r["tho"])))
            allv.append(r)
        carry = self.carryover(recs)
        if carry["flagged"]:  # C19 v0.9.6: lengthen the exclusion for the cumulative estimate; true-up re-rates the past
            for r in recs + unpaired:
                r["w"] = r["w"] * (self.camp_pos(r["hour"]) >= carry["exclusion_h"])
        for r in recs:
            on, off, F, P = ~r["off"], r["off"], r["F"], r["P"]
            S.append([(F * r["w"] * on).sum(), (P * r["w"] * on).sum(), (F * r["w"] * off).sum(),
                      (P * r["w"] * off).sum()])
        S = np.array(S).reshape(-1, 4)
        paired_g = [r["g"] for r, row in zip(recs, S) if row[1] > 0 and row[3] > 0]
        # each paired group's OFF-block log ratio, for the campaign noise level (C25)
        x_off = np.full((p + 1) * gpp, np.nan)
        for r, row in zip(recs, S):
            if row[1] > 0 and row[3] > 0:
                x_off[r["g"]] = np.log(row[2] / row[3])
        S = S[(S[:, 1] > 0) & (S[:, 3] > 0)]
        n_hours = float(sum(r["hour"].size for r in recs))

        # manipulation checks on the cumulative included data (C11, C13)
        flags = 0
        tests = dict(carryover=carry)
        # groups whose draft changes (voyage change inside the group) are left out of the balance tests
        same = [r for r in allv if r["D"].max() / r["D"].min() < 1.05]
        if len(same) >= MIN_TEST_GROUPS:  # balance tests need enough groups for a stable HAC standard error
            def gm(r, x):
                on, off = ~r["off"], r["off"]
                return (x * r["w"] * on).sum() / (r["w"] * on).sum(), (x * r["w"] * off).sum() / (r["w"] * off).sum()

            def test(name, xs, scale, floor, z):
                a = np.array([gm(r, x) for r, x in zip(same, xs)])
                D_, SE, hit = m.balance(a[:, 0], a[:, 1], scale, floor, z)
                tests[name] = dict(D=D_, SE=SE, flagged=hit)
                return hit

            z, fl = c["cov_z"], c["cov_floor"]
            vl = np.concatenate([r["vlog"] for r in same])
            hit = False
            hit |= test("speed", [r["vlog"] for r in same], vl.mean(), c["speed_floor"], c["speed_z"])
            hit |= test("draft", [r["D"] for r in same], np.concatenate([r["D"] for r in same]).mean(), 0.0, z)
            uo_mean = np.concatenate([r["uo"] for r in same]).mean()
            hit |= test("headwind", [r["uho"] for r in same], uo_mean, fl, z)
            hit |= test("wave", [r["hso"] for r in same], np.concatenate([r["hso"] for r in same]).mean(), fl, z)
            hit |= test("speed_x", [r["vlog"] - r["V"] for r in same], vl.mean(), 0.0, z)
            hit |= test("wind_x", [r["uo"] - r["Uref"] for r in same], uo_mean, 0.0, z)
            hit |= test("angle_x", [r["tho"] - r["thref"] for r in same], 90.0, 0.0, z)
            hit |= test("wave_x", [r["hso"] - r["Href"] for r in same], np.concatenate([r["hso"] for r in same]).mean(), 0.0, z)
            if hit:
                flags |= 1
            qs = [r["fuel"] / m.shaft_fuel(r["shaft"], self.mcr, self.ab, self.shop) for r in same]
            if test("fuel_shaft", qs, 1.0, c["q_floor"], c["q_z"]):
                flags |= 2
            # voyage mass balance (completed voyages with >= 200 campaign hours)
            vh, vrows = read_csv(os.path.join(self.dir, "voyages.csv"))
            sq = float(np.std(np.log(np.concatenate(qs))))
            mass = []
            for vr in vrows:
                d = dict(zip(vh, vr))
                if int(d["hours"]) < 200:
                    continue
                implied = float(d["bdn_kg"]) - (float(d["rob_end_kg"]) - float(d["rob_start_kg"]))
                tot = float(d["meter_total_kg"])
                sd_v = np.sqrt(sq ** 2 / int(d["hours"]) + c["bdn_sd"] ** 2)
                dev = abs(tot - implied) / tot
                bad = dev > max(c["mass_tol"], c["mass_z"] * sd_v)
                mass.append(dict(voyage=int(d["voyage"]), deviation=dev, flagged=bool(bad)))
                if bad:
                    flags |= 2
            tests["mass_balance"] = mass
        if not meter_ok:
            flags |= 2
        if self.sail:  # C32: the two power records disagree, or the feeder meter saw a stopped sail running
            share = pw_mismatch / pw_hours if pw_hours else 0.0
            now_conf = [x for x in conflicts if x["group"] // gpp == p]
            hit = share > float(self.sail["power_conflict_share"]) or bool(now_conf)
            tests["power"] = dict(hours=pw_hours, mismatched=pw_mismatch, share=round(share, 4),
                                  conflict_groups=[x["group"] for x in now_conf], flagged=hit)
            if hit:
                flags |= 4  # out of envelope: the bound is not updated this period (C15), nobody's violation
        if n_hours < env["min_campaign_h"]:
            flags |= 4
        miss_rate = 1 - observed / max(expected, 1)
        if miss_rate > env["max_missing"]:
            flags |= 8

        # cumulative estimate (PRD 7.2-3/4, C24). Unpaired groups: within the party's limit they re-enter through
        # their neighbours' OFF ratio; groups a party left unpaired in a period where it is over its limit count at
        # that party's worst case (payer 100% saving, investor representative 0%), so refusing never pays (R4).
        miss_max, comp_min = int(chain.get("miss_max_bps", 50)), int(chain.get("comp_min_bps", 9500))
        compliance_now = 10_000 * off_ok // off_blocks if off_blocks else 10_000
        payer_over = {q for q in range(p) if q < len(prev) and prev[q] == OUT_PAYER}
        inv_over = {q for q in range(p) if q < len(prev) and prev[q] == OUT_INV}
        if ((payer_miss + override_below) * 10_000 > miss_max * gpp or compliance_now < comp_min
                or flags & 0b1011):
            payer_over.add(p)
        if inv_miss * 10_000 > miss_max * gpp:
            inv_over.add(p)
        ng_all = (p + 1) * gpp
        Sg = np.zeros((ng_all, 4))
        for r, row in zip([r for r in recs if r["g"] in set(paired_g)], S):
            Sg[r["g"]] = row
        paired = np.zeros(ng_all, bool)
        paired[paired_g] = True
        nb, adverse = np.zeros(ng_all, bool), []
        for u in unpaired:
            V, Uh, Hs, _, _ = self.ind_cols(u["hour"])
            P = self.pred(u, V, Uh, Hs)
            F = self.est_fuel(u["fuel"], u["shaft"])
            on_w = u["w"] * u["on"]
            row = [(F * on_w).sum(), (P * on_w).sum()]
            if row[1] <= 0:
                continue
            if u["kind"] == "payer" and u["per"] in payer_over:
                adverse.append((row[1], 1.0))
                excluded[u["g"]] += ":imputed_payer_worst_case"
            elif u["kind"] == "investor" and u["per"] in inv_over:
                adverse.append((row[1], 0.0))
                excluded[u["g"]] += ":imputed_investor_worst_case"
            else:
                Sg[u["g"], :2] = row
                nb[u["g"]] = True
                excluded[u["g"]] += ":neighbour_calibrated"
        S_est = np.vstack([S, m.neighbor_rows(Sg, paired, nb)]) if nb.any() else S
        r_hat = float(m.ratio(S_est.sum(0))) if len(S) else 0.0
        if self.nb:
            lb, ub, interval = self._newbuild_bound(r_hat, [r for r in recs if r["g"] in set(paired_g)])
        else:
            rng = np.random.default_rng(rng_seed)
            A, Pt, wt = self.placebo_x if carry["flagged"] else self.placebo
            eps = m.placebo_eps(rng, A, Pt, wt, L, G, c["B"], max(len(S), 1))
            q_c = m.off_pair_q(x_off) if c["stud"] else None
            lb, ub = m.interval_from_eps(S_est, eps, len(S), q_c) if len(S) else (0.0, 0.0)
            interval = dict(method="cross-fitted placebo", folds=c["pcf_k"], draws=c["B"], seed=rng_seed,
                            campaign_q=list(q_c) if q_c else None, window_q=[w[3] for w in eps])
        if adverse and len(S):
            pv = float(S_est[:, 1].sum())
            pa, ra = sum(a for a, _ in adverse), sum(a * x for a, x in adverse)
            mix = lambda x: (pv * x + ra) / (pv + pa)  # noqa: E731
            r_hat, lb, ub = mix(r_hat), mix(lb), mix(ub)

        net = None
        if self.sail:  # C30-C33 net settlement: deduct the sail's own fuel, add undeclared stops at the bound
            sl = self.sail
            tilted = sl.get("off_state", "upright") == "tilted"
            drag = dict(lb=0.0, mid=0.0, ub=0.0)
            for r in drag_rows:
                if tilted and r["low"]:  # OFF blocks lowered flat ~ the ship without the sail: nothing to deduct
                    continue
                V_, _, _, Ur, thr = self.ind_cols(r["hour"])
                for side in drag:
                    dP = m.net_bound_kw(Ur, thr, V_, float(sl["area_m2"]), tuple(sl["cd"]), tuple(sl["eta_d"]), side)
                    # marginal fuel on the meter's scale from the calibrated shop curve at each hour's load
                    drag[side] += float(m.drag_fuel(r["shaft"], self.mcr, self.ab, dP, self.shop).sum())
            aux = {side: kwh_all * m.aux_rate(tuple(sl["aux_kg_per_kwh"]), side) for side in drag}
            deemed_kg = float(sum(stop_rows)) * max(lb, 0.0)
            dl = {side: (aux[side] + drag[side] - deemed_kg) / W_all if W_all > 0 else 0.0 for side in drag}
            net = dict(on_fuel_kg=W_all, sail_kwh=kwh_all, aux_kg=aux["lb"], drag_kg=drag["lb"], aux_mid_kg=aux["mid"],
                       drag_mid_kg=drag["mid"], deemed_kg=deemed_kg, delta=dl["lb"], delta_mid=dl["mid"], delta_ub=dl["ub"],
                       lb=m.net_rate(lb, dl["lb"]), est=m.net_rate(r_hat, dl["mid"]), ub=m.net_rate(ub, dl["ub"]))
            lb_n, est_n, ub_n = net["lb"], net["est"], net["ub"]
        else:
            lb_n, est_n, ub_n = lb, r_hat, ub
        bps = lambda x: int(np.floor(x * 10_000))
        lb_b, est_b, ub_b = bps(lb_n), int(round(est_n * 10_000)), int(np.ceil(ub_n * 10_000))
        est_b = min(max(est_b, lb_b), ub_b)
        ub_b = min(ub_b, 4999)
        lb_b = max(min(lb_b, est_b), -9999)
        payload = dict(
            period=p, data_root_ops=chain["snap_ops"], data_root_ctrl=chain["snap_ctrl"],
            kg_on=int(round(kg_on)), kg_miss_payer=int(round(kg_miss_payer)), kg_miss_inv=int(round(kg_miss_inv)),
            override_groups=override_below, price_micro_per_t=int(chain["price_micro_per_t"]),
            lb_bps=lb_b, est_bps=est_b, ub_bps=ub_b,
            compliance_bps=int(10_000 * off_ok // off_blocks) if off_blocks else 10_000,
            flags=flags, envelope_hash=envelope_hash(self.env))
        report = dict(
            format_version=FORMAT_VERSION, period=p, data_root_ops=chain["snap_ops"], data_root_ctrl=chain["snap_ctrl"],
            model=dict(kind=c["model"], coef=self.model_coef, knots={k: list(map(float, v)) for k, v in (self.kn or {}).items()}),
            groups=dict(included=len(S), neighbour_calibrated=int(nb.sum()), imputed=len(adverse), excluded=excluded,
                        hours=n_hours),
            sums=S.sum(0).tolist() if len(S) else [0, 0, 0, 0],
            interval=interval,
            lb=lb, est=r_hat, ub=ub, compliance_bps=payload["compliance_bps"], tests=tests, meter_signatures_ok=meter_ok,
            missing_rate=miss_rate, flags=flags, payload=payload)
        if folds:  # only present when the crew folded in this period, so reports without folds keep their bytes
            report["safety_folds"] = folds
        if net is not None:
            report["net"] = net
            sp = [x for x in stops if x[1] == p]
            if sp:  # C33: stops inside commanded-ON blocks this period, by kind (declared folds are in safety_folds)
                report["stops"] = {k: sum(1 for x in sp if x[3] == k) for k in ("fault", "weather", "undeclared")}
        rep_bytes = json.dumps(report, sort_keys=True, separators=(",", ":"), default=float).encode()
        payload["report_hash"] = hashlib.sha256(rep_bytes).hexdigest()
        return payload, rep_bytes

    def _newbuild_bound(self, r_hat, paired):
        """Design-based 95% interval of the newbuild mode (C28) from the paired groups' block sums."""
        L, G = self.c["L"], self.c["G"]
        if not paired:
            return 0.0, 0.0, dict(method="design-based (newbuild)", groups=0)
        Ab, Pb, Q = np.zeros((len(paired), G)), np.zeros((len(paired), G)), np.zeros((len(paired), G, 2))
        oc = np.zeros(len(paired), int)
        for i, r in enumerate(paired):
            F = self.est_fuel(r["fuel"], r["shaft"])
            b = r["blk"]
            Ab[i] = np.bincount(b, F * r["w"], G)
            Pb[i] = np.bincount(b, r["P"] * r["w"], G)
            oc[i] = int(b[r["off"]][0])
            _, _, _, Uref, thref = self.ind_cols(r["hour"])
            Q[i] = m.block_wind_features(Uref, thref, b, r["w"], 1, G)[0]
        g_idx = np.array([r["g"] for r in paired])
        lb, ub = m.newbuild_interval(r_hat, Ab, Pb, oc, g_idx, G, True, Q)
        return float(lb), float(ub), dict(method="design-based (newbuild)", folds=self.c["pcf_k"], groups=len(paired))


def envelope_hash(env):
    return hashlib.sha256(json.dumps(env, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def main(data_dir, chain_path, env_path, out_dir):
    env = json.load(open(env_path))
    chain = json.load(open(chain_path))
    v = Verifier(data_dir, env)
    payload, rep = v.attest(chain)
    os.makedirs(out_dir, exist_ok=True)
    p = payload["period"]
    open(os.path.join(out_dir, f"report_{p}.json"), "wb").write(rep)
    json.dump(payload, open(os.path.join(out_dir, f"payload_{p}.json"), "w"), indent=1)
    print(json.dumps(payload))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "hash":
        print(envelope_hash(json.load(open(sys.argv[2]))))
    elif len(sys.argv) == 5:
        main(*sys.argv[1:])
    else:
        sys.exit(__doc__)
