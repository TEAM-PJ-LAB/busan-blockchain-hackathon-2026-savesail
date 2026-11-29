"""Literature-driven robustness checks (docs/evidence.md). Each condition changes one assumption to the value a
source reports, honest campaigns only, same criteria as judge.py (M1 |bias| <= 0.10 %p, M3 false payment <= 2.5%,
M4 coverage >= 97.5%, M8-3 false alarms <= 1%; binomial tests at alpha = 0.1%).

  carryover   sail effect lags each switch by tau minutes (Hu & Wager 2022; Bojinov et al. 2023). Hull surge time
              constant (m + m_a) V / (2R) is about 5-10 min for large merchant ships. Remedy tested: exclude
              max(15 min, 3 tau) after each switch (trans), 6-hour blocks when 3 tau exceeds an hour; in-campaign check
              of the first measured OFF hour against the rest (carry_t).
  speed       part of the sail's effect taken as speed (constant power / constant rpm operation): speed becomes a
              post-treatment covariate (Rosenbaum 1984; Montgomery et al. 2018) measured with error, so the baseline's
              speed slope is attenuated (Carroll et al. 2006). C11 requires the planned speed to be held.
  speed error independent speed through water from AIS + current reanalysis: CMEMS surface current RMSD 0.16 m/s
              (~0.31 kn) per component.
  wind        ERA5 10 m wind RMSE ~1-2 m/s; ERA5 underestimates strong offshore winds (Gandoin & Garza 2024):
              under the v0.9.5 rule honest safety folds the reanalysis fails to confirm settle like refusals (C17).
  safety fold v0.9.5 rule (confirmed folds drop their group) against a payer who reproduces the public estimate and
              fakes the anemometer where the reanalysis confirms; v0.9.6 intention-to-treat rule (folded hours stay).
  instruments torque meter noise 1% (ITTC/ISO 15016 shaft power uncertainty ~1%), fuel meter 5% (IMO flow meter study).
  fouling     power increase 10%/year (in-service studies report up to ~20% within a year without cleaning).

Usage: python3 lit_check.py [REPS]  -> results/lit_check.json, results/lit_check.md
"""
import json
import os
import sys
from multiprocessing import Pool

import numpy as np

import measure as m
from judge import too_high, too_low

