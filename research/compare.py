"""Head-to-head comparison with the methods SaveSail competes against (README 10, PRD R11).

Every method settles the SAME simulated campaign: grids A, B and D with the seeds of run_grid.py, so the SaveSail
rows reproduce results/judgement.json run for run and every other method is paired with them.

  SS    SaveSail: pre-committed random OFF block (1 of 5), 95% lower bound (adopted method, PRD 1.2)
  NB    SaveSail newbuild mode (C28): same schedule, no pre-installation data
  BA    before/after (ISO 19030 type, what a FEET-type savings contract settles on): sail ON in every campaign hour,
        baseline model from pre-installation data, point estimate
  BAS   BA minus a safety margin: the 97.5th percentile of BA's error on this run's effect-0 conditions (an oracle
        margin fitted on the answers, the best case BA can get for the same 2.5% overpayment limit)
  OCc   ON/OFF picked by the crew (DNV RP on/off method, no pre-commitment): the block with the weakest forecast
        sail thrust in each group. Estimator and bound as SS
  OCp   picked by the payer, who watches the ship's performance monitor: OFF at the first block start whose last hour
        ran better than the model (savings look smaller). Estimator and bound as SS
  OCm   picked by the maker / investor side: OFF at the first block start whose last hour ran worse
  FT    FEET-type on/off transition analysis (GCMD methodology for the FEET pay-as-you-save fund, LR review 2026-11:
        on/off transitions during normal operation, screened for consistent conditions; the GCMD report gives the mean
        saving over the valid transitions with a 95% confidence interval): the crew's schedule (OCc), each OFF block
        compared with each adjacent ON block whose independent wind (+-1 m/s), wind angle (+-15 deg) and speed (+-0.2 kn)
        match, metered fuel, no baseline model; estimate = mean saving over the valid pairs, settled at it. Our
        reconstruction from the public descriptions; the screening details are not published
  FTL   FT settled at the lower end of that 95% interval (mean - 1.96 x standard error of the pair savings)
  MP    maker's prediction: claimed sail thrust curve x measured weather, converted to fuel with the shop-test SFOC
        curve; no baseline, no OFF. The claim equals the real effect (a sail performing as promised). On effect-0
        conditions the sail does nothing while the claim stays at the 6% nominal
  MPr   as MP with the claim off by the per-ship performance uncertainty the economics model assumes (lognormal, sd 0.30,
        mean 1; econ.BASE perf_sd): the claim is a forecast and the real sail lands around it

Settled rate: SS/NB/OC* max(lower bound, 0); BA, MP* max(estimate, 0); BAS max(estimate - margin, 0).
Truth: SS/NB/OC* the fuel saving over the commanded-ON hours (measure.evaluate); BA/MP* over every campaign hour
(sail always ON).

Usage: python3 compare.py run SHARD NSHARDS [--reps N]   -> results/raw/cmp/CMP_<SHARD>.jsonl
       python3 compare.py judge                         -> results/compare.json, results/compare.md
"""
import glob
import json
import os
import sys
import time
from multiprocessing import Pool

import numpy as np

import measure as m
from grids import GRIDS
from judge import too_high

RESULTS = os.environ.get("SAVESAIL_RESULTS", "results")
GRID_SET = ("A", "B", "D")
REPS, CHUNK = 2000, 250
MP_NOMINAL = 0.06
METHODS = ("SS", "NB", "BA", "BAS", "OCc", "OCp", "OCm", "FT", "FTL", "MP", "MPr")
PERF_SD = 0.30  # econ.BASE perf_sd


def seed_base(grid, ci):  # run_grid.chunk_job
    return (ord(grid[0]) - 64 + 10 * (len(grid) - 1)) * 100_000_000 + ci * 100_000


