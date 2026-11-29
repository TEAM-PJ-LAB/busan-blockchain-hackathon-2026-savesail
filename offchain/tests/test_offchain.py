"""T10 offchain acceptance (PRD §7.1 3, §7.2 14). Run: python3 -m pytest -q offchain/tests"""
import csv
import hashlib
import json
import os
import shutil
import sys
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [os.path.join(ROOT, "offchain", "synth"), os.path.join(ROOT, "offchain", "verifier"), os.path.join(ROOT, "research")]
import measure as m  # noqa: E402
import verifier as V  # noqa: E402
from synth import CTRL_HEADER, OPS_HEADER, World, merkle_root, write, write_power  # noqa: E402

CFG = dict(ship="bulk", clim="trade", s=0.07, hetero=True, camp_h=3600, train_h=3600, park_cd=0.55, off_tilt=True)  # = demo
SEED = 4242
GPP = 60


def build(d, n_groups=240, viol=(), seed=SEED, cfg=CFG):
    wd = World(dict(cfg), seed)
    os.makedirs(d, exist_ok=True)
    write(f"{d}/training.csv", wd.training_lines())
    write(f"{d}/independent.csv", wd.independent_lines())
    write(f"{d}/engine_curve.csv", wd.engine_curve_lines())
    rng = np.random.default_rng(seed)
    status = []
    for g in range(n_groups):
        off = int(rng.integers(0, 5))
        ops, ctrl, meter = wd.group(g, off, g in viol)
        write(f"{d}/ops_{g}.csv", [OPS_HEADER] + ops)
        write(f"{d}/ctrl_{g}.csv", [CTRL_HEADER] + ctrl)
        json.dump(meter, open(f"{d}/meter_{g}.json", "w"))
        write_power(d, wd, g)  # sealed sail-feeder meter (C30 v0.9.7)
        status.append(0x80 | off)
    write(f"{d}/voyages.csv", wd.voyage_lines())
    env = json.load(open(os.path.join(ROOT, "offchain/verifier/envelope.template.json")))
    env["meter_public_key"] = wd.key.public_key().public_bytes_raw().hex()
    env["mcr_kw"] = wd.mcr_kw()
    env["engine_curve_sha256"] = hashlib.sha256(open(f"{d}/engine_curve.csv", "rb").read()).hexdigest()
    return wd, status, env


def chain_for(d, status, p, prev=None):
    acc = [b"\x00" * 32, b"\x00" * 32]
    for g in range((p + 1) * GPP):
        for k, n in enumerate(("ops", "ctrl")):
            acc[k] = V.acc_next(acc[k], g, merkle_root(V.lines_of(f"{d}/{n}_{g}.csv")))
    return dict(period=p, groups_per_period=GPP, status=status, snap_ops=acc[0].hex(), snap_ctrl=acc[1].hex(),
                prev_outcomes=prev or [0] * p, price_micro_per_t=750_000_000)


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    d = str(tmp_path_factory.mktemp("base"))
    wd, status, env = build(d)
    return d, wd, status, env


def copy(base, tmp_path):
    d, wd, status, env = base
    dst = str(tmp_path / "data")
    shutil.copytree(d, dst)
    return dst, wd, list(status), dict(env)


def rewrite(path, fn):
    rows = list(csv.reader(open(path)))
    out = [rows[0]] + [fn(r) for r in rows[1:]]
    with open(path, "w") as f:
        f.write("\n".join(",".join(r) for r in out if r is not None) + "\n")


def resign(d, wd, g):
    rows = list(csv.reader(open(f"{d}/ops_{g}.csv")))[1:]
    dig = hashlib.sha256("\n".join(r[-1] for r in rows).encode()).digest()
    json.dump(dict(group=g, meter_digest=dig.hex(), meter_sig=wd.key.sign(dig).hex()), open(f"{d}/meter_{g}.json", "w"))


def attest(d, env, status, p=3, prev=None):
    return V.Verifier(d, env).attest(chain_for(d, status, p, prev))


# ------------------------------------------------------------------ 7.1 synth (3)
def test_synth_deterministic(tmp_path):
    digests = set()
    for i in range(5):
        d = str(tmp_path / f"r{i}")
        build(d, n_groups=20)
        h = hashlib.sha256()
        for f in sorted(os.listdir(d)):
            h.update(open(os.path.join(d, f), "rb").read())
        digests.add(h.hexdigest())
    assert len(digests) == 1


def test_synth_same_rule_as_measure():
    wd = World(dict(CFG), SEED)
    st = m.prepare(dict(m.BASE, **CFG), SEED)
    assert np.max(np.abs(wd.st["nos"] - st["nos"]) / st["nos"]) < 1e-9
    assert np.max(np.abs(wd.st["s_h"] - st["s_h"])) < 1e-9