RESULTS = os.environ.get("SAVESAIL_RESULTS", "results")
PHI = 0.785  # investor share of the saved fuel value (PRD C4)
SEED0 = 9_100_000_000
CONDS = [
    ("base", "기준", {}, {}),
    ("base_s0", "기준, 효과 0", {"s": 0.0}, {}),
    ("tau0d", "전환 지연 없음(점검 경보율)", {}, {"carry_diag": True}),
    ("tau2", "전환 지연 2분", {}, {"carry_tau": 2, "carry_diag": True}),
    ("tau5", "전환 지연 5분", {}, {"carry_tau": 5, "carry_diag": True}),
    ("tau10", "전환 지연 10분", {}, {"carry_tau": 10, "carry_diag": True}),
    ("tau20", "전환 지연 20분", {}, {"carry_tau": 20, "carry_diag": True}),
    ("tau30", "전환 지연 30분", {}, {"carry_tau": 30, "carry_diag": True}),
    ("tau10_x30", "지연 10분 + 30분 제외", {"trans": 0.5}, {"carry_tau": 10, "carry_diag": True}),
    ("tau20_x60", "지연 20분 + 60분 제외", {"trans": 1.0}, {"carry_tau": 20, "carry_diag": True}),
    ("tau30_L6x90", "지연 30분 + 6시간 블록·90분 제외", {"trans": 1.5, "L": 6}, {"carry_tau": 30, "carry_diag": True}),
    ("x60", "지연 없음 + 60분 제외(비용)", {"trans": 1.0}, {}),
    ("x60_s0", "지연 없음 + 60분 제외, 효과 0", {"trans": 1.0, "s": 0.0}, {}),
    ("L6x90", "지연 없음 + 6시간 블록·90분 제외(비용)", {"trans": 1.5, "L": 6}, {}),
    ("L6x90_s0", "지연 없음 + 6시간 블록·90분 제외, 효과 0", {"trans": 1.5, "L": 6, "s": 0.0}, {}),
    ("kappa0.05", "속력 반응 5%", {}, {"speed_resp": 0.05}),
    ("kappa0.1", "속력 반응 10%", {}, {"speed_resp": 0.1}),
    ("kappa0.25", "속력 반응 25%", {}, {"speed_resp": 0.25}),
    ("kappa0.5", "속력 반응 50%", {}, {"speed_resp": 0.5}),
    ("kappa1", "속력 반응 100%(출력 일정)", {}, {"speed_resp": 1.0}),
    ("vsd0.31", "독립 속력 오차 0.31 kn", {"ind_v_sd": 0.31}, {}),
    ("vsd0.31_s0", "독립 속력 오차 0.31 kn, 효과 0", {"ind_v_sd": 0.31, "s": 0.0}, {}),
    ("vsd0.4", "독립 속력 오차 0.4 kn", {"ind_v_sd": 0.4}, {}),
    ("vsd0.4_s0", "독립 속력 오차 0.4 kn, 효과 0", {"ind_v_sd": 0.4, "s": 0.0}, {}),
    ("usd2", "재분석 풍속 오차 2.0 m/s", {"ind_u_sd": 2.0}, {}),
    ("usd2_s0", "재분석 풍속 오차 2.0 m/s, 효과 0", {"ind_u_sd": 2.0, "s": 0.0}, {}),
    ("storm_g", "강풍 접기, v0.9.5 규칙(확인된 그룹 제외)", {"storm_rule": "group"}, {"storm": True}),
    ("storm_g_hib10", "v0.9.5 규칙 + 재분석 강풍 10% 과소", {"storm_rule": "group", "ind_u_hibias": 0.10}, {"storm": True}),
    ("storm_g_hib20", "v0.9.5 규칙 + 재분석 강풍 20% 과소", {"storm_rule": "group", "ind_u_hibias": 0.20}, {"storm": True}),
    ("storm_b", "기각안: 재분석 13.9 m/s 블록 제외", {"storm_rule": "block"}, {"storm": True}),
    ("storm_b11", "기각안: 재분석 11.0 m/s 블록 제외", {"storm_rule": "block", "storm_ref_ms": 11.0}, {"storm": True}),
    ("storm", "강풍 접기, v0.9.6 ITT(접은 시간도 추정에 남김)", {}, {"storm": True}),
    ("storm_s0", "v0.9.6 ITT, 효과 0", {"s": 0.0}, {"storm": True}),
    ("storm_newbuild", "v0.9.6 ITT, 신조선 모드", {"newbuild": True}, {"storm": True}),
    ("fold5_g", "v0.9.5 규칙, 골라 접기 5%(예보)", {"storm_rule": "group"}, {"storm": True, "att_fold": 0.05}),
    ("fold5o_g", "v0.9.5 규칙, 골라 접기 5%(OFF 잔차)", {"storm_rule": "group"},
     {"storm": True, "att_fold": 0.05, "fold_oracle": True}),
    ("foldg_g", "v0.9.5 규칙, 이득 나는 그룹 모두 접기", {"storm_rule": "group"},
     {"storm": True, "att_fold": 1.0, "fold_oracle": "greedy"}),
    ("fold2_itt", "v0.9.6 ITT, 효과 큰 ON 블록 2% 접기", {}, {"storm": True, "att_fold": 0.02}),
    ("fold5_itt", "v0.9.6 ITT, 효과 큰 ON 블록 5% 접기", {}, {"storm": True, "att_fold": 0.05}),
    ("fold10_itt", "v0.9.6 ITT, 효과 큰 ON 블록 10% 접기", {}, {"storm": True, "att_fold": 0.10}),
    ("sdq1", "토크미터 잡음 1%", {"sd_q": 0.01}, {}),
    ("sdq1_s0", "토크미터 잡음 1%, 효과 0", {"sd_q": 0.01, "s": 0.0}, {}),
    ("sdm5", "유량계 잡음 5%", {"sd_m": 0.05}, {}),
    ("sdm5_s0", "유량계 잡음 5%, 효과 0", {"sd_m": 0.05, "s": 0.0}, {}),
    ("foul10", "오염 연 10%", {"foul": 0.10}, {}),
    ("foul10_dock", "오염 연 10% + 설치 때 선체 청소", {"foul": 0.10, "drydock": True}, {}),
]