def chosen(st, rule, rng):
    """OFF block of each group chosen by a party instead of the committed random draw."""
    c, ng, G, L = st["c"], st["ng"], st["c"]["G"], st["c"]["L"]
    if rule == "conv":
        fc = st["raw"] * np.exp(rng.normal(0, 0.3, st["n"]))  # forecast thrust, as in the withholding attack
        j = fc.reshape(ng, G, L).mean(2).argmin(1)
    else:
        res = np.log(st["nos"][st["camp"]]) - np.log(st["P0"])  # performance-monitor residual (sail effect removed)
        prev = np.concatenate([[0.0], res[:-1]])[np.arange(ng)[:, None] * G * L + np.arange(G)[None, :] * L]
        hit = (prev > 0) if rule == "maker" else (prev < 0)
        hit[:, -1] = True
        j = hit.argmax(1)
    return st["blk"] == j[st["grp"]]


def transitions(st, off):
    """FT estimate on the schedule `off`: adjacent ON/OFF block pairs with matching conditions, metered fuel."""
    c, camp, ng, G, L = st["c"], st["camp"], st["ng"], st["c"]["G"], st["c"]["L"]
    ell_a = st["ell"][camp] * (1 - st["s_h"] * ~off)
    meas = m.fuel_of(c, st, ell_a, camp) * st["m_fuel"][camp]
    w = st["tw"] * st["obs"][camp]
    nb = ng * G
    cell = np.repeat(np.arange(nb), L)
    sw = np.bincount(cell, w, nb)
    mean = lambda x: np.bincount(cell, x * w, nb) / np.where(sw > 0, sw, np.nan)  # noqa: E731
    f, u, th, v = mean(meas), mean(st["Uref"][camp]), mean(st["thref"][camp]), mean(st["Vind"][camp])
    d, b_off = mean(st["D"][camp]), np.bincount(cell, off, nb) > 0
    i = np.arange(nb - 1)
    pair = (b_off[i] != b_off[i + 1]) & (np.abs(u[i] - u[i + 1]) <= 1.0) & (np.abs(th[i] - th[i + 1]) <= 15) & \
        (np.abs(v[i] - v[i + 1]) <= 0.2) & (d[i] == d[i + 1]) & np.isfinite(f[i]) & np.isfinite(f[i + 1])
    if not pair.any():
        return 0.0, 0.0, 0
    on_i = np.where(b_off[i], i + 1, i)[pair]
    off_i = np.where(b_off[i], i, i + 1)[pair]
    sv = 1 - f[on_i] / f[off_i]  # saving of each valid transition
    se = float(sv.std(ddof=1) / np.sqrt(sv.size)) if sv.size > 1 else float("inf")
    return float(sv.mean()), float(sv.mean() - 1.96 * se), int(sv.size)


def maker_prediction(st, kappa):
    c, camp = st["c"], st["camp"]
    ell_n = st["ell"][camp]
    if c["s"] > 0:
        claim = np.minimum(kappa * st["s_h"], 0.9)
    else:
        raw = st["raw"]
        claim = np.minimum(MP_NOMINAL * raw / max(raw.mean(), 1e-9), 0.45) if c["hetero"] else np.full(st["n"], MP_NOMINAL)
    ell_a = ell_n * (1 - st["s_h"])  # sail ON in every hour
    nos, act = m.fuel_of(c, st, ell_n, camp), m.fuel_of(c, st, ell_a, camp)
    shaft = ell_a * st["m_q"][camp]  # torque-meter load
    shop = lambda e: e * np.polyval(m.SHOP, e)
    rate = 1 - shop(shaft).sum() / shop(shaft / (1 - claim)).sum()
    return float(rate), float((nos - act).sum() / nos.sum())


