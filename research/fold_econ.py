"""Economics under the v0.9.6 safety-fold rule (PRD C17, risk 25). Folded hours stay in the estimate with their real,
zero saving, so the investor bears the folds. This measures the saving the folds take in the simulated climate (honest
campaigns with and without storm folds on the same seeds) and re-runs the finance model (econ.py, 10-year true-up)
with that loss: at the stated phi, and with phi re-solved to the same 12% junior median IRR (R1).

Usage: python3 fold_econ.py [REPS] -> results/fold_econ.json, results/fold_econ.md
"""
import json
import math
import os
import sys

import numpy as np

import econ
import measure as m

RESULTS = os.environ.get("SAVESAIL_RESULTS", "results")
SEED0 = 9_300_000_000
PRICES = ("flat750", "drop600", "drop460", "ou", "spike")


def sim_loss(reps):
    a, b = [], []
    for j in range(reps):
        st = m.prepare(dict(m.BASE), SEED0 + j)
        a.append(m.evaluate(st)["truth"])
        b.append(m.evaluate(st, {"storm": True})["truth"])
    return 1 - float(np.mean(b)) / float(np.mean(a)), float(np.mean(a)), float(np.mean(b))


def ceil3(x):
    return math.ceil(x * 1000 - 1e-9) / 1000


def main():
    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 400
    loss, t0, t1 = sim_loss(reps)
    phi0 = ceil3(econ.solve_phi(dict(T=10, settle="trueup")))
    rows = []
    for f in (0.0, 0.03, 0.05, round(loss, 4)):
        phif = ceil3(econ.solve_phi(dict(T=10, settle="trueup", fold_loss=f)))
        for phi, which in ((phi0, "same_phi"), (phif, "resolved")):
            for pr in PRICES:
                r = econ.simulate(dict(T=10, settle="trueup", price=pr, fold_loss=f), phi)
                rows.append(dict(fold_loss=f, phi=phi, which=which, price=pr,
                                 **{k: round(float(v), 4) for k, v in r.items() if k != "phi"}))
    res = dict(reps=reps, sim_loss=round(loss, 4), truth_nofold=round(t0, 5), truth_itt=round(t1, 5), phi0=phi0, rows=rows,
               by={f"{w['which']}_{int(round(w['fold_loss'] * 1000))}_{w['price']}": w for w in rows})
    json.dump(res, open(os.path.join(RESULTS, "fold_econ.json"), "w"), indent=1)
    L = ["# 강풍 접기 손실과 금융 구조 (`fold_econ.py`)", "",
         f"ITT(C17 v0.9.6)에서는 접은 시간의 절감이 0으로 정산된다. 시뮬레이션 기후에서 같은 시드의 정직한 캠페인 {reps}회로 잰 "
         f"접기 손실은 절감의 {loss:.1%}(참값 {t0:.4f} → {t1:.4f})다. 10년 누적 재정산, 같은 φ({phi0})와 후순위 IRR 12%로 다시 푼 φ.", "",
         "| 접기 손실 | φ | 기준 | 연료가 | 후순위 IRR 중앙값 | 선순위 손실 | 지급자 NPV 평균(만 달러) | 지급자 손실 |", "|---|---|---|---|---|---|---|---|"]
    for w in rows:
        L.append(f"| {w['fold_loss']:.1%} | {w['phi']:.3f} | {'같은 φ' if w['which'] == 'same_phi' else 'IRR 12%로 다시 품'} | {w['price']} | "
                 f"{w['junior_irr_med']:.2f}% | {w['senior_loss']:.2f}% | {w['payer_npv_mean']:.1f} | {w['payer_loss']:.2f}% |")
    open(os.path.join(RESULTS, "fold_econ.md"), "w").write("\n".join(L) + "\n")
    print(json.dumps(dict(sim_loss=res["sim_loss"], phi0=phi0)))


if __name__ == "__main__":
    main()
