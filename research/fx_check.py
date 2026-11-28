"""Won-denominated senior tranche with dollar cash flows (README 11 risk 15, PRD R11).

The senior tranche is sized in dollars as in econ.py (P2 of conservative-price cash covers debt service x 1.5) but
owed in won, so a stronger won raises the dollars each instalment needs. 10-year contract, cumulative true-up,
phi = 0.785, 20,000 paths, every fuel price path of econ.py, crossed with:
  flat        no FX move
  krw_up10/20/30   won 10 / 20 / 30% stronger from year 2 and staying there (stress, no hedge)
  rw10        log won/dollar random walk, 10% a year (an assumption, not a forecast)
Reported: senior non-repayment probability, junior median IRR. Usage: python3 fx_check.py -> results/fx_check.json
"""
import json
import os

import econ

RESULTS = os.environ.get("SAVESAIL_RESULTS", "results")
PRICES = ("flat750", "drop600", "drop460", "ou", "spike")
FX = ("flat", "krw_up10", "krw_up20", "krw_up30", "rw10")
PHI = 0.785


def main():
    out = dict(phi=PHI, rows={})
    for fx in FX:
        out["rows"][fx] = {}
        for pr in PRICES:
            r = econ.simulate(dict(T=10, settle="trueup", price=pr, fx=fx), PHI)
            out["rows"][fx][pr] = dict(senior_loss=round(r["senior_loss"], 4), junior_irr_med=round(r["junior_irr_med"], 2))
    out["worst"] = {fx: max(v["senior_loss"] for v in out["rows"][fx].values()) for fx in FX}
    json.dump(out, open(os.path.join(RESULTS, "fx_check.json"), "w"), indent=1)
    print(json.dumps(out["worst"]))
    for fx in FX:
        print(fx, {pr: v["senior_loss"] for pr, v in out["rows"][fx].items()})


if __name__ == "__main__":
    main()