def chunk_job(args):
    grid, ci, cond, rep0, n = args
    c = dict(m.BASE, **cond)
    out = {k: [] for k in ("t", "ss_r", "ss_lb", "nb_r", "nb_lb", "ba_r", "ba_t", "mp", "mpr", "mp_t",
                           "occ_r", "occ_lb", "occ_t", "ocp_r", "ocp_lb", "ocp_t", "ocm_r", "ocm_lb", "ocm_t", "ft", "ft_lb", "ft_n")}
    R = lambda x: round(float(x), 6)
    for j in range(rep0, rep0 + n):
        sd = seed_base(grid, ci) + j
        st = m.prepare(c, sd)
        o = m.evaluate(st)  # caches st["P0"]
        out["t"].append(R(o["truth"]))
        out["ss_r"].append(R(o["r"]))
        out["ss_lb"].append(R(o["lb"]))
        out["ba_r"].append(R(o["r_ba"]))
        out["ba_t"].append(R(o["truth_ba"]))
        nb = m.evaluate(dict(st, c=dict(c, newbuild=True)))
        out["nb_r"].append(R(nb["r"]))
        out["nb_lb"].append(R(nb["lb"]))
        rng = np.random.default_rng(sd + 3_333_333)
        for key, rule in (("occ", "conv"), ("ocp", "payer"), ("ocm", "maker")):
            off_c = chosen(st, rule, rng)
            a = m.evaluate(dict(st, is_off=off_c))
            if key == "occ":  # FEET-type transition analysis on the crew's schedule
                ft, ft_lb, npair = transitions(st, off_c)
                out["ft"].append(R(ft))
                out["ft_lb"].append(R(max(ft_lb, -1.0)))
                out["ft_n"].append(npair)
            out[f"{key}_r"].append(R(a["r"]))
            out[f"{key}_lb"].append(R(a["lb"]))
            out[f"{key}_t"].append(R(a["truth"]))
        mp, mt = maker_prediction(st, 1.0)
        kappa = float(np.exp(rng.normal(-PERF_SD ** 2 / 2, PERF_SD)))  # claim / real effect of this ship
        mpr, _ = maker_prediction(st, kappa)
        out["mp"].append(R(mp))
        out["mpr"].append(R(mpr))
        out["mp_t"].append(R(mt))
    return dict(grid=grid, cond=ci, cfg=cond, rep0=rep0, n=n, v=out)


def jobs(reps):
    js = []
    for g in GRID_SET:
        for ci, cond in enumerate(GRIDS[g]()):
            for rep0 in range(0, reps, CHUNK):
                js.append((g, ci, cond, rep0, min(CHUNK, reps - rep0)))
    return js


def run(shard, nshards, reps):
    os.makedirs(f"{RESULTS}/raw/cmp", exist_ok=True)
    path = f"{RESULTS}/raw/cmp/CMP_{shard}.jsonl"
    done = set()
    if os.path.exists(path):
        done = {(d["grid"], d["cond"], d["rep0"]) for d in map(json.loads, open(path))}
    todo = [j for k, j in enumerate(jobs(reps)) if k % nshards == shard and (j[0], j[1], j[3]) not in done]
    t = time.time()
    with Pool(os.cpu_count() or 1) as pool, open(path, "a") as f:
        for i, res in enumerate(pool.imap_unordered(chunk_job, todo)):
            f.write(json.dumps(res) + "\n")
            f.flush()
            print(f"CMP shard {shard}: {i + 1}/{len(todo)} chunks, {time.time() - t:.0f}s", flush=True)


# ---------------------------------------------------------------- judging
def load():
    agg, seen = {}, set()
    lines = sorted((json.loads(x) for p in glob.glob(f"{RESULTS}/raw/cmp/*.jsonl") for x in open(p)),
                   key=lambda d: (d["grid"], d["cond"], d["rep0"]))
    for d in lines:
        k = (d["grid"], d["cond"], d["rep0"])
        if k in seen:
            continue
        seen.add(k)
        a = agg.setdefault((d["grid"], d["cond"]), dict(cfg=d["cfg"], v={}))
        for kk, vv in d["v"].items():
            a["v"].setdefault(kk, []).extend(vv)
    return {k: dict(cfg=a["cfg"], v={kk: np.array(vv) for kk, vv in a["v"].items()}) for k, a in agg.items()}


