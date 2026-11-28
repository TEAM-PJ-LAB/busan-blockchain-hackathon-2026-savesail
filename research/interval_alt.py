"""Can the investor share rise without giving up the 2.5% limit? (README 10.5, PRD R11)

The standard estimate (pre-installation baseline) is settled with two intervals on the same campaigns:
  placebo  the adopted interval (cross-fitted placebo on training data, campaign noise level C25)
  design   the newbuild mode's design-based interval (OFF-block semivariance, C28) applied to the standard estimate:
           the training baseline does not depend on the campaign's OFF positions, so the randomisation variance applies
12 conditions of grids A and B (effect 0 and wind-linked/constant effects, noise and autocorrelation extremes,
1,800-hour campaign), seeds of run_grid.py, 2,000 runs each.

Usage: python3 interval_alt.py [REPS]   -> results/interval_alt.json
"""
import json
import os
import sys
from multiprocessing import Pool

import numpy as np

import measure as m
from compare import seed_base
from grids import GRIDS
from judge import too_high, too_low

RESULTS = os.environ.get("SAVESAIL_RESULTS", "results")
CONDS = [("A", 0), ("A", 1), ("A", 3), ("A", 6), ("A", 7), ("B", 9), ("B", 15), ("B", 19), ("B", 28), ("B", 29),
         ("B", 44), ("B", 45)]


def one(args):
    g, ci, j = args
    c = dict(m.BASE, **GRIDS[g]()[ci])
    st = m.prepare(c, seed_base(g, ci) + j)
    o = m.evaluate(st)
    camp, ng, G, L = st["camp"], st["ng"], c["G"], c["L"]
    off = st["is_off"]
    shaft = st["ell"][camp] * (1 - st["s_h"] * ~off) * st["mcr"] * st["m_q"][camp]
    F, P, w = m.shaft_fuel(shaft, st["mcr"], st["bq"]), st["P0"], st["tw"] * st["obs"][camp]
    cell = st["grp"] * G + st["blk"]
    Ab = np.bincount(cell, F * w, ng * G).reshape(ng, G)
    Pb = np.bincount(cell, P * w, ng * G).reshape(ng, G)
    ok = Pb.sum(1) > 0
    oc = np.argmax(off.reshape(ng, G * L), axis=1) // L
    Q = m.block_wind_features(st["Uref"][camp], st["thref"][camp], cell, w, ng, G)
    lb, _ = m.newbuild_interval(o["r"], Ab[ok], Pb[ok], oc[ok], np.flatnonzero(ok), G, True, Q[ok])
    return o["truth"], o["lb"], float(lb)


def main():
    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    rows, pay = [], {"placebo": [], "design": []}
    with Pool(os.cpu_count() or 1) as pool:
        for g, ci in CONDS:
            cond = GRIDS[g]()[ci]
            t, lp, ld = np.array(pool.map(one, [(g, ci, j) for j in range(reps)])).T
            row = dict(grid=g, cond=ci, s=cond["s"], hetero=cond["hetero"], n=reps)
            for k, lb in (("placebo", lp), ("design", ld)):
                if cond["s"] == 0:
                    x = int((lb > 0).sum())
                    row[k] = dict(false_pay=round(x / reps, 5), fail=bool(too_high(x, reps, 0.025)))
                else:
                    x = int((lb <= t).sum())
                    pr = np.maximum(lb, 0) / t
                    pay[k].append(pr)
                    row[k] = dict(cover=round(x / reps, 5), fail=bool(too_low(x, reps, 0.975)), pay=round(float(pr.mean()), 4))
            rows.append(row)
    res = dict(reps=reps, rows=rows, pay={k: round(float(np.concatenate(v).mean()), 4) for k, v in pay.items()},
               fails={k: sum(r[k]["fail"] for r in rows) for k in pay})
    json.dump(res, open(os.path.join(RESULTS, "interval_alt.json"), "w"), indent=1)
    print(json.dumps(dict(pay=res["pay"], fails=res["fails"])))


if __name__ == "__main__":
    main()