def test_synth_speed(tmp_path):
    t = time.time()
    build(str(tmp_path / "d"), n_groups=240)
    assert time.time() - t < 10


# ------------------------------------------------------------------ 7.2 verifier (14)
def test_estimate_matches_measure_functions(base):
    """1: independent assembly from the CSVs with research/measure.py functions, equal within 1e-12."""
    d, wd, status, env = base
    pl, rep = attest(d, env, status)
    r = json.loads(rep)
    c = dict(m.BASE, **env["model"])
    ind = {int(x[0]): list(map(float, x[1:])) for x in list(csv.reader(open(f"{d}/independent.csv")))[1:]}
    tr = list(csv.reader(open(f"{d}/training.csv")))
    hdr = tr[0]
    T = np.array([[float(x) for x in row] for row in tr[1:]])
    col = {k: i for i, k in enumerate(hdr)}
    hrs = T[:, col["hour"]].astype(int)
    I = np.array([ind[h] for h in hrs])
    Vv, Uh, Hs = I[:, 0], I[:, 1] * np.cos(np.radians(I[:, 2])), I[:, 3]
    D = T[:, col["draft_m"]] / 18.0
    loads, vals = np.array([[float(x) for x in row] for row in list(csv.reader(open(f"{d}/engine_curve.csv")))[1:]]).T
    shop, mcr = m.shop_curve(loads, vals), env["mcr_kw"]
    ab = m.calibrate_sfoc(T[:, col["fuel_kg"]], T[:, col["shaft_kw"]], mcr, np.arange(len(hrs)), shop)
    Ftr = m.shaft_fuel(T[:, col["shaft_kw"]], mcr, ab, shop)
    kn, beta = m.fit(c["model"], Vv, D, Uh, Hs, np.log(Ftr), np.arange(len(hrs)))
    S = []
    for g in range(4 * GPP):
        rows = list(csv.reader(open(f"{d}/ops_{g}.csv")))[1:]
        ctrl = {int(x[0]): x[3] for x in list(csv.reader(open(f"{d}/ctrl_{g}.csv")))[1:]}
        A = np.array([[float(x) for x in row] for row in rows])
        h = A[:, 0].astype(int)
        J = np.array([ind[x] for x in h])
        P = m.predict(c["model"], kn, beta, J[:, 0], A[:, 5] / 18.0, J[:, 1] * np.cos(np.radians(J[:, 2])), J[:, 3])
        off = np.array([ctrl[x] == "OFF" for x in h])
        w, f = A[:, 3], m.shaft_fuel(A[:, 9], mcr, ab, shop)  # estimator fuel from the torque meter (C22)
        S.append([(f * w * ~off).sum(), (P * w * ~off).sum(), (f * w * off).sum(), (P * w * off).sum()])
    est = float(m.ratio(np.array(S).sum(0)))
    assert abs(est - r["est"]) < 1e-12
    # campaign noise level for the interval (C25): consecutive groups' OFF-block log ratios
    S = np.array(S)
    q, cv = m.off_pair_q(np.log(S[:, 2] / S[:, 3]))
    assert abs(q / r["interval"]["campaign_q"][0] - 1) < 1e-12 and abs(cv / r["interval"]["campaign_q"][1] - 1) < 1e-12


def test_deterministic_payload(base):
    """2 (and 8): same input -> same payload bytes, report hash and random seed."""
    d, wd, status, env = base
    a, ra = attest(d, env, status)
    b, rb = attest(d, env, status)
    assert a == b and ra == rb
    assert json.loads(ra)["interval"]["seed"] == json.loads(rb)["interval"]["seed"]


def test_snapshot_mismatch_refused(base):
    d, wd, status, env = base
    ch = chain_for(d, status, 1)
    ch["snap_ops"] = "00" * 32
    with pytest.raises(SystemExit):
        V.Verifier(d, env).attest(ch)


def test_few_groups_bit2(base):
    d, wd, status, env = base
    pl, _ = attest(d, env, status, p=0)
    assert pl["flags"] & 4 and not pl["flags"] & 8


def test_missing_rate_bit3(base, tmp_path):
    d, wd, status, env = copy(base, tmp_path)
    for g in range(3 * GPP, 4 * GPP):
        rewrite(f"{d}/ops_{g}.csv", lambda r: r if int(r[0]) % 5 else None)  # drop 20% of the hours
        resign(d, wd, g)
    pl, _ = attest(d, env, status)
    assert pl["flags"] & 8


def test_training_precondition(base, tmp_path):
    d, wd, status, env = copy(base, tmp_path)
    rewrite(f"{d}/training.csv", lambda r: r if int(r[0]) < 2000 else None)
    with pytest.raises(SystemExit):
        V.Verifier(d, env)


