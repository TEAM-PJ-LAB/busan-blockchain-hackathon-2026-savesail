"""Net settlement check (PRD C30-C33, v0.9.7; README 5.6). The settlement pays phi x (verified saving - the sail's own
fuel), so the payer's promise is kept against the ship without the sail:

  truth (payer's real gain)  every campaign hour's no-sail fuel minus actual fuel (stopped-sail drag in OFF blocks and
                             idle hours included) minus the generator fuel of the sail's power
  net bound (what is paid)   ON fuel x lb/(1-lb) - feeder-meter kWh x committed kg/kWh - stopped-sail drag at the
                             committed payer-favourable ends (measure.net_bound_kw, independent wind and AIS speed)

Each simulated ship draws its true drag coefficient, propulsive efficiency and generator fuel per kWh inside the
committed ranges (measure.NET_TRUE); stress rows put a true value outside them. Criteria for the current rows (same
binomial test as judge.py, alpha = 0.1%): net bound above the payer's real gain <= 2.5% of campaigns, and the payer never
loses at the largest phi the contract allows (PHI_MAX, payer keeps at least 15%). The v0.9.6 gross settlement of the
same campaigns is shown for comparison.

Finance: phi re-solved for the 12% junior median IRR (econ.py, true-up) with the net payout tables of payout_table.py
(tilting sails lowered in OFF blocks, and sails that stay up), 10 and 12 years, and the smallest net saving per year at
which phi stays within PHI_MAX (the eligibility rule, C34).

Usage: python3 net_check.py [REPS] -> results/net_check.json, results/net_check.md
"""
import json
import math
import os
import sys
from multiprocessing import Pool

import numpy as np

import measure as m
from judge import too_high

RESULTS = os.environ.get("SAVESAIL_RESULTS", "results")
SEED0 = 9_400_000_000
PHI_MAX = 0.85  # C34: the payer keeps at least 15% of the net saving during the term
PHI_V096 = 0.785  # the v0.9.6 contract's phi, for the gross-settlement comparison
COND = dict(ship="bulk", clim="trade", s=0.07, hetero=True, ba=False, det=False)
UP = m.NET_ENV_UPRIGHT
CONDS = [  # key, label, cfg change, envelope, scenario change, true-value overrides, role
    ("tilt", "데모: 기울이는 세일(OFF에 눕힘)", {}, m.NET_ENV, {"off_tilt": True}, {}, "current"),
    ("tilt_s0", "데모, 효과 0", {"s": 0.0}, m.NET_ENV, {"off_tilt": True}, {}, "current"),
    ("up", "세워 두는 세일", {}, UP, {}, {}, "current"),
    ("up_s0", "세워 두는 세일, 효과 0", {"s": 0.0}, UP, {}, {}, "current"),
    ("up_natl", "세워 두는 세일, 북대서양", {"clim": "n_atlantic"}, UP, {}, {}, "current"),
    ("up_calm", "세워 두는 세일, 약한 바람", {"clim": "calm"}, UP, {}, {}, "current"),
    ("up_monsoon", "세워 두는 세일, 계절풍·탱커", {"clim": "monsoon", "ship": "tanker"}, UP, {}, {}, "current"),
    ("up_kw60", "세일 전력 60 kW", {"sail_kw": 60.0}, UP, {}, {}, "current"),
    ("up_kw175", "세일 전력 175 kW", {"sail_kw": 175.0}, UP, {}, {}, "current"),
    ("up_hib20", "재분석 강풍 과소 20%, 북대서양", {"clim": "n_atlantic", "ind_u_hibias": 0.2}, UP, {}, {}, "current"),
    ("up_narrow", "선급 검증으로 저항 계수 범위 0.50~0.60", {}, dict(UP, cd=(0.50, 0.60)), {}, {"park_cd": (0.50, 0.60)}, "current"),
    ("up_cd085", "참 저항 계수 0.85(범위 밖)", {}, UP, {}, {"park_cd": (0.85, 0.85)}, "stress"),
    ("up_aux025", "참 발전기 연료 0.25 kg/kWh(범위 밖)", {}, UP, {}, {"aux_sfoc": (0.25, 0.25)}, "stress"),
    ("tilt_upright", "기울이기로 하고 세워 둠(기록은 정직, 그 그룹은 저항 공제)", {}, m.NET_ENV, {"off_tilt": False}, {}, "current"),
    ("tilt_forged", "세워 두고 눕혔다고 기록(기록 위조)", {}, dict(m.NET_ENV, log_forged=True), {"off_tilt": False}, {}, "stress"),
]