GPP = 30  # groups per settlement period (PRD C10)
# what each condition is for: current rule (must pass), the danger before its remedy, the v0.9.5 rule or a rejected
# alternative (shown for comparison), or a breach of the operating rule (must be small or detected, like M8-1)
ROLE = {**{k: "before_remedy" for k in ("tau20", "tau30")},
        **{k: "v095_rule" for k in ("storm_g", "storm_g_hib10", "storm_g_hib20", "fold5_g", "fold5o_g", "foldg_g")},
        **{k: "rejected" for k in ("storm_b", "storm_b11")},
        **{k: "rule_breach" for k in ("kappa0.05", "kappa0.1", "kappa0.25", "kappa0.5", "kappa1")}}
ROLE_KO = dict(current="현재 규칙", before_remedy="대책 전 위험", v095_rule="v0.9.5 규칙(비교)", rejected="기각안",
               rule_breach="운항 규칙 위반")


def unconfirmed(st):
    """Honest folds (ship anemometer >= storm_ms in an ON block) the reanalysis does not confirm (C17). Block rule: no
    hour of the block reaches storm_ref_ms; v0.9.5 group rule: no hour with both readings over their thresholds.
    Each counts as a refusal, and one refusal puts a 30-group period over miss_max_bps (C10). Returns folds,
    unconfirmed folds, share of 30-group periods with one or more. The v0.9.6 ITT rule needs no confirmation."""
    c, camp, G, ng = st["c"], st["camp"], st["c"]["G"], st["ng"]
    cell = st["grp"] * G + st["blk"]
    on = ~st["is_off"]
    Uo, Uref = st["Uo"][camp], st["Uref"][camp]
    cap = np.bincount(cell, (Uo >= c["storm_ms"]) & on, ng * G) > 0
    rule = c.get("storm_rule", "itt")
    if rule == "itt":  # no confirmation: a fold is never a refusal
        return int(cap.sum()), 0, 0.0
    if rule == "group":
        ok = np.bincount(cell, (Uo >= c["storm_ms"]) & (Uref >= c["storm_ref_ms"]) & on, ng * G) > 0
    else:
        ok = np.bincount(cell, Uref >= c["storm_ref_ms"], ng * G) > 0
    bad_g = (cap & ~ok).reshape(ng, G).any(1)
    npd = ng // GPP
    per = bad_g[:npd * GPP].reshape(npd, GPP).any(1)
    return int(cap.sum()), int((cap & ~ok).sum()), float(per.mean())


def one(args):
    k, j = args
    name, _, cfg, sc = CONDS[k]
    c = dict(m.BASE, **cfg)
    st = m.prepare(c, SEED0 + k * 100_000 + j)
    o = m.evaluate(st, sc)
    out = [o["r"], o["truth"], o["lb"], float(o["detected"]), float(o["flags"]["speed"])]
    out += list(unconfirmed(st)) if sc.get("storm") else [0, 0, 0.0]
    if sc.get("att_fold"):  # payer's net gain against the honest storm campaign on the same data, share of ON fuel
        h = m.evaluate(st, {"storm": True})
        x = o["fold_fuel"]
        out += [PHI * (max(h["lb"], 0) - max(o["lb"], 0) * (1 + x)) - x, x, o["fold_groups"] / st["ng"], o["r"] - h["r"]]
    else:
        out += [0.0, 0.0, 0.0, 0.0]
    out.append(o.get("carry_t", 0.0))
    return out