def settle(v, meth, margin):
    """(estimate, settled rate, truth) arrays of one method."""
    if meth == "SS":
        return v["ss_r"], np.maximum(v["ss_lb"], 0), v["t"]
    if meth == "NB":
        return v["nb_r"], np.maximum(v["nb_lb"], 0), v["t"]
    if meth == "BA":
        return v["ba_r"], np.maximum(v["ba_r"], 0), v["ba_t"]
    if meth == "BAS":
        return v["ba_r"], np.maximum(v["ba_r"] - margin, 0), v["ba_t"]
    if meth in ("OCc", "OCp", "OCm"):
        k = meth.lower()
        return v[f"{k}_r"], np.maximum(v[f"{k}_lb"], 0), v[f"{k}_t"]
    if meth == "FT":
        return v["ft"], np.maximum(v["ft"], 0), v["occ_t"]
    if meth == "FTL":
        return v["ft"], np.maximum(v["ft_lb"], 0), v["occ_t"]
    if meth == "MP":
        return v["mp"], np.maximum(v["mp"], 0), v["mp_t"]
    if meth == "MPr":
        return v["mpr"], np.maximum(v["mpr"], 0), v["mp_t"]
    raise ValueError(meth)


def judge():
    agg = load()
    res = dict(conditions=len(agg), runs=int(sum(a["v"]["t"].size for a in agg.values())), grids=list(GRID_SET))
    for key, keep in (("all", lambda cfg: True), ("no_dock", lambda cfg: not cfg.get("drydock", False))):
        sub = {k: a for k, a in agg.items() if keep(a["cfg"])}
        ba0 = np.concatenate([a["v"]["ba_r"] - a["v"]["ba_t"] for a in sub.values() if a["cfg"]["s"] == 0])
        margin = float(np.percentile(ba0, 97.5))  # fitted on this subset's answers: the best case for BAS
        rows, pool = judge_rows(sub, margin)
        sfx = "" if key == "all" else "_no_dock"
        res[f"margin_BAS{sfx}"] = round(margin * 100, 4)
        res[f"summary{sfx}"] = summary(pool, rows)
        if key == "all":
            res["rows"] = rows
    os.makedirs(RESULTS, exist_ok=True)
    json.dump(res, open(f"{RESULTS}/compare.json", "w"), indent=1)
    write_md(res)


def judge_rows(agg, margin):
    rows = []
    pool = {mt: dict(n0=0, fp=0, n1=0, over=0, pay=[], abs_err=[], over_amt=[], gap=[], safe=0, nc=0) for mt in METHODS}
    for (g, ci), a in sorted(agg.items()):
        s = a["cfg"]["s"]
        row = dict(grid=g, cond=ci, s=s, hetero=a["cfg"].get("hetero"), drydock=bool(a["cfg"].get("drydock", False)),
                   n=int(a["v"]["t"].size))
        for mt in METHODS:
            r, x, t = settle(a["v"], mt, margin)
            e = (r - t) * 100
            d = dict(bias=round(float(e.mean()), 4), p95=round(float(np.percentile(np.abs(e), 95)), 4))
            q = pool[mt]
            q["abs_err"].append(float(np.abs(e).mean()))
            if s == 0:
                fp = int((x > 0).sum())
                d["false_pay"] = round(fp / t.size, 5)
                d["fp_fail"] = bool(too_high(fp, t.size, 0.025))
                q["n0"] += t.size
                q["fp"] += fp
            else:
                ov = int((x > t).sum())
                pay = x / t
                d.update(overpay=round(ov / t.size, 5), ov_fail=bool(too_high(ov, t.size, 0.025)),
                         pay_mean=round(float(pay.mean()), 4), pay_p05=round(float(np.percentile(pay, 5)), 4),
                         pay_p95=round(float(np.percentile(pay, 95)), 4),
                         over_amt=round(float(np.maximum(pay - 1, 0).mean()), 4))
                q["n1"] += t.size
                q["over"] += ov
                q["pay"].append(pay)
                q["over_amt"].append(float(np.maximum(pay - 1, 0).mean()))
                q["gap"].append(float(np.abs(pay - 1).mean()))
            # safe in this condition: |bias| <= 0.10%p (M1) and no evidence of paying more than truth above 2.5% (M3/M4)
            d["safe"] = bool(abs(d["bias"]) <= 0.10 and not d.get("fp_fail", False) and not d.get("ov_fail", False))
            q["safe"] += d["safe"]
            q["nc"] += 1
            row[mt] = d
        rows.append(row)
    return rows, pool