def g(x):
    return x / (1 - x)


def one(args):
    key, cfg, env, sc, tr, seeds = args
    rows = []
    for sd in seeds:
        truth_p = m.net_truth(sd, dict(m.NET_TRUE, **tr))
        c = dict(m.BASE)
        for part in (COND, m.NET_DEMO, cfg, truth_p):
            c.update(part)
        o = m.evaluate(m.prepare(c, sd), dict(sc, net=env))
        n = o["net"]
        ded = n["aux_kg"] + n["drag_kg"]
        rows.append(dict(truth=n["truth_kg"], nos=n["nos_kg"], net_lb=n["W"] * g(o["lb"]) - ded,
                         net_est=n["W"] * g(o["r"]) - n["aux_mid_kg"] - n["drag_mid_kg"], gross_lb=n["W"] * g(o["lb"]),
                         aux=n["aux_kg"], drag=n["drag_kg"],
                         aux_true=n["aux_true_kg"], drag_true=n["drag_true_kg"]))
    return key, rows


def summarize(rows, phi_ref):
    a = {k: np.array([r[k] for r in rows]) for k in rows[0]}
    n = len(rows)
    pos = a["truth"] > 0
    over = int((a["net_lb"] > a["truth"]).sum())
    return dict(
        n=n, over=over / n, over_fail=bool(too_high(over, n, 0.025)),
        # the payment exceeds the payer's real gain (any payment when the gain is not positive)
        payer_loss=float((PHI_MAX * np.maximum(a["net_lb"], 0) > np.maximum(a["truth"], 0)).mean()),
        payer_loss_ref=float((phi_ref * np.maximum(a["net_lb"], 0) > np.maximum(a["truth"], 0)).mean()),
        # what a sail that does not save costs the payer by itself (its power and stopped drag), %p of no-sail fuel
        exposure=float((np.maximum(-a["truth"], 0) / a["nos"]).mean() * 100),
        payout=float((np.maximum(a["net_lb"][pos], 0) / a["truth"][pos]).mean()) if pos.any() else None,
        est_bias=float(((a["net_est"] - a["truth"]) / a["nos"]).mean() * 100),
        net_rate=float((a["truth"] / a["nos"]).mean() * 100),
        gross_over=float((a["gross_lb"] > a["truth"]).mean()),
        gross_loss_ref=float((PHI_V096 * np.maximum(a["gross_lb"], 0) > np.maximum(a["truth"], 0)).mean()),
        gross_ratio=float((a["gross_lb"][pos] / a["truth"][pos]).mean()) if pos.any() else None)


def finance():
    import econ
    pt = json.load(open(os.path.join(RESULTS, "payout_table.json")))
    tables = {"tilted": {k: pt[k] for k in ("H", "mean", "sd")}, "upright": {"H": pt["H"], **{k: pt["upright"][k] for k in ("mean", "sd")}}}
    out = {}
    for state, tb in tables.items():
        econ.H_TABLE = tb
        for T in (10, 12):
            phi = math.ceil(econ.solve_phi(dict(T=T, settle="trueup")) * 1000 - 1e-9) / 1000  # as econ.py reports it
            lo, hi = 1000.0, 4000.0
            for _ in range(14):  # smallest net saving (t/yr, per USD 4M) whose phi stays within PHI_MAX
                mid = (lo + hi) / 2
                lo, hi = (lo, mid) if econ.solve_phi(dict(T=T, settle="trueup", S0=mid)) <= PHI_MAX else (mid, hi)
            C, P = econ.BASE["C"], 750.0
            out[f"{state}_{T}"] = dict(phi=round(float(phi), 4), payer_share=round(1 - float(phi), 4), s0_min=round(hi, 1),
                                       payback_max_y=round(C / (hi * P), 3), eligible=bool(phi <= PHI_MAX))
    return out