def test_real_speed_change_bit0(base, tmp_path):
    d, wd, status, env = copy(base, tmp_path)
    for g in range(4 * GPP):  # OFF blocks 3% slower: reported and independent speed both change
        off = status[g] & 7
        rewrite(f"{d}/ops_{g}.csv", lambda r: r[:4] + [f"{float(r[4]) * 0.97:.3f}"] + r[5:] if int(r[2]) == off else r)
    ind = list(csv.reader(open(f"{d}/independent.csv")))
    offh = set()
    for g in range(4 * GPP):
        for r in list(csv.reader(open(f"{d}/ops_{g}.csv")))[1:]:
            if int(r[2]) == status[g] & 7:
                offh.add(int(r[0]))
    with open(f"{d}/independent.csv", "w") as f:
        f.write("\n".join(",".join(r if i == 0 or int(r[0]) not in offh else [r[0], f"{float(r[1]) * 0.97:.3f}"] + r[2:])
                          for i, r in enumerate(ind)) + "\n")
    pl, _ = attest(d, env, status)
    assert pl["flags"] & 1


def test_reported_draft_falsified_bit0(base, tmp_path):
    d, wd, status, env = copy(base, tmp_path)
    for g in range(4 * GPP):
        off = status[g] & 7
        rewrite(f"{d}/ops_{g}.csv", lambda r: r[:5] + [f"{float(r[5]) * 1.01:.3f}"] + r[6:] if int(r[2]) == off else r)
    pl, _ = attest(d, env, status)
    assert pl["flags"] & 1


def test_meter_under_read_bit1(base, tmp_path):
    d, wd, status, env = copy(base, tmp_path)
    for g in range(4 * GPP):
        off = status[g] & 7
        rewrite(f"{d}/ops_{g}.csv", lambda r: r[:10] + [f"{float(r[10]) * 0.99:.3f}"] if int(r[2]) == off else r)
        resign(d, wd, g)  # tampered sealed meter still signs
    pl, _ = attest(d, env, status)
    assert pl["flags"] & 2


def test_meter_shift_bit1(base, tmp_path):
    d, wd, status, env = copy(base, tmp_path)
    for g in range(4 * GPP):  # move 2% of OFF readings into ON hours, keeping the group total
        off = status[g] & 7
        rows = list(csv.reader(open(f"{d}/ops_{g}.csv")))[1:]
        fo = sum(float(r[10]) for r in rows if int(r[2]) == off)
        fn = sum(float(r[10]) for r in rows if int(r[2]) != off)
        k = 0.02 * fo / fn
        rewrite(f"{d}/ops_{g}.csv", lambda r: r[:10] + [f"{float(r[10]) * (0.98 if int(r[2]) == off else 1 + k):.3f}"])
        resign(d, wd, g)
    pl, _ = attest(d, env, status)
    assert pl["flags"] & 2


def test_meter_signature_bit1(base, tmp_path):
    d, wd, status, env = copy(base, tmp_path)
    g = 3 * GPP + 5
    rewrite(f"{d}/ops_{g}.csv", lambda r: r[:10] + [f"{float(r[10]) + 1:.3f}"])  # edited without the meter key
    pl, _ = attest(d, env, status)
    assert pl["flags"] & 2


def _fold(d, status, g, wind, wind_ref):
    on_blk = ((status[g] & 7) + 1) % 5
    hours = [int(r[0]) for r in list(csv.reader(open(f"{d}/ctrl_{g}.csv")))[1:] if int(r[2]) == on_blk]
    rewrite(f"{d}/ctrl_{g}.csv", lambda r: r[:4] + ["OFF", "0.0", "1"] if int(r[0]) in hours else r)
    rewrite(f"{d}/ops_{g}.csv", lambda r: r[:6] + [f"{wind:.3f}"] + r[7:] if int(r[0]) in hours else r)
    ind = list(csv.reader(open(f"{d}/independent.csv")))
    with open(f"{d}/independent.csv", "w") as f:
        f.write("\n".join(",".join(r if i == 0 or int(r[0]) not in hours else [r[0], r[1], f"{wind_ref:.3f}"] + r[3:])
                          for i, r in enumerate(ind)) + "\n")


def test_override_storm_in_kg_on(base, tmp_path):
    """C17 v0.9.6 (intention to treat): a safety fold in a storm stays in the estimate and in kg_on; it is reported."""
    d, wd, status, env = copy(base, tmp_path)
    pl0, _ = attest(d, env, status)
    _fold(d, status, 3 * GPP + 7, 19.0, 15.0)
    pl, rep = attest(d, env, status)
    rep = json.loads(rep)
    assert pl["override_groups"] == 0 and pl["kg_miss_payer"] == 0
    assert str(3 * GPP + 7) not in rep["groups"]["excluded"]
    assert rep["safety_folds"] == [dict(group=3 * GPP + 7, hours=3, ship_wind_ms=19.0, ref_wind_ms=15.0, weather_criterion=True)]
    assert abs(pl["kg_on"] - pl0["kg_on"]) <= 1