def summary(pool, rows):
    summ = {}
    for mt in METHODS:
        p = pool[mt]
        pay = np.concatenate(p["pay"]) if p["pay"] else np.array([np.nan])
        per = [r[mt] for r in rows]
        summ[mt] = dict(
            false_pay=round(p["fp"] / max(p["n0"], 1), 5), overpay=round(p["over"] / max(p["n1"], 1), 5),
            pay_mean=round(float(pay.mean()), 4), pay_sd=round(float(pay.std()), 4),
            pay_p05=round(float(np.percentile(pay, 5)), 4),
            pay_p01=round(float(np.percentile(pay, 1)), 4), pay_max=round(float(pay.max()), 4),
            over_amt=round(float(np.mean(p["over_amt"])), 4), abs_gap=round(float(np.mean(p["gap"])), 4),
            worst_bias=round(max(abs(d["bias"]) for d in per), 4), mean_abs_err=round(float(np.mean(p["abs_err"])), 4),
            fp_fail=sum(d.get("fp_fail", False) for d in per), ov_fail=sum(d.get("ov_fail", False) for d in per),
            safe=p["safe"], of=p["nc"], off_share=0.2 if mt in ("SS", "NB", "OCc", "OCp", "OCm", "FT", "FTL") else 0.0)
    return summ


def write_md(res):
    summ, rows, margin = res["summary"], res["rows"], res["margin_BAS"] / 100
    lab = dict(SS="SaveSail", NB="SaveSail 신조선", BA="전후 비교", BAS="전후 비교+안전 여유", OCc="ON/OFF 승무원 선택",
               OCp="ON/OFF 지급자 선택", OCm="ON/OFF 제조사 선택", FT="FEET식 전환 비교", FTL="FEET식 전환 비교(신뢰구간 하한)", MP="제조사 예측(약속과 실제가 같을 때)", MPr="제조사 예측(실제 성능 불확실성 반영)")
    md = ["# 경쟁 방식 비교 (compare.py)", "",
          f"격자 {'·'.join(GRID_SET)} {len(rows)}개 조건, 조건당 {rows[0]['n'] if rows else 0}회, 모든 방식이 같은 캠페인을 정산.",
          f"BAS 안전 여유(효과 0 조건 전후 비교 오차의 97.5백분위): {margin * 100:.3f}%p", "",
          "| 방식 | 안전 조건 | 효과 0 잘못 지급 | 과다 지급(효과>0) | 투자자 몫 평균 | 몫 하위 5% | 몫 최대 | 평균 초과 지급 | 몫 오차 평균 | 최대 편향(%p) | OFF |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for title, sm in (("", summ), ("선체 청소 조건 제외", res["summary_no_dock"])):
        if title:
            md += ["", f"### {title} (BAS 안전 여유 {res['margin_BAS_no_dock']:.3f}%p)", "", md[5], md[6]]
        for mt in METHODS:
            x = sm[mt]
            md.append(f"| {lab[mt]} | {x['safe']}/{x['of']} | {x['false_pay'] * 100:.2f}% | {x['overpay'] * 100:.2f}% | "
                      f"{x['pay_mean'] * 100:.1f}% | {x['pay_p05'] * 100:.1f}% | {x['pay_max'] * 100:.0f}% | "
                      f"{x['over_amt'] * 100:.2f}% | {x['abs_gap'] * 100:.1f}% | {x['worst_bias']:.3f} | {x['off_share'] * 100:.0f}% |")
    md += ["", "안전 조건: 편향 ≤ 0.10%p이고 효과 0 잘못 지급·과다 지급이 2.5%를 넘는다는 근거가 없는(단측 이항 0.1%) 조건 수."]
    open(f"{RESULTS}/compare.md", "w").write("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    if sys.argv[1] == "run":
        reps = int(sys.argv[5]) if len(sys.argv) > 5 and sys.argv[4] == "--reps" else REPS
        run(int(sys.argv[2]), int(sys.argv[3]), reps)
    else:
        judge()
