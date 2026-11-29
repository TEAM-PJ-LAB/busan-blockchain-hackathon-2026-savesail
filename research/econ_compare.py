"""Who carries what under each way of financing the same sail (README 10, PRD R11). Same ship, same 20,000 paths.

Every structure draws the same per-ship performance (lognormal sd 0.30), yearly variation and fuel price paths as
econ.py, with econ.BASE (installation 4.0 M USD, 1,500 t/yr expected, O&M 2%/yr, discount 8%, 10-year term, five
years after it):

  SS     SaveSail: payer pays phi x verified saving, cumulative true-up at the measured payout ratio (econ.simulate,
         settle="trueup", phi = 0.785); campaign OFF time (year 1 20%, later 5%) costs real savings
  LEASE  fixed lease (maker lease, DB Securities' scrubber lease-receivable STO): a fixed annual payment for the term
  MP     savings contract settled on the maker's prediction: pays phi x expected saving for the weather, whatever
         the sail really does (the prediction cannot see performance)
  BA     savings contract settled on before/after: pays phi x actual saving x the before/after payout ratio of this
         ship, normal with compare.py's mean and sd over the conditions without a hull cleaning at installation (a
         cleaning makes before/after far worse, so leaving it out is the best case for BA; sail ON all year, no OFF loss)
  OWN    payer buys the sail: 20% equity, 80% loan with the KOBC special guarantee (5% rate, 2%p interest subsidy
         for 6 years, 7-year amortizing), payer carries O&M

Investors of LEASE, MP and BA are priced to the same median investor IRR as SaveSail (one tranche, cash after O&M):
LEASE by its fixed payment, MP and BA by phi. Then the payer's side is compared on equal investor terms.
Competitors get no OFF loss and no measurement noise beyond what compare.py measured (the best case for them).
SaveSail keeps econ.py's conservative OFF time (year 1 20%, later 5%); the row SS_d uses the design's own OFF share
(year 1: 3,600 campaign hours x 20% of 6,000 sailing hours = 12%; later 900 x 20% / 6,000 = 3%) with phi re-solved
to the same investor IRR. "decomposition" (fuel price flat) splits SaveSail's gap to the lease: OFF time, then the
rest with no OFF time and no lower-bound haircut (the price of moving performance risk to investors).
Payer default (section "default"): the payer walks away after two cash-negative contract years in a row (cash =
saving - payment, minus O&M where the payer carries it). Payments stop, the sail is repossessed (no saving after),
and the investor or lender recovers R x the straight-line book value left (R = 0, 30%, 60%: an assumption, no
source). Investor IRR then uses the cash actually received.

Usage: python3 econ_compare.py   -> results/econ_compare.json, .md (needs results/compare.json for BA)
"""
import json
import os

import numpy as np

import econ as E

RESULTS = os.environ.get("SAVESAIL_RESULTS", os.path.join(os.path.dirname(os.path.abspath(__file__)), "results"))
PRICES = ("flat750", "drop600", "drop460", "ou", "spike")
PHI_SS = 0.785


def draws(price, c):
    rng = np.random.default_rng(c["seed"])
    n, T, Y = c["n"], c["T"], c["T"] + c["post"]
    perf = np.exp(rng.normal(-c["perf_sd"] ** 2 / 2, c["perf_sd"], n))
    yr = np.exp(rng.normal(-c["yr_sd"] ** 2 / 2, c["yr_sd"], (n, Y)))
    P = E.price_paths(price, n, Y, rng)
    return rng, perf, yr, P