def test_override_below_threshold_counts_as_payer_missing(base, tmp_path):
    """C17 v0.9.6: a fold the reanalysis does not confirm is no longer a refusal (folds only remove real savings, so the
    payer saves phi < 1 of what it loses); it stays in the estimate and is reported without the weather criterion."""
    d, wd, status, env = copy(base, tmp_path)
    _fold(d, status, 3 * GPP + 9, 19.0, 10.0)  # ship anemometer says storm, reanalysis does not
    pl, rep = attest(d, env, status)
    rep = json.loads(rep)
    assert pl["override_groups"] == 0 and pl["kg_miss_payer"] == 0
    assert str(3 * GPP + 9) not in rep["groups"]["excluded"]
    assert rep["safety_folds"][0]["weather_criterion"] is False


def test_no_fold_report_has_no_fold_key(base, tmp_path):
    """Reports of periods without folds keep the v0.9.5 bytes (no safety_folds key)."""
    d, wd, status, env = copy(base, tmp_path)
    _, rep = attest(d, env, status)
    assert "safety_folds" not in json.loads(rep)


def test_carryover_check_quiet_on_honest_data(base):
    """C19 v0.9.6: the carryover check runs on every period and stays quiet when the effect stops at the switch."""
    d, wd, status, env = base
    _, rep = attest(d, env, status)
    co = json.loads(rep)["tests"]["carryover"]
    assert co["groups"] >= V.MIN_TEST_GROUPS and co["t"] > -3 and not co["flagged"] and co["exclusion_h"] == 0.25


def test_carryover_alarm_lengthens_exclusion(base, tmp_path):
    """The sail keeps saving 3% in the first hour of every OFF block: the check fires and the estimate drops that
    hour from every block (ON and OFF), which brings the bound back near the honest value."""
    d, wd, status, env = copy(base, tmp_path)
    pl0, _ = attest(d, env, status)
    t0 = int(env["train_h"])
    for g in range(4 * GPP):
        off = status[g] & 7
        rewrite(f"{d}/ops_{g}.csv", lambda r: r[:9] + [f"{float(r[9]) * 0.97:.3f}", f"{float(r[10]) * 0.97:.3f}"]
                if int(r[2]) == off and (int(r[0]) - t0) % 3 == 0 else r)
        resign(d, wd, g)
    plc, rep = attest(d, env, status)
    co = json.loads(rep)["tests"]["carryover"]
    assert co["flagged"] and co["t"] < -3 and co["exclusion_h"] == 1.0
    assert plc["flags"] == pl0["flags"]  # not a party's violation
    assert abs(plc["est_bps"] - pl0["est_bps"]) <= 40, (plc["est_bps"], pl0["est_bps"])


def test_off_block_sail_on_is_violation(base, tmp_path):
    d, wd, status, env = copy(base, tmp_path)
    g = 3 * GPP + 11
    off = status[g] & 7
    rewrite(f"{d}/ctrl_{g}.csv", lambda r: r[:4] + ["ON", "120.0", "1"] if int(r[2]) == off else r)
    pl, rep = attest(d, env, status)
    assert pl["compliance_bps"] < 10_000 and pl["override_groups"] == 0
    # one violated OFF block of 60 keeps compliance above 95%: the group re-enters through its neighbours (C24)
    assert json.loads(rep)["groups"]["excluded"][str(g)] == "off_violation:neighbour_calibrated"


def _refuse(d, status, g, who_bit):
    """Group g refused by one party: no OFF block, every block commanded and run ON (PRD C2)."""
    status[g] = 0x80 | (who_bit << 3) | 7
    rewrite(f"{d}/ctrl_{g}.csv", lambda r: r[:3] + ["ON", "ON", "120.0", "0"])


def test_refusal_over_limit_is_imputed_at_worst_case(base, tmp_path):
    """C24 / R4: a refusal over the cap counts at the refuser's worst case, so it cannot lower (payer) or raise
    (investor representative) the bound; a verifier refusal re-enters through the neighbours."""
    d, wd, status, env = copy(base, tmp_path)
    pl0, _ = attest(d, env, status)
    g = 3 * GPP + 21
    out = {}
    for who, bit in (("payer", 1), ("investor", 2), ("verifier", 4)):
        st = list(status)
        _refuse(d, st, g, bit)
        pl, rep = attest(d, env, st)
        out[who] = (pl["est_bps"] - pl0["est_bps"], json.loads(rep)["groups"]["excluded"][str(g)])
    assert out["payer"][0] >= 25 and out["payer"][1].endswith("imputed_payer_worst_case")
    assert out["investor"][0] < 0 and out["investor"][1].endswith("imputed_investor_worst_case")
    assert abs(out["verifier"][0]) <= 5 and out["verifier"][1].endswith("neighbour_calibrated")