def summarize(k, a):
    name, label, cfg, sc = CONDS[k]
    r, t, lb, det, spd, nfold, nbad, gbad, gain, ffuel, fgrp, dr, ct = a.T
    n = len(r)
    s0 = cfg.get("s", m.BASE["s"]) == 0
    role = ROLE.get(name, "current")
    row = dict(name=name, label=label, role=role, cfg=cfg, sc=sc, n=n, det=round(float(det.mean()), 5),
               speed_flag=round(float(spd.mean()), 5), fail_det=bool(too_high(int(det.sum()), n, 0.01)))
    if s0:
        x = int((lb > 0).sum())
        row.update(false_pay=round(x / n, 5), fail=bool(too_high(x, n, 0.025)) or row["fail_det"])
    else:
        err = (r - t) * 100
        x = int((lb <= t).sum())
        row.update(bias=round(float(err.mean()), 4), p95=round(float(np.percentile(np.abs(err), 95)), 4),
                   cover=round(x / n, 5), pay=round(float((np.maximum(lb, 0) / t).mean()), 4),
                   fail=bool(abs(err.mean()) > 0.10 or too_low(x, n, 0.975)) or row["fail_det"])
    if role == "rule_breach":  # like M8-1/M8-4: the breach either moves the estimate little or is detected
        row["fail"] = bool(abs(row["bias"]) > 0.10 and too_low(int(det.sum()), n, 0.99))
    if sc.get("carry_diag"):  # C19 carryover check: OFF blocks' first measured hour vs the rest, flag at t < -3
        row.update(carry_t=round(float(ct.mean()), 3), carry_flag=round(float((ct < -3).mean()), 5))
    if sc.get("storm"):
        c = dict(m.BASE, **cfg)
        on_blocks = n * (c["camp_h"] // (c["L"] * c["G"])) * (c["G"] - 1)
        row.update(folds=int(nfold.sum()), fold_share=round(float(nfold.sum() / on_blocks), 5),
                   unconfirmed=round(float(nbad.sum() / max(nfold.sum(), 1)), 5), period_hit=round(float(gbad.mean()), 5))
    if sc.get("att_fold"):
        row.update(gain=round(float(gain.mean()) * 100, 4), gain_pos=round(float((gain > 0).mean()), 5),
                   gain_p95=round(float(np.percentile(gain, 95)) * 100, 4), fold_fuel=round(float(ffuel.mean()) * 100, 4),
                   fold_groups=round(float(fgrp.mean()), 5), dr=round(float(dr.mean()) * 100, 4),
                   fail=bool(gain.mean() > 0) or row["fail_det"])
        row.pop("cover"), row.pop("pay")
    return row


def write_md(res):
    L = ["# 문헌 기반 견고성 점검 (`lit_check.py`)", "",
         f"정직한 캠페인 {res['reps']:,}회씩. 판정: 편향 ≤ 0.10%p, 하한 ≤ 참값 비율 ≥ 97.5%, 효과 0에서 지급 ≤ 2.5%, "
         "정직한 운항의 조작 경보 ≤ 1% (이항 검정 α = 0.1%). 근거 문헌은 `docs/evidence.md`.", "",
         "구분: 현재 규칙은 모두 합격해야 한다. 대책 전 위험·v0.9.5 규칙·기각안은 비교용으로, 불합격이 곧 고친 이유다. "
         "운항 규칙 위반은 편향 ≤ 0.10%p이거나 경보 ≥ 99%면 합격(M8-1·M8-4와 같은 기준).", "",
         "| 조건 | 구분 | 편향 %p | 하한 ≤ 참값 | 투자자 몫 | 효과 0 지급 | 경보 | 속력 경보 | 판정 |", "|---|---|---|---|---|---|---|---|---|"]
    for w in res["rows"]:
        f = lambda key, fmt: (fmt.format(w[key]) if key in w else "–")
        L.append(f"| {w['label']} | {ROLE_KO[w['role']]} | {f('bias', '{:+.3f}')} | {f('cover', '{:.2%}')} | {f('pay', '{:.1%}')} | "
                 f"{f('false_pay', '{:.2%}')} | {w['det']:.2%} | {w['speed_flag']:.2%} | {'불합격' if w['fail'] else '합격'} |")
    cd = [w for w in res["rows"] if "carry_t" in w]
    if cd:
        L += ["", "전환 잔류 점검(C19, Bojinov et al. 2023의 자료 기반 잔류 차수 점검): OFF 블록의 첫 측정 시간과 나머지 시간의 "
              "실측/예측 로그 비 차이, 그룹 평균의 t 값. t < −3이면 경보", "", "| 조건 | 편향 %p | 평균 t | 경보 비율 |", "|---|---|---|---|"]
        for w in cd:
            L.append(f"| {w['label']} | {w['bias']:+.3f} | {w['carry_t']:+.2f} | {w['carry_flag']:.2%} |")
    st = [w for w in res["rows"] if "folds" in w]
    if st:
        L += ["", "정직한 강풍 접기(C17): 선박 풍속계 ≥ 17.2 m/s로 접은 ON 블록 중 재분석 확인이 안 된 비율과, 그런 접기가 "
              "한 번이라도 있어 거부 상한을 넘는 30그룹 기간의 비율", "",
              "| 조건 | 접은 블록 | 미확인 비율 | 상한 초과 기간 |", "|---|---|---|---|"]
        for w in st:
            L.append(f"| {w['label']} | {w['folds']:,} | {w['unconfirmed']:.2%} | {w['period_hit']:.2%} |")
    at = [w for w in res["rows"] if "gain" in w]
    if at:
        L += ["", "골라 접기 공격: v0.9.5 규칙에서는 지급자가 재분석 확인이 나는 ON 블록에서 강풍을 꾸며 보고하고 고른 그룹을 추정에서 "
              "뺀다(예보, OFF 블록 잔차, 공개 모델로 이득을 계산하는 탐욕 선택). v0.9.6 ITT에서는 빠지는 시간이 없으므로 효과가 큰 "
              "ON 블록을 접어 추정을 낮추는 것만 가능하다. 이득 = 하한 하락으로 덜 내는 몫(φ = 0.785) − 세일을 접어 더 태운 연료, "
              "ON 연료 대비 %. 판정: 평균 이득 ≤ 0",
              "", "| 조건 | 접은 그룹 | 추정 변화 %p | 더 태운 연료 % | 평균 이득 % | 이득 95% 분위 % | 이득 > 0 비율 | 판정 |",
              "|---|---|---|---|---|---|---|---|"]
        for w in at:
            L.append(f"| {w['label']} | {w['fold_groups']:.2%} | {w['dr']:+.3f} | {w['fold_fuel']:.3f} | {w['gain']:+.3f} | "
                     f"{w['gain_p95']:+.3f} | {w['gain_pos']:.2%} | {'불합격' if w['fail'] else '합격'} |")
    open(os.path.join(RESULTS, "lit_check.md"), "w").write("\n".join(L) + "\n")


def main():
    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    rows = []
    with Pool(os.cpu_count() or 1) as pool:
        for k in range(len(CONDS)):
            a = np.array(pool.map(one, [(k, j) for j in range(reps)], chunksize=50))
            rows.append(summarize(k, a))
            print(json.dumps({x: rows[-1][x] for x in rows[-1] if x not in ("cfg", "sc")}, ensure_ascii=False), flush=True)
    res = dict(reps=reps, rows=rows, fails=[w["name"] for w in rows if w["fail"] and w["role"] in ("current", "rule_breach")],
               shown_failing=[w["name"] for w in rows if w["fail"] and w["role"] not in ("current", "rule_breach")],
               by={w["name"].replace(".", "_"): w for w in rows})  # keyed access for docs markers (check_numbers.py)
    json.dump(res, open(os.path.join(RESULTS, "lit_check.json"), "w"), indent=1, ensure_ascii=False)
    write_md(res)


if __name__ == "__main__":
    main()
