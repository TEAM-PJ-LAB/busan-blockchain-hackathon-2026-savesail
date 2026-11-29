"""Payout ratio h(H) vs cumulative randomized hours at the demo condition (PRD F1): bulk carrier (VLOC), trade winds,
wind-linked effect 7%, adopted method (R8). Feeds econ.py (R1).

v0.9.7 (C30-C31): the settlement is net. h(H) = E[max(net lower bound, 0) / net truth] where the net truth is what the
payer really gains over the campaign against the same ship without the sail (every hour, stopped-sail drag in OFF
blocks and idle hours included, minus the generator fuel the sail used) and the net bound is the settlement value of
the signed rate: ON fuel x lb/(1-lb) minus the sail's own fuel at the committed payer-favourable ends (measure.NET_ENV).
The true drag coefficient, propulsive efficiency and generator fuel per kWh of each ship are drawn inside the
committed ranges. The demo's tilting rotors lie flat in OFF blocks (nothing to deduct for drag, measure.NET_ENV);
"upright" is the general case of sails that stay up when stopped. "gross_mean" keeps the v0.9.6 ratio
E[max(lb, 0) / truth] of the same runs."""
import json
import os
import sys
from multiprocessing import Pool

import numpy as np

import measure as m

RESULTS = os.environ.get("SAVESAIL_RESULTS", "results")  # run_all.py --quick uses a separate directory

COND = dict(ship="bulk", clim="trade", s=0.07, hetero=True)
HOURS = [900, 1800, 3600, 5400, 7200, 10800]


def g(x):
    return x / (1 - x)


def net_one(c, seed, env):
    """One campaign: (gross ratio, net ratio, net bound above net truth) at the committed bounds `env`."""
    cc = dict(c, **m.net_truth(seed))
    o = m.evaluate(m.prepare(cc, seed), {"net": env, "off_tilt": env.get("off_state") == "tilted"})
    n = o["net"]
    lb_kg = n["W"] * g(o["lb"]) - n["aux_kg"] - n["drag_kg"]
    return max(o["lb"], 0) / o["truth"], max(lb_kg, 0) / n["truth_kg"], lb_kg > n["truth_kg"]


def job(a):
    H, seeds, env = a
    c = dict(m.BASE, camp_h=H, ba=False, det=False, **COND, **m.NET_DEMO)
    return [net_one(c, s, env) for s in seeds]


def table(pool, reps, env):
    out = dict(mean=[], sd=[], p05=[], over=[], gross_mean=[])
    for H in HOURS:
        seeds = [list(range(5_000_000 + H * 10 + i, 5_000_000 + H * 10 + reps, 2)) for i in range(2)]
        a = np.array(sum(pool.map(job, [(H, s, env) for s in seeds]), []), float)
        out["mean"].append(float(a[:, 1].mean()))
        out["sd"].append(float(a[:, 1].std(ddof=1)))
        out["p05"].append(float(np.percentile(a[:, 1], 5)))
        out["over"].append(float(a[:, 2].mean()))
        out["gross_mean"].append(float(a[:, 0].mean()))
        print(env.get("off_state"), H, round(out["mean"][-1], 4), round(out["sd"][-1], 4), flush=True)
    return out


def main(reps=2000):
    with Pool(2) as pool:
        main_ = table(pool, reps, m.NET_ENV)
        up = table(pool, reps, m.NET_ENV_UPRIGHT)
    out = {"cond": COND, "net_demo": m.NET_DEMO, "env": {k: list(v) if isinstance(v, tuple) else v for k, v in m.NET_ENV.items()},
           "true_ranges": {k: list(v) for k, v in m.NET_TRUE.items()}, "H": HOURS, "n": reps, **main_, "upright": up}
    json.dump(out, open(f"{RESULTS}/payout_table.json", "w"), indent=1)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 2000)