def ss_pay(c, perf, yr, P, rng, off=(0.80, 0.95), phi=PHI_SS, ideal=False):
    """SaveSail payments: econ.simulate's true-up rule on the same draws (same random stream order). phi=None solves
    phi for the investor target c["target"]; ideal=True settles at the true saving (no lower-bound haircut)."""
    n, T, Y = c["n"], c["T"], c["T"] + c["post"]
    on = np.full(Y, 1.0)
    on[:T] = off[1]
    on[0] = off[0]
    val = c["S0"] * perf[:, None] * yr * on * P
    Hcum = c["camp1_h"] + c["campN_h"] * np.arange(T)
    inc = rng.standard_normal((n, T)) * np.sqrt(np.diff(np.concatenate([[0], Hcum])))
    z = np.cumsum(inc, 1) / np.sqrt(Hcum)
    m, s = E.h_of(Hcum)
    hy = np.ones((n, T)) if ideal else np.clip(m + s * z, 0, 1.05)

    def pays(f):
        paid = np.maximum.accumulate(f * np.cumsum(val[:, :T], 1) * hy, axis=1)
        return np.diff(np.concatenate([np.zeros((n, 1)), paid], 1), axis=1)

    if phi is None:
        phi = solve_phi(lambda f: investor_irr(pays(f), c), c["target"])
    return val, pays(phi), phi


DESIGN_OFF = (1 - 0.2 * 3600 / 6000, 1 - 0.2 * 900 / 6000)


def payer_stats(val, pay, c, opex_payer, upfront=0.0):
    T, Y = c["T"], c["T"] + c["post"]
    d = (1 + c["disc"]) ** -np.arange(1, Y + 1)
    fee = np.zeros(Y)
    fee[T:] = c["opex"] * c["C"]  # after the term the payer owns the sail and its O&M
    if opex_payer:
        fee[:] = c["opex"] * c["C"]
    cash = val.copy()
    cash[:, :T] -= pay
    cash -= fee
    npv = (cash * d).sum(1) - upfront
    neg_year = (cash[:, :T] < 0).any(1)
    return dict(npv_mean=float(npv.mean() / 1e4), npv_p10=float(np.percentile(npv, 10) / 1e4),
                npv_p01=float(np.percentile(npv, 1) / 1e4), loss=float((npv < 0).mean() * 100),
                neg_year=float(neg_year.mean() * 100), upfront=upfront / 1e4)


def investor_irr(pay, c):
    cf = np.column_stack([np.full(pay.shape[0], -c["C"]), pay - c["opex"] * c["C"]])
    return E.irr(cf)


RECOVERY = (0.0, 0.3, 0.6)
DEFAULT_PRICES = ("flat750", "drop600", "drop460")


def default_stats(val, pay, c, opex_payer, upfront=0.0, principal=None):
    """Two cash-negative years in a row -> the payer stops paying; see the module docstring."""
    n, T, Y = c["n"], c["T"], c["T"] + c["post"]
    om = c["opex"] * c["C"]
    cash = val[:, :T] - pay - (om if opex_payer else 0.0)
    neg = cash < 0
    two = neg[:, 1:] & neg[:, :-1]
    hit = two.any(1)
    d = np.where(hit, two.argmax(1) + 1, T)  # last year the payer pays
    alive = np.arange(T)[None, :] <= d[:, None]
    disc = (1 + c["disc"]) ** -np.arange(1, Y + 1)
    pc = np.zeros((n, Y))
    pc[:, :T] = np.where(alive, cash, 0.0)
    post = val[:, T:] - om
    pc[:, T:] = np.where(hit[:, None], 0.0, post)
    npv = (pc * disc).sum(1) - upfront
    res = dict(default=float(hit.mean() * 100), payer_npv_mean=float(npv.mean() / 1e4),
               payer_npv_p10=float(np.percentile(npv, 10) / 1e4), payer_loss=float((npv < 0).mean() * 100))
    base = c["C"] if principal is None else principal
    for R in RECOVERY:
        rec = np.zeros((n, T))
        rows = np.flatnonzero(hit & (d + 1 < T))
        rec[rows, d[rows] + 1] = R * c["C"] * (T - d[rows] - 1) / T
        recv = np.where(alive, pay - (0.0 if opex_payer else om), 0.0) + rec
        ir = E.irr(np.column_stack([np.full(n, -base), recv]))
        res[f"inv_loss_R{int(R * 100)}"] = float((ir < 0).mean() * 100)
        res[f"inv_irr_p10_R{int(R * 100)}"] = float(np.percentile(ir, 10) * 100)
        res[f"inv_irr_med_R{int(R * 100)}"] = float(np.median(ir) * 100)
    return res