# ------------------------------------------------------------------ newbuild mode (PRD C28)
def nb_env(env):
    e = dict(env, mode="newbuild")
    return e


def test_newbuild_needs_no_training(base, tmp_path):
    """Newbuild mode attests without training.csv; the standard mode refuses the same folder."""
    d, wd, status, env = copy(base, tmp_path)
    os.remove(f"{d}/training.csv")
    with pytest.raises(FileNotFoundError):
        V.Verifier(d, env)
    pl, rep = attest(d, nb_env(env), status)
    r = json.loads(rep)
    assert r["interval"]["method"] == "design-based (newbuild)" and pl["lb_bps"] <= pl["est_bps"] <= pl["ub_bps"]


def test_newbuild_matches_measure_functions(base):
    """Independent assembly from the CSVs with research/measure.py newbuild functions, equal within 1e-12."""
    d, wd, status, env = base
    pl, rep = attest(d, nb_env(env), status)
    r = json.loads(rep)
    c = dict(m.BASE, **env["model"])
    ind = {int(x[0]): list(map(float, x[1:])) for x in list(csv.reader(open(f"{d}/independent.csv")))[1:]}
    loads, vals = np.array([[float(x) for x in row] for row in list(csv.reader(open(f"{d}/engine_curve.csv")))[1:]]).T
    shop, mcr = m.shop_curve(loads, vals), env["mcr_kw"]
    ng = 4 * GPP
    A = np.vstack([np.array([[float(x) for x in row] for row in list(csv.reader(open(f"{d}/ops_{g}.csv")))[1:]])
                   for g in range(ng)])
    ctrl = {}
    for g in range(ng):
        ctrl.update({int(x[0]): x[3] for x in list(csv.reader(open(f"{d}/ctrl_{g}.csv")))[1:]})
    h, grp, blk, w = A[:, 0].astype(int), A[:, 1].astype(int), A[:, 2].astype(int), A[:, 3]
    J = np.array([ind[x] for x in h])
    Vv, Uh, Hs, Uref, thref = J[:, 0], J[:, 1] * np.cos(np.radians(J[:, 2])), J[:, 3], J[:, 1], J[:, 2]
    off = np.array([ctrl[x] == "OFF" for x in h])
    ab = m.calibrate_sfoc(A[:, 10], A[:, 9], mcr, np.arange(h.size), shop)
    F = m.shaft_fuel(A[:, 9], mcr, ab, shop)
    P = m.cross_fit_off(F, Vv, A[:, 5] / 18.0, Uh, Hs, off & (h % c["L"] != 0), (grp * c["pcf_k"]) // ng, c["model"], c["pcf_k"])
    S = np.array([[(F * w * ~off)[grp == g].sum(), (P * w * ~off)[grp == g].sum(), (F * w * off)[grp == g].sum(),
                   (P * w * off)[grp == g].sum()] for g in range(ng)])
    est = float(m.ratio(S.sum(0)))
    cell = grp * c["G"] + blk
    Ab = np.bincount(cell, F * w, ng * c["G"]).reshape(ng, c["G"])
    Pb = np.bincount(cell, P * w, ng * c["G"]).reshape(ng, c["G"])
    oc = np.array([blk[(grp == g) & off][0] for g in range(ng)])
    Q = m.block_wind_features(Uref, thref, cell, w, ng, c["G"])
    lb, ub = m.newbuild_interval(est, Ab, Pb, oc, np.arange(ng), c["G"], True, Q)
    assert abs(est - r["est"]) < 1e-12 and abs(lb - r["lb"]) < 1e-12 and abs(ub - r["ub"]) < 1e-12


def test_newbuild_close_to_standard(base):
    """Same campaign, two modes: estimates within 0.5%p, both intervals contain both estimates' neighbourhood."""
    d, wd, status, env = base
    std, _ = attest(d, env, status)
    nb, _ = attest(d, nb_env(env), status)
    assert abs(std["est_bps"] - nb["est_bps"]) <= 50
    assert nb["lb_bps"] < std["est_bps"] < nb["ub_bps"] and std["lb_bps"] < nb["est_bps"] < std["ub_bps"]
    assert set(std) == set(nb) and nb["flags"] == std["flags"] == 0


def test_newbuild_meter_attack_flagged(base, tmp_path):
    """Meter under-read in OFF blocks is still caught (fuel/shaft balance on the campaign-calibrated curve)."""
    d, wd, status, env = copy(base, tmp_path)
    for g in range(4 * GPP):
        off = status[g] & 7
        rewrite(f"{d}/ops_{g}.csv", lambda r: r[:10] + [f"{float(r[10]) * 0.97:.3f}"] if int(r[2]) == off else r)
        resign(d, wd, g)
    pl, _ = attest(d, nb_env(env), status)
    assert pl["flags"] & 2


# ------------------------------------------------------------------ net settlement (PRD C30-C33, v0.9.7)
def _ops(d, g):
    rows = list(csv.reader(open(f"{d}/ops_{g}.csv")))[1:]
    ctrl = {int(x[0]): x for x in list(csv.reader(open(f"{d}/ctrl_{g}.csv")))[1:]}
    return rows, ctrl


def _settle_weights(d, status, env, groups):
    """C31: ON fuel counts in full except the transition minutes right after an OFF -> ON switch."""
    t0, L, G = int(env["train_h"]), env["model"]["L"], env["model"]["G"]
    prev_off, out = True, {}
    for g in groups:
        rows, ctrl = _ops(d, g)
        bc = {}
        for t in sorted(ctrl):
            bc.setdefault((t - t0) // L % G, ctrl[t][3])
        first = {b: (bc.get(b - 1) == "OFF") if b else prev_off for b in range(G)}
        prev_off = bc[G - 1] == "OFF"
        out[g] = [(float(r[10]) * (float(r[3]) if first[int(r[2])] and ctrl[int(r[0])][3] == "ON" else 1.0),
                   ctrl[int(r[0])][3] == "ON") for r in rows]
    return out


def _resign_power(d, wd, g, fn):
    lines = V.lines_of(f"{d}/power_{g}.csv")
    lines = [fn(ln) for ln in lines]
    write(f"{d}/power_{g}.csv", ["hour,sail_kw"] + lines)
    dig = hashlib.sha256(g.to_bytes(4, "little") + "\n".join(lines).encode()).digest()
    json.dump(dict(group=g, digest=dig.hex(), sig=wd.key.sign(dig).hex()), open(f"{d}/power_{g}.json", "w"))


def test_net_settlement_deducts_sail_fuel(base):
    """C30: the signed rate's settlement value is the gross value minus the generator fuel of the sail's metered
    power (committed kg/kWh), over every group whose ON fuel enters kg_on; the payload carries that rate."""
    d, wd, status, env = base
    pl, rep = attest(d, env, status)
    r = json.loads(rep)
    groups = range(4 * GPP)
    W = sum(fw for g, xs in _settle_weights(d, status, env, groups).items() for fw, on in xs if on)
    kwh = sum(float(ln.split(",")[1]) for g in groups for ln in V.lines_of(f"{d}/power_{g}.csv"))
    aux = kwh * env["sail"]["aux_kg_per_kwh"][1]  # the paid bound deducts the upper end of the committed range
    net = r["net"]
    assert abs(net["on_fuel_kg"] / W - 1) < 1e-9 and abs(net["aux_kg"] / aux - 1) < 1e-9
    assert net["drag_kg"] == 0.0 and net["deemed_kg"] == 0.0  # demo envelope: tilting sails lie flat when OFF
    delta = (aux + net["drag_kg"] - net["deemed_kg"]) / W
    assert abs(net["delta"] - delta) < 1e-12
    g_lb = r["lb"] / (1 - r["lb"])
    assert abs(net["lb"] / (1 - net["lb"]) - (g_lb - delta)) < 1e-12  # value W x r/(1-r) drops by exactly delta x W
    assert pl["lb_bps"] == int(np.floor(net["lb"] * 10_000)) and pl["lb_bps"] < int(np.floor(r["lb"] * 10_000))
    mid = kwh * sum(env["sail"]["aux_kg_per_kwh"]) / 2 / W  # the point estimate deducts the range centre
    assert abs(net["delta_mid"] - mid) < 1e-12 and abs(net["est"] / (1 - net["est"]) - (r["est"] / (1 - r["est"]) - mid)) < 1e-12
    assert r["tests"]["power"]["flagged"] is False and r["tests"]["power"]["mismatched"] == 0


def test_settlement_weights_only_after_off_switch(base):
    """C31: kg_on counts every ON hour in full except the minutes after an OFF -> ON switch (v0.9.6 dropped the first
    quarter hour of every block, 8.3% of ON fuel)."""
    d, wd, status, env = base
    pl, _ = attest(d, env, status)
    ws = _settle_weights(d, status, env, range(4 * GPP))
    kg = sum(fw for g in range(3 * GPP, 4 * GPP) for fw, on in ws[g] if on)
    old = sum(float(r[10]) * float(r[3]) for g in range(3 * GPP, 4 * GPP) for r in _ops(d, g)[0]
              if _ops(d, g)[1][int(r[0])][3] == "ON")
    assert pl["kg_on"] == int(round(kg)) and kg / old > 1.04


def test_net_upright_drag_matches_measure(base):
    """C30: with sails that stay up when stopped, the stopped-sail drag deducted equals measure.net_bound_kw on the
    independent wind and AIS speed, turned into fuel on the calibrated curve, over every hour of those groups."""
    d, wd, status, env = base
    env = dict(env, sail=dict(env["sail"], off_state="upright"))
    v = V.Verifier(d, env)
    _, rep = v.attest(chain_for(d, status, 3))
    ind = {int(x[0]): list(map(float, x[1:])) for x in list(csv.reader(open(f"{d}/independent.csv")))[1:]}
    sl = env["sail"]
    tot = 0.0
    for g in range(4 * GPP):
        A = np.array([[float(x) for x in row] for row in _ops(d, g)[0]])
        J = np.array([ind[int(h)] for h in A[:, 0]])
        dP = m.parked_drag_kw(J[:, 1], J[:, 2], J[:, 0], sl["area_m2"], (sl["cd"][1], sl["cd"][0]),
                              (sl["eta_d"][0], sl["eta_d"][1]))
        tot += float((m.shaft_fuel(A[:, 9] + dP, v.mcr, v.ab, v.shop) - m.shaft_fuel(A[:, 9], v.mcr, v.ab, v.shop)).sum())
    net = json.loads(rep)["net"]
    assert tot > 0 and abs(net["drag_kg"] / tot - 1) < 1e-9


def test_power_meter_signature_bit1(base, tmp_path):
    """C30: a feeder-meter file edited without the meter key is refused (meter bit, adverse to the payer)."""
    d, wd, status, env = copy(base, tmp_path)
    g = 3 * GPP + 4
    lines = V.lines_of(f"{d}/power_{g}.csv")
    h, kw = lines[0].split(",")
    write(f"{d}/power_{g}.csv", ["hour,sail_kw", f"{h},{float(kw) * 3:.2f}"] + lines[1:])
    pl, _ = attest(d, env, status)
    assert pl["flags"] & 2


def test_sail_running_in_off_block_is_a_conflict(base, tmp_path):
    """C32: the feeder meter sees the sail running in an OFF block while the sail maker's log says stopped (e.g. a
    rotor spun to make OFF look worse): the group leaves the estimate, the period's bound is frozen, nobody is charged."""
    d, wd, status, env = copy(base, tmp_path)
    g = 3 * GPP + 13
    off = status[g] & 7
    offh = {int(r[0]) for r in list(csv.reader(open(f"{d}/ctrl_{g}.csv")))[1:] if int(r[2]) == off}
    _resign_power(d, wd, g, lambda ln: f"{ln.split(',')[0]},125.00" if int(ln.split(",")[0]) in offh else ln)
    pl, rep = attest(d, env, status)
    r = json.loads(rep)
    assert r["groups"]["excluded"][str(g)].startswith("power_conflict")
    assert r["tests"]["power"]["conflict_groups"] == [g] and pl["flags"] & 4 and not pl["flags"] & 0b1011
    assert pl["compliance_bps"] == 10_000


def test_controller_power_disagreeing_flags_period(base, tmp_path):
    """C32: the sail maker's controller power and the sealed feeder meter disagree in more than 5% of hours."""
    d, wd, status, env = copy(base, tmp_path)
    for g in range(3 * GPP, 3 * GPP + 6):
        rewrite(f"{d}/ctrl_{g}.csv", lambda r: r[:5] + [f"{float(r[5]) * 0.6:.1f}", r[6]] if r[3] == "ON" else r)
    pl, rep = attest(d, env, status)
    t = json.loads(rep)["tests"]["power"]
    assert t["flagged"] and t["share"] > 0.05 and pl["flags"] & 4


def _stop(d, status, g, code, wind_ref=None):
    """Sail stopped in one commanded-ON block of group g with override code (0 none, 1 captain, 2 controller fault)."""
    on_blk = ((status[g] & 7) + 1) % 5
    hours = [int(r[0]) for r in list(csv.reader(open(f"{d}/ctrl_{g}.csv")))[1:] if int(r[2]) == on_blk]
    rewrite(f"{d}/ctrl_{g}.csv", lambda r: r[:4] + ["OFF", "2.0", code] if int(r[0]) in hours else r)
    if wind_ref is not None:
        ind = list(csv.reader(open(f"{d}/independent.csv")))
        with open(f"{d}/independent.csv", "w") as f:
            f.write("\n".join(",".join(r if i == 0 or int(r[0]) not in hours else [r[0], r[1], f"{wind_ref:.3f}"] + r[3:])
                              for i, r in enumerate(ind)) + "\n")
    return hours


def test_undeclared_stop_settles_as_if_running(base, tmp_path):
    """C33: a stop inside an ON block with no captain's declaration, no controller fault and calm independent wind is
    settled as if the sail ran: its fuel times the cumulative lower bound is added back (a declared fold is not)."""
    d, wd, status, env = copy(base, tmp_path)
    g = 3 * GPP + 17
    hours = _stop(d, status, g, "0", wind_ref=6.0)
    pl, rep = attest(d, env, status)
    r = json.loads(rep)
    assert r["stops"] == dict(fault=0, weather=0, undeclared=len(hours))
    ws = dict((int(row[0]), fw) for row, (fw, on) in zip(_ops(d, g)[0], _settle_weights(d, status, env, range(g + 1))[g]))
    want = sum(ws[h] for h in hours) * max(r["lb"], 0)
    assert want > 0 and abs(r["net"]["deemed_kg"] / want - 1) < 1e-9
    d2, _, st2, _ = copy(base, tmp_path / "declared")
    _stop(d2, st2, g, "1", wind_ref=6.0)
    pl2, rep2 = attest(d2, env, st2)
    assert json.loads(rep2)["net"]["deemed_kg"] == 0.0 and pl["lb_bps"] > pl2["lb_bps"]


def test_weather_and_fault_stops_are_not_deemed(base, tmp_path):
    """C33: stops the independent wind explains (>= storm reference) or the controller logs as a fault stay ITT."""
    d, wd, status, env = copy(base, tmp_path)
    _stop(d, status, 3 * GPP + 19, "0", wind_ref=15.0)
    _stop(d, status, 3 * GPP + 23, "2")
    _, rep = attest(d, env, status)
    r = json.loads(rep)
    assert r["stops"]["weather"] == 3 and r["stops"]["fault"] == 3 and r["stops"]["undeclared"] == 0
    assert r["net"]["deemed_kg"] == 0.0


def test_envelope_without_sail_signs_gross(base):
    """Without the envelope's sail section the payload is the gross estimate (v0.9.6 behaviour, no net key)."""
    d, wd, status, env = base
    env = {k: v for k, v in env.items() if k != "sail"}
    pl, rep = attest(d, env, status)
    r = json.loads(rep)
    assert "net" not in r and pl["lb_bps"] == int(np.floor(r["lb"] * 10_000))


def test_synth_stopped_sail_drag_same_rule():
    """C30: the generator's stopped-sail drag is measure.parked_drag_kw on the true wind and speed (upright sails)."""
    cfg = dict(CFG, park_cd=0.55, off_tilt=False)
    wd = World(cfg, SEED)
    st, c = wd.st, wd.cfg
    wd.group(0, 2, False)
    idx = np.arange(15)
    hrs = st["t0"] + idx
    off = (idx // 3) % 5 == 2
    d_h = m.parked_drag_kw(st["U"][hrs], st["th"][hrs], st["V"][hrs], c["sail_area"], 0.55, c["eta_d"]) \
        / (st["ell"][hrs] * st["mcr"] / m.SFOC_REF)
    run = ~off & (st["raw"][idx] > 0)
    ell = st["ell"][hrs] * (1 - st["s_h"][idx] * ~off + d_h * ~run)
    assert np.max(np.abs(wd.act[idx] / m.fuel_of(c, st, ell, hrs) - 1)) < 1e-12


def test_tilting_sail_left_up_gets_drag_deducted(base, tmp_path):
    """C30: with tilting sails a group counts as lowered only if every OFF hour is logged LOW; a group whose OFF block
    was left standing (state OFF) gets the stopped-sail drag deducted over its hours, as with upright sails."""
    d, wd, status, env = copy(base, tmp_path)
    g = 3 * GPP + 29
    rewrite(f"{d}/ctrl_{g}.csv", lambda r: r[:4] + ["OFF"] + r[5:] if r[4] == "LOW" else r)
    pl, rep = attest(d, env, status)
    r = json.loads(rep)
    v = V.Verifier(d, dict(env, sail=dict(env["sail"], off_state="upright")))
    ind = {int(x[0]): list(map(float, x[1:])) for x in list(csv.reader(open(f"{d}/independent.csv")))[1:]}
    A = np.array([[float(x) for x in row] for row in _ops(d, g)[0]])
    J = np.array([ind[int(h)] for h in A[:, 0]])
    sl = env["sail"]
    dP = m.net_bound_kw(J[:, 1], J[:, 2], J[:, 0], sl["area_m2"], tuple(sl["cd"]), tuple(sl["eta_d"]))
    want = float((m.shaft_fuel(A[:, 9] + dP, v.mcr, v.ab, v.shop) - m.shaft_fuel(A[:, 9], v.mcr, v.ab, v.shop)).sum())
    assert want > 0 and abs(r["net"]["drag_kg"] / want - 1) < 1e-9 and pl["compliance_bps"] == 10_000