def main():
    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 400
    econ_json = os.path.join(RESULTS, "econ.json")
    phi_ref = json.load(open(econ_json))["phi"]["trueup_10"] if os.path.exists(econ_json) else 0.785
    jobs = []
    for i, (key, _, cfg, env, sc, tr, _) in enumerate(CONDS):
        seeds = list(range(SEED0 + i * 100_000, SEED0 + i * 100_000 + reps))
        jobs += [(key, cfg, env, sc, tr, seeds[k::4]) for k in range(4)]
    with Pool(4) as pool:
        res = pool.map(one, jobs)
    rows = {}
    for key, r in res:
        rows.setdefault(key, []).extend(r)
    by = {key: dict(label=lab, role=role, **summarize(rows[key], phi_ref)) for key, lab, _, _, _, _, role in CONDS}
    fails = [k for k, v in by.items() if v["role"] == "current" and (v["over_fail"] or v["payer_loss"] > 0)]
    fin = finance()
    res = dict(reps=reps, phi_max=PHI_MAX, phi_v096=PHI_V096, phi_ref=phi_ref, env=m.NET_ENV, demo=m.NET_DEMO, by=by, fails=fails, finance=fin)
    json.dump(res, open(os.path.join(RESULTS, "net_check.json"), "w"), indent=1, default=list)
    L = ["# 순 절감 정산 점검 (`net_check.py`)", "",
         f"조건마다 캠페인 {reps}회(3,600시간). 지급 기준 = 순 절감 하한, 참값 = 같은 배가 세일이 없을 때와 비교한 지급자의 실제 이득. "
         f"현재 규칙 조건의 기준: 순 하한이 참값을 넘는 비율 2.5% 이하(이항 검정 0.1%), φ {PHI_MAX}에서 지급자 손실 0.", "",
         "| 조건 | 구분 | 순 하한 > 참값 | 지급자 손실(φ 0.85) | 투자자 몫 | 점추정 편향(연료 %p) | 순 절감률 | v0.9.6 총 절감 정산: 참값 대비 | v0.9.6 지급자 손실(φ 0.785) |",
         "|---|---|---|---|---|---|---|---|---|"]
    for k, v in by.items():
        L.append(f"| {v['label']} | {'현재' if v['role'] == 'current' else '범위 밖'} | {v['over']:.1%} | {v['payer_loss']:.1%} | "
                 f"{(v['payout'] or 0):.1%} | {v['est_bias']:+.3f} | {v['net_rate']:.2f}% | {(v['gross_ratio'] or 0):.2f}배 | "
                 f"{v['gross_loss_ref']:.1%} |")
    L += ["", "| 세일 OFF 상태 | 계약 | φ(후순위 IRR 12%) | 지급자 몫 | φ ≤ 0.85가 되는 최소 순 절감(t/년, 설치비 400만 달러) | 순 절감 단순 회수기간 상한 |",
          "|---|---|---|---|---|---|"]
    for k, v in fin.items():
        st, T = k.split("_")
        L.append(f"| {'기울여 눕힘' if st == 'tilted' else '세워 둠'} | {T}년 | {v['phi']:.3f} | {v['payer_share']:.1%} | "
                 f"{v['s0_min']:.0f} | {v['payback_max_y']:.2f}년 |")
    L += ["", f"실패: {fails or '없음'}"]
    open(os.path.join(RESULTS, "net_check.md"), "w").write("\n".join(L) + "\n")
    print(json.dumps(dict(fails=fails, finance=fin)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