def solve_phi(f, target, lo=0.2, hi=2.0):
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if np.median(f(mid)) >= target else (mid, hi)
    return hi


def main():
    c = dict(E.BASE, T=10)
    cmp = json.load(open(os.path.join(RESULTS, "compare.json")))
    ba = cmp["summary_no_dock"]["BA"]
    out = dict(assumptions=dict(C=c["C"], S0=c["S0"], perf_sd=c["perf_sd"], T=c["T"], post=c["post"], disc=c["disc"],
                                phi_ss=PHI_SS, own=dict(equity=0.2, rate=0.05, subsidy=0.02, subsidy_years=6, tenor=7),
                                ba_pay_mean=ba["pay_mean"], ba_pay_sd=ba["pay_sd"]), prices={})
    for price in PRICES:
        rng, perf, yr, P = draws(price, c)
        val_ss, pay_ss, _ = ss_pay(c, perf, yr, P, rng)
        irr_ss = investor_irr(pay_ss, c)
        target = float(np.median(irr_ss)) if price == "flat750" else out["target_irr"]
        if price == "flat750":
            out["target_irr"] = target
        Y, T = c["T"] + c["post"], c["T"]
        val = c["S0"] * perf[:, None] * yr * P  # competitors: no OFF time
        exp_val = c["S0"] * yr[:, :T] * P[:, :T]  # maker's prediction: expected saving for the weather and price
        rb = np.random.default_rng(c["seed"] + 99)
        e_ba = np.clip(rb.normal(ba["pay_mean"], ba["pay_sd"], c["n"]), 0, None)[:, None]  # per-ship persistent
        rows = {}
        rows["SS"] = dict(phi=PHI_SS, **payer_stats(val_ss, pay_ss, c, False),
                          inv_irr_med=float(np.median(irr_ss) * 100), inv_irr_p10=float(np.percentile(irr_ss, 10) * 100),
                          inv_loss=float((irr_ss < 0).mean() * 100))
        c["target"] = target
        rng2, perf2, yr2, P2 = draws(price, c)  # same draws again for the design-OFF row
        val_d, pay_d, phi_d = ss_pay(c, perf2, yr2, P2, rng2, off=DESIGN_OFF, phi=out.get("phi_SS_d"))
        out.setdefault("phi_SS_d", phi_d)
        irr_d = investor_irr(pay_d, c)
        if price == "flat750":
            dec = dict(econ_off=payer_stats(val_ss, pay_ss, c, False)["npv_mean"],
                       design_off=payer_stats(val_d, pay_d, c, False)["npv_mean"])
            for k, kw in (("no_off", dict(off=(1.0, 1.0))), ("no_off_ideal", dict(off=(1.0, 1.0), ideal=True))):
                rr, pp, yy, PP = draws(price, c)
                v_, p_, f_ = ss_pay(c, pp, yy, PP, rr, phi=None, **kw)
                dec[k] = payer_stats(v_, p_, c, False)["npv_mean"]
                dec[f"phi_{k}"] = f_
            out["decomposition"] = dec
        rows["SS_d"] = dict(phi=out["phi_SS_d"], **payer_stats(val_d, pay_d, c, False),
                            inv_irr_med=float(np.median(irr_d) * 100), inv_irr_p10=float(np.percentile(irr_d, 10) * 100),
                            inv_loss=float((irr_d < 0).mean() * 100))
        # fixed lease priced to the target IRR (no performance risk for the lessor)
        lease = c["C"] / E.annuity_factor(target, T) + c["opex"] * c["C"] if price == "flat750" else out["lease"]
        out.setdefault("lease", lease)
        pay_l = np.full((c["n"], T), lease)
        irr_l = investor_irr(pay_l, c)
        rows["LEASE"] = dict(payment=lease / 1e4, **payer_stats(val, pay_l, c, False),
                             inv_irr_med=float(np.median(irr_l) * 100), inv_irr_p10=float(np.percentile(irr_l, 10) * 100),
                             inv_loss=0.0)
        pays = {}
        for k, base in (("MP", exp_val), ("BA", val[:, :T] * e_ba)):
            phi = solve_phi(lambda f: investor_irr(f * base, c), target) if price == "flat750" else out[f"phi_{k}"]
            out.setdefault(f"phi_{k}", phi)
            pay = phi * base
            pays[k] = pay
            ir = investor_irr(pay, c)
            rows[k] = dict(phi=phi, **payer_stats(val, pay, c, False), inv_irr_med=float(np.median(ir) * 100),
                           inv_irr_p10=float(np.percentile(ir, 10) * 100), inv_loss=float((ir < 0).mean() * 100))
        # own: equity 20% at t0, loan 80% amortized over 7 years, subsidized rate for the first 6
        loan = 0.8 * c["C"]
        bal, sched = loan, []
        for y in range(7):
            r = 0.05 - (0.02 if y < 6 else 0.0)
            pmt = bal * r / (1 - (1 + r) ** -(7 - y))
            sched.append(pmt)
            bal = bal * (1 + r) - pmt
        pay_o = np.zeros((c["n"], T))
        pay_o[:, :7] = sched
        rows["OWN"] = dict(**payer_stats(val, pay_o, c, True, upfront=0.2 * c["C"]))
        out["prices"][price] = rows
        if price in DEFAULT_PRICES:
            out.setdefault("default", {})[price] = dict(
                SS=default_stats(val_ss, pay_ss, c, False), LEASE=default_stats(val, pay_l, c, False),
                MP=default_stats(val, pays["MP"], c, False), BA=default_stats(val, pays["BA"], c, False),
                OWN=default_stats(val, pay_o, c, True, upfront=0.2 * c["C"], principal=0.8 * c["C"]))
    json.dump(out, open(os.path.join(RESULTS, "econ_compare.json"), "w"), indent=1)
    lab = dict(SS="SaveSail", SS_d="SaveSail(설계 OFF 비율, φ 재산정)", LEASE="고정 리스", MP="제조사 예측 정산", BA="전후 비교 정산", OWN="직접 구매(해진공 보증 대출)")
    md = ["# 금융 구조 비교 (econ_compare.py)", "", f"투자자 목표 IRR(중앙값) {out['target_irr'] * 100:.2f}%, 고정 리스료 연 {out['lease'] / 1e4:.1f}만 달러", ""]
    for price, rows in out["prices"].items():
        md += [f"## 연료가 {price}", "", "| 구조 | 초기 부담(만 달러) | 지급자 NPV 평균 | 하위 10% | 하위 1% | 지급자 손실 확률 | 적자 연도 발생 | 투자자 IRR 중앙값 | 하위 10% | 투자자 손실 |",
               "|---|---|---|---|---|---|---|---|---|---|"]
        for k, r in rows.items():
            md.append(f"| {lab[k]} | {r['upfront']:.0f} | {r['npv_mean']:.0f} | {r['npv_p10']:.0f} | {r['npv_p01']:.0f} | {r['loss']:.2f}% | "
                      f"{r['neg_year']:.1f}% | {r.get('inv_irr_med', float('nan')):.1f}% | {r.get('inv_irr_p10', float('nan')):.1f}% | "
                      f"{r.get('inv_loss', float('nan')):.2f}% |")
        md.append("")
    md += ["## 선사 부도(2년 연속 적자면 계약 포기, 회수율 R은 가정)", "",
           "| 연료가 | 구조 | 부도 확률 | 지급자 NPV 평균 | 지급자 손실 | 투자자 손실 R=0 | R=30% | R=60% | 투자자 IRR 하위 10% (R=30%) |",
           "|---|---|---|---|---|---|---|---|---|"]
    for price, rows in out["default"].items():
        for k, r in rows.items():
            md.append(f"| {price} | {lab[k]} | {r['default']:.2f}% | {r['payer_npv_mean']:.0f} | {r['payer_loss']:.2f}% | "
                      f"{r['inv_loss_R0']:.2f}% | {r['inv_loss_R30']:.2f}% | {r['inv_loss_R60']:.2f}% | {r['inv_irr_p10_R30']:.1f}% |")
    open(os.path.join(RESULTS, "econ_compare.md"), "w").write("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    main()
