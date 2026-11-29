"""Competitor methods on the real-ship data of fuelcast_check.py (same ship, campaigns, effects and estimator).

Settled on each of the 9 campaigns (3 starts x effect 0/3/7%), 2,000 schedules each:
  SS   committed random OFF block, lower bound (fuelcast_check.py)
  OCc  OFF block chosen by the crew: weakest forecast thrust in the group (forecast noise as compare.py)
  OCp  chosen by the payer from the performance monitor: first block start whose last hour ran below the model
  OCm  chosen by the maker / investor side: first block start whose last hour ran above the model
  FT   FEET-type on/off transition analysis on the crew's schedule (compare.py): adjacent ON/OFF block pairs whose
       wind (+-1 m/s), wind angle (+-15 deg) and speed (+-0.2 kn) match, shaft power, no model, mean pair saving
  FTL  FT settled at the lower end of its 95% interval (mean - 1.96 x standard error of the pair savings)
  BA   before/after on the same campaign (sail ON in every hour), point estimate; one value per campaign
  MPr  maker's prediction with the claim off by the per-ship performance uncertainty (lognormal sd 0.30, compare.py).
       A claim equal to the real effect is not shown: the effect is written into this data as a power fraction, so a
       perfect claim reproduces it exactly by construction.
OC*, SS: same model, placebo and interval (the choosing party's schedule is settled as if it were random).

Usage: python3 research/fuelcast_compare.py <folder with the .parquet files> [--reps N]
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import measure as M  # noqa: E402
from fuelcast_check import CAMP_H, EFFECTS, G, L, MIN_HOURS, MIN_TRAIN, N_STARTS, SEED, SHIPS, TRANS, hourly  # noqa: E402
from judge import too_high  # noqa: E402

PERF_SD = 0.30


def run_ship(a, reps, seed):
    T = len(a)
    V, Y, U, Hs = a["v"].to_numpy(), a["p"].to_numpy(), a["u"].to_numpy(), a["hs"].to_numpy()
    th = np.degrees(np.abs(np.arctan2(a["s"].to_numpy(), a["c"].to_numpy())))
    Uh = U * np.cos(np.radians(th))
    D = np.ones(T)
    raw_all = np.clip((U / 8.0) ** 2, 0, 3) * np.where(th > 20, np.sin(np.radians(th)) ** 2, 0.0)
    out = []
    for t0 in [int(x) // (L * G) * (L * G) for x in np.linspace(MIN_TRAIN, T - CAMP_H, N_STARTS)]:
        rng = np.random.default_rng(seed + t0)
        ng = CAMP_H // (L * G)
        n = ng * G * L
        camp = np.arange(t0, t0 + n)
        y = np.full(T, np.nan)
        y[:t0] = np.log(Y[:t0])
        kn, beta = M.fit("spline", V, D, Uh, Hs, y, np.arange(t0))
        pred_tr = M.predict("spline", kn, beta, V[:t0], D[:t0], Uh[:t0], Hs[:t0])
        K, gl = 5, L * G
        fold = np.minimum((np.arange(t0) // gl) * K // max(t0 // gl, 1), K - 1)
        pcf = np.empty(t0)
        for k in range(K):
            ev, fi = np.flatnonzero(fold == k), np.flatnonzero(fold != k)
            knk, bk = M.fit("spline", V, D, Uh, Hs, y, fi)
            pcf[ev] = M.predict("spline", knk, bk, V[ev], D[ev], Uh[ev], Hs[ev])
        twt = np.where(np.arange(t0) % L == 0, 1.0 - TRANS, 1.0)
        eps = M.placebo_eps(rng, Y[:t0], pcf, twt, L, G, 1000, ng)
        P = M.predict("spline", kn, beta, V[camp], D[camp], Uh[camp], Hs[camp])
        grp = np.repeat(np.arange(ng), G * L)
        blk = np.tile(np.repeat(np.arange(G), L), ng)
        tw = np.where(np.tile(np.arange(L), ng * G) == 0, 1.0 - TRANS, 1.0)
        raw, Yc = raw_all[camp], Y[camp]
        res = np.log(Yc / P)  # monitor residual of the sail-free power
        prev = np.concatenate([[0.0], res[:-1]])[np.arange(ng)[:, None] * G * L + np.arange(G)[None, :] * L]
        pre = np.arange(int(t0 * 0.75), t0)
        nbk = ng * G
        cellb = np.repeat(np.arange(nbk), L)
        swb = np.bincount(cellb, tw, nbk)
        bm = lambda x: np.bincount(cellb, x * tw, nbk) / swb  # noqa: E731
        ub_, thb, vb = bm(U[camp]), bm(th[camp]), bm(V[camp])
        ii = np.arange(nbk - 1)
        cond_ok = (np.abs(ub_[ii] - ub_[ii + 1]) <= 1.0) & (np.abs(thb[ii] - thb[ii + 1]) <= 15) & (np.abs(vb[ii] - vb[ii + 1]) <= 0.2)

        def transitions(off, s_h):
            fb, bo = bm(Yc * (1 - s_h * ~off)), np.bincount(cellb, off, nbk) > 0
            pr = (bo[ii] != bo[ii + 1]) & cond_ok
            if not pr.any():
                return 0.0, 0.0
            on_i, off_i = np.where(bo[ii], ii + 1, ii)[pr], np.where(bo[ii], ii, ii + 1)[pr]
            sv = 1 - fb[on_i] / fb[off_i]
            se = sv.std(ddof=1) / np.sqrt(sv.size) if sv.size > 1 else np.inf
            return float(sv.mean()), float(sv.mean() - 1.96 * se)

        def settle(off, s_h):
            F = Yc * (1 - s_h * ~off)
            w_on, w_off = ~off * tw, off * tw
            S = np.column_stack([np.bincount(grp, F * w_on, ng), np.bincount(grp, P * w_on, ng),
                                 np.bincount(grp, F * w_off, ng), np.bincount(grp, P * w_off, ng)])
            r = float(M.ratio(S.sum(0)))
            lb, _ = M.interval_from_eps(S, eps, ng, M.off_pair_q(np.log(S[:, 2] / S[:, 3])))
            return r, max(lb, 0.0), float((Yc * s_h * w_on).sum() / (Yc * w_on).sum())

        def pick(rule):
            if rule == "conv":
                j = (raw * np.exp(rng.normal(0, 0.3, n))).reshape(ng, G, L).mean(2).argmin(1)
            else:
                hit = (prev > 0) if rule == "maker" else (prev < 0)
                hit[:, -1] = True
                j = hit.argmax(1)
            return blk == j[grp]

        for s in EFFECTS:
            s_h = np.minimum(s * raw / max(raw.mean(), 1e-9), 0.45)
            acc = {k: dict(e=[], x=[], t=[]) for k in ("SS", "OCc", "OCp", "OCm", "FT", "FTL", "MPr")}
            for _ in range(reps):
                for k, off in (("SS", blk == rng.integers(0, G, size=ng)[grp]), ("OCc", pick("conv")),
                               ("OCp", pick("payer")), ("OCm", pick("maker"))):
                    r, x, t = settle(off, s_h)
                    acc[k]["e"].append(r - t)
                    acc[k]["x"].append(x)
                    acc[k]["t"].append(t)
                    if k == "OCc":
                        ft, ftl = transitions(off, s_h)
                        for kk, xx in (("FT", ft), ("FTL", ftl)):
                            acc[kk]["e"].append(ft - t)
                            acc[kk]["x"].append(max(xx, 0.0))
                            acc[kk]["t"].append(t)
                kappa = float(np.exp(rng.normal(-PERF_SD ** 2 / 2, PERF_SD)))
                t_all = float((Yc * s_h).sum() / Yc.sum())
                claim = (kappa * s_h) if s > 0 else np.minimum(0.06 * raw / max(raw.mean(), 1e-9), 0.45)
                mp = float((Yc * (1 - s_h) / (1 - claim) * claim).sum() / (Yc * (1 - s_h) / (1 - claim)).sum())
                acc["MPr"]["e"].append(mp - t_all)
                acc["MPr"]["x"].append(max(mp, 0.0))
                acc["MPr"]["t"].append(t_all)
            r_ba = 1 - ((Yc * (1 - s_h)).sum() / P.sum()) / (Y[pre].sum() / pred_tr[pre].sum())
            t_ba = float((Yc * s_h).sum() / Yc.sum())
            row = dict(t0=t0, s=s, BA=dict(bias=round((r_ba - t_ba) * 100, 4), settled=round(max(r_ba, 0) * 100, 4),
                                           truth=round(t_ba * 100, 4)))
            for k, v in acc.items():
                e, x, t = (np.array(v[q]) for q in ("e", "x", "t"))
                d = dict(bias=round(float(e.mean() * 100), 4))
                if s == 0:
                    d["false_pay"] = round(float((x > 0).mean()), 4)
                    d["fp_fail"] = bool(too_high(int((x > 0).sum()), reps, 0.025))
                else:
                    d.update(overpay=round(float((x > t).mean()), 4), ov_fail=bool(too_high(int((x > t).sum()), reps, 0.025)),
                             pay_mean=round(float((x / t).mean()), 4), pay_p05=round(float(np.percentile(x / t, 5)), 4))
                row[k] = d
            if s > 0:
                row["BA"]["pay"] = round(max(r_ba, 0) / t_ba, 4)
            out.append(row)
    return out


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    folder = sys.argv[1]
    reps = int(sys.argv[sys.argv.index("--reps") + 1]) if "--reps" in sys.argv else 2000
    rows = []
    for name, (spd, pw) in SHIPS.items():
        a, _ = hourly(os.path.join(folder, f"{name}.parquet"), spd, pw)
        if len(a) >= MIN_HOURS:
            rows += [dict(r, ship=name) for r in run_ship(a, reps, SEED + 1)]
    summ = {}
    for k in ("SS", "OCc", "OCp", "OCm", "FT", "FTL", "MPr"):
        z, p = [r[k] for r in rows if r["s"] == 0], [r[k] for r in rows if r["s"] > 0]
        summ[k] = dict(max_abs_bias=max(abs(r[k]["bias"]) for r in rows), max_false_pay=max(d["false_pay"] for d in z),
                       max_overpay=max(d["overpay"] for d in p), min_pay=min(d["pay_mean"] for d in p),
                       max_pay=max(d["pay_mean"] for d in p),
                       fails=sum(d.get("fp_fail", False) + d.get("ov_fail", False) for d in z + p))
    ba = [r["BA"] for r in rows]
    summ["BA"] = dict(max_abs_bias=max(abs(d["bias"]) for d in ba),
                      false_pay=sum(d["settled"] > 0 for d, r in zip(ba, rows) if r["s"] == 0) / 3,
                      pay=[d["pay"] for d in ba if "pay" in d])
    res = dict(reps=reps, seed=SEED + 1, rows=rows, summary=summ)
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results", "fuelcast_compare.json")
    with open(path, "w") as f:
        json.dump(res, f, indent=1, sort_keys=True)
        f.write("\n")
    print(json.dumps(summ, indent=1))


if __name__ == "__main__":
    main()
