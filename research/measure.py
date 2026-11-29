"""SaveSail measurement simulator v2 (PRD §1.2-1.3, §7.2, §8 R2-R4, R8, R9).

Synthetic hourly voyage data -> pre-committed randomized ON/OFF blocks -> verifier estimate
(ratio-of-ratios on fuel-weighted sums) with a cross-fitted placebo-calibrated interval, plus the
verifier's manipulation checks (covariate balance C11, fuel/shaft-power balance and bunker mass
balance C13). Ground truth is known exactly per run.

Two stages: `prepare` builds one campaign (data, baseline model, placebo calibration) and
`evaluate` applies one scenario (honest run or a manipulation) to it. Manipulations only touch the
campaign period, so one prepared campaign serves every scenario of an experiment.

Version 1 (6-hour blocks, log-linear model, group bootstrap) is kept in legacy/measure_v1.py to
reproduce E1-E7.
"""
import numpy as np
from scipy.signal import lfilter
from scipy.stats import norm
from scipy.stats import t as student_t

VERSION = 2
# ship: (mean speed kn, laden no-sail fuel at mean speed kg/h, engine load at mean speed)
SHIP = {"bulk": (12.5, 1900.0, 0.70), "tanker": (13.0, 1700.0, 0.72), "gas": (16.5, 2600.0, 0.78),
        "container": (17.5, 3500.0, 0.75)}
# climate: wind mean m/s, wind sd, wind hourly rho, rel. angle mean deg, angle sd, angle rho, seasonal amplitude
CLIM = {
    "trade": (8.0, 2.0, 0.97, 95.0, 25.0, 0.995, 0.0),
    "n_atlantic": (9.0, 4.0, 0.95, 90.0, 60.0, 0.98, 0.25),
    "calm": (4.5, 2.0, 0.95, 90.0, 60.0, 0.98, 0.0),
    "monsoon": (7.0, 3.0, 0.96, 90.0, 45.0, 0.99, 0.5),
}
BASE = dict(
    ship="gas", clim="n_atlantic", s=0.06, hetero=True, rho_e=0.9, sd_e=0.03, sd_m=0.02,
    sd_q=0.005, sd_eta=0.005, sfoc_err=0.05, bdn_sd=0.001,
    foul=0.03, drydock=False, model="spline", camp_h=3600, train_h=3600, L=3, G=5, trans=0.25, miss=0.0,
    ci="pcf", pcf_k=5, B=1000, stud=True, mbb=4, ba=True, speed_src="ind", wx_src="ind", draft_sd=0.005, fuel_src="shaft",
    refusal="neighbor",
    # detection thresholds (R9): floor on |D| and z = |D|/SE per test
    det=True, cov_floor=0.005, cov_z=4.0, speed_floor=0.0, speed_z=4.0, q_floor=0.002, q_z=3.0,
    mass_tol=0.005, mass_z=4.0, storm_ms=17.2, storm_ref_ms=13.9,
    # independent sources (verifier-fetched): AIS speed (current-corrected) and weather/wave reanalysis.
    # errors are autocorrelated (hourly rho) like real reanalysis errors
    ind_v_sd=0.2, ind_v_rho=0.995, ind_u_sd=1.5, ind_u_rho=0.95, ind_th_sd=15.0, ind_th_rho=0.95,
    ind_h_sd=0.3, ind_h_rho=0.98,
    # reanalysis wind underestimating strong winds offshore (Gandoin & Garza 2024): Uref -= k * max(U - 10, 0)
    ind_u_hibias=0.0,
    carry_z=3.0,  # C19 v0.9.6 carryover check: OFF first measured hour vs the rest, alarm at t < -carry_z
    storm_rule="itt",  # C17 v0.9.6: safety folds stay in the estimate (intention to treat); "group" = v0.9.5 rule
    # sail installation (C30 v0.9.7). park_cd: true drag coefficient of the stopped sail (0 = no stopped-sail drag, the
    # model before v0.9.7); sail_kw / standby_kw: true electric power of the sail running / stopped; aux_sfoc: true
    # generator fuel per electric kWh. Area 480 m2 = five 24 m x 4 m rotors (the layout of Pan Ocean's VLOC).
    sail_area=480.0, eta_d=0.70, park_cd=0.0, sail_kw=125.0, standby_kw=2.0, aux_sfoc=0.215,
)
# demo installation and committed bounds for net settlement (C30 v0.9.7): five 24 m x 4 m rotors, 25 kW each when
# running (Interreg North Sea WASP: 15-35 kW average per Norsepower rotor). The true values of each simulated ship are
# drawn inside the committed ranges; the verifier deducts at the payer-favourable end.
NET_DEMO = dict(sail_kw=125.0, standby_kw=2.0, sail_area=480.0)
# the demo's rotors tilt (Sea Zhoushan has tilting foundations) and lie flat in OFF blocks; "upright" is the general case
NET_ENV = dict(cd=(0.40, 0.70), eta=(0.65, 0.75), aux=(0.195, 0.235), meter_sd=0.005, off_state="tilted")
NET_ENV_UPRIGHT = dict(NET_ENV, off_state="upright")
NET_TRUE = dict(park_cd=(0.40, 0.70), eta_d=(0.65, 0.75), aux_sfoc=(0.200, 0.225))


def net_truth(seed, ranges=None):
    """True stopped-sail drag coefficient, propulsive efficiency and generator fuel per kWh of one simulated ship."""
    rng = np.random.default_rng([seed, 99])
    return {k: float(rng.uniform(*v)) for k, v in (ranges or NET_TRUE).items()}


KN = 0.514444  # m/s per knot
RHO_AIR = 1.225  # kg/m3, standard sea-level air
SFOC_REF = 0.170  # kg/kWh at the SFOC minimum (fuel-equivalent units -> kW: divide by this)
# scenario keys (evaluate); defaults = honest campaign
# carry_tau: first-order lag (minutes) of the sail's effect after each switch (Hu & Wager 2022 carryover)
# speed_resp: share of the sail's effect taken as speed instead of lower load (0 = speed held, 1 = constant power)
# att_fold: share of groups where the payer fakes a fold-level wind in ON blocks the reanalysis would confirm (C17)
SCEN = dict(att_offon=0.0, exclude_viol=True, att_withhold=0.0, att_who="payer", fc_noise=0.3,
            att_speed=0.0, att_report=None, att_meter=0.0, att_shift=0.0, storm=False, carry_tau=0.0, speed_resp=0.0,
            att_fold=0.0, fold_oracle=False, carry_diag=False, net=None, off_tilt=False)
# net (C30 v0.9.7): dict of the verifier's committed bounds -> evaluate also returns the net-settlement terms in kg:
#   cd=(lo, hi), eta=(lo, hi) stopped-sail drag coefficient and propulsive efficiency, aux=(lo, hi) generator kg per
#   kWh, meter_sd = sail-feeder meter gain error (per campaign), off_state = "upright" | "tilted" (with off_tilt: the
#   crew lowers the sails flat in OFF blocks; a tilted envelope with off_tilt False is a crew that did not)
HPY = 6000.0  # sailing hours per year
FOLD_PHI = 0.785  # investor share (PRD C4), used by the greedy fold attacker to price its gain


def ar1(rng, n, rho, sd, burn=600):
    x = lfilter([1.0], [1.0, -rho], rng.standard_normal(n + burn))[burn:]
    return x * sd * np.sqrt(1.0 - rho * rho)


def sfoc(load):
    """Relative specific fuel oil consumption vs engine load (shop-test shape, minimum near 75% MCR)."""
    return 1.0 + 0.35 * (load - 0.75) ** 2


ENGINE_LOADS = np.round(np.arange(0.30, 1.0001, 0.05), 2)


def engine_table():
    """Shop-test table as published to the verifier (offchain/synth engine_curve.csv): load, SFOC to 6 decimals."""
    return ENGINE_LOADS, np.array([float(f"{sfoc(x):.6f}") for x in ENGINE_LOADS])


def shop_curve(loads, values):
    """Quadratic through the shop-test table; the verifier uses the same fit, so both sides agree exactly."""
    return np.polyfit(loads, values, 2)


SHOP = shop_curve(*engine_table())


def calibrate_sfoc(fuel, shaft, mcr, idx, shop=SHOP):
    """Fuel/shaft ratio = shop curve(load) x exp(a + b*load), load = shaft power / MCR; (a, b) fitted on
    pre-installation hours (PRD C13). The curve's shape comes from the engine test, so nothing has to be
    extrapolated when the sail or a hull cleaning moves the load below the training range."""
    ld = shaft / mcr
    Z = np.column_stack([np.ones(len(ld)), ld])
    return np.linalg.lstsq(Z[idx], (np.log(fuel / shaft) - np.log(np.polyval(shop, ld)))[idx], rcond=None)[0]


def shaft_fuel(shaft, mcr, ab, shop=SHOP):
    """Shaft power converted to fuel on the meter's scale with the calibrated curve (estimator fuel, C22)."""
    ld = shaft / mcr
    return shaft * np.polyval(shop, ld) * np.exp(ab[0] + ab[1] * ld)


def parked_drag_kw(U, th_deg, V_kn, area, cd, eta_d, rho=RHO_AIR):
    """Shaft-power equivalent (kW, signed) of the air drag of a stopped sail (C30 v0.9.7).

    A stopped rotor is a bluff cylinder: its force lies along the apparent wind, F = 0.5 rho cd A Va^2. The part that
    resists the ship is F cos(beta) = 0.5 rho cd A Va (U cos th + V), negative when the apparent wind comes from abaft
    the beam. The engine delivers F V / eta_d more shaft power (eta_d: propulsive efficiency; Norsepower quotes rotor
    thrust as propulsion power at 0.7). U: true wind m/s, th: true wind angle from the bow (0 = head wind), V: knots.
    `cd` and `eta_d` may be (for-positive, for-negative) pairs: the verifier's conservative bound uses the high drag
    coefficient and low efficiency where the stopped sail costs fuel and the opposite where it helps."""
    v = np.asarray(V_kn, float) * KN
    t = np.radians(th_deg)
    head = np.asarray(U, float) * np.cos(t) + v
    va = np.hypot(head, np.asarray(U, float) * np.sin(t))
    q = 0.5 * rho * area * va * head * v / 1000.0
    if isinstance(cd, tuple):
        return np.where(q > 0, q * cd[0] / eta_d[0], q * cd[1] / eta_d[1])
    return q * cd / eta_d


def net_bound_kw(U, th_deg, V_kn, area, cd, eta, side="lb"):
    """Stopped-sail drag the verifier deducts, from the committed (lo, hi) ranges cd and eta. side "lb" (the bound that
    is paid): largest drag where it costs fuel, smallest help where it helps (payer-favourable); "mid": range centres
    (point estimate); "ub": the opposite ends."""
    if side == "mid":
        return parked_drag_kw(U, th_deg, V_kn, area, (cd[0] + cd[1]) / 2, (eta[0] + eta[1]) / 2)
    if side == "ub":
        return parked_drag_kw(U, th_deg, V_kn, area, (cd[0], cd[1]), (eta[1], eta[0]))
    return parked_drag_kw(U, th_deg, V_kn, area, (cd[1], cd[0]), (eta[0], eta[1]))


def aux_rate(aux, side="lb"):
    """Committed generator fuel per electric kWh (lo, hi): the paid bound deducts the high end, the point estimate the
    centre, the upper bound the low end."""
    return {"lb": aux[1], "mid": (aux[0] + aux[1]) / 2, "ub": aux[0]}[side]


def drag_fuel(shaft, mcr, ab, dP, shop=SHOP):
    """Fuel of dP extra shaft power at the hour's load on the calibrated SFOC curve (same units as shaft)."""
    return shaft_fuel(shaft + dP, mcr, ab, shop) - shaft_fuel(shaft, mcr, ab, shop)


def settle_weight(off, tw, L):
    """Settlement weight of each campaign hour (C31 v0.9.7): full except the transition minutes right after an
    OFF -> ON switch (the block before the campaign counts as OFF). `tw` is the estimator's transition weight."""
    ob = np.asarray(off).reshape(-1, L)[:, 0]
    prev = np.concatenate([[True], ob[:-1]])
    return np.where(np.repeat(prev & ~ob, L), tw, 1.0)


def net_rate(x, delta):
    """Saving rate whose settlement value W x r/(1-r) is the gross value minus delta x W (C30 v0.9.7). The on-chain
    program values a period as ON-fuel x r/(1-r); signing this rate deducts the sail's own fuel without a program change."""
    g = x / (1.0 - x) - delta
    g = max(g, -0.99)
    return g / (1.0 + g)


def fuel_of(c, st, ell, hrs):
    """True fuel at engine load `ell` (shaft power / MCR): power x SFOC(load) with the engine's deviation
    from its shop test (sfoc_err per unit load) and hourly efficiency noise."""
    return ell * st["mcr"] * sfoc(ell) * (1 + c["sfoc_err"] * (ell - 0.75)) * st["eta"][hrs]


# ---------------------------------------------------------------- baseline model (PRD §7.2-1)
def knots(V, Uh, Hs, idx):
    """Knots at the 5/27.5/50/72.5/95% quantiles of the fitting data (no knowledge of the true model)."""
    q = [5, 27.5, 50, 72.5, 95]
    return dict(Uh=np.percentile(Uh[idx], q), Hs=np.percentile(Hs[idx], q), lv=np.percentile(np.log(V[idx]), q))


def ncs(x, k):
    """Natural cubic spline basis (linear term + K-2 truncated-power terms), Hastie et al. ESL eq. 5.4-5.5."""
    d = lambda j: (np.maximum(x - k[j], 0) ** 3 - np.maximum(x - k[-1], 0) ** 3) / (k[-1] - k[j])
    return [x] + [d(j) - d(len(k) - 2) for j in range(len(k) - 2)]


def features(model, V, D, Uh, Hs, kn=None):
    cols = [np.ones_like(V), np.log(V)]
    if model in ("full", "spline", "no_weather"):
        cols.append(np.log(D))
    if model == "full":
        cols += [Uh * np.abs(Uh), Hs ** 2]
    if model == "spline":
        cols += [*ncs(Uh, kn["Uh"]), *ncs(Hs, kn["Hs"]), *ncs(np.log(V), kn["lv"])[1:], np.log(V) * np.log(D)]
    return np.column_stack(cols)


def fit(model, V, D, Uh, Hs, y, idx):
    kn = knots(V, Uh, Hs, idx) if model == "spline" else None
    beta = np.linalg.lstsq(features(model, V[idx], D[idx], Uh[idx], Hs[idx], kn), y[idx], rcond=None)[0]
    return kn, beta


def predict(model, kn, beta, V, D, Uh, Hs):
    return np.exp(features(model, V, D, Uh, Hs, kn) @ beta)


# ---------------------------------------------------------------- estimator and intervals
def ratio(S):
    """S[..., 4] = (A_on, P_on, A_off, P_off) sums -> savings rate."""
    return 1.0 - (S[..., 0] / S[..., 1]) / (S[..., 2] / S[..., 3])


def boot_weights(rng, ng, B, kind, m):
    if kind == "group":
        return rng.multinomial(ng, np.full(ng, 1.0 / ng), size=B).astype(float)
    k = -(-ng // m)  # moving-block bootstrap over consecutive groups
    starts = rng.integers(0, ng - m + 1, size=(B, k))
    idx = (starts[..., None] + np.arange(m)).reshape(B, -1)[:, :ng]
    W = np.zeros((B, ng))
    np.add.at(W, (np.repeat(np.arange(B), ng), idx.ravel()), 1.0)
    return W


def _eps_window(rng, a, p, G, B):
    """Ratio-of-ratios error of B random schedules (one OFF block per group) on a window of groups."""
    off = rng.integers(0, G, (B, len(a)))
    rows = np.arange(len(a))[None, :]
    Ao, Po = a[rows, off].sum(1), p[rows, off].sum(1)
    return (Ao / Po) / ((a.sum() - Ao) / (p.sum() - Po)) - 1


def neighbor_rows(S_all, paired, unpaired, m_side=3):
    """C24: a group without an OFF block (refused within the cap) keeps its ON hours. Its prediction is
    rescaled by the OFF ratio of the nearest `m_side` paired groups on each side relative to the campaign's OFF
    ratio, so the slow residual drift that pairing removes is removed locally too. Meant for isolated groups;
    long runs of refusals are over the cap and settle by adverse imputation instead (run_r4.py).
    Returns rows [ON fuel, ON pred', 0, 0]."""
    idx = np.flatnonzero(paired)
    if not len(idx) or not unpaired.any():
        return np.zeros((0, 4))
    k_all = S_all[idx, 2].sum() / S_all[idx, 3].sum()
    out = []
    for g in np.flatnonzero(unpaired):
        j = np.searchsorted(idx, g)
        nb = list(idx[max(0, j - m_side):j]) + list(idx[j:j + m_side])
        k_loc = S_all[nb, 2].sum() / S_all[nb, 3].sum()
        out.append([S_all[g, 0], S_all[g, 1] * k_loc / k_all, 0.0, 0.0])
    return np.array(out)


MIX_XI = norm.ppf((np.arange(7) + 0.5) / 7)  # standard normal quantiles for the scale-uncertainty mixture (C25)


def off_pair_q(x):
    """Short-lag noise level of a dataset from its OFF blocks (C25): q = mean over consecutive groups of
    (x_g - x_{g+1})^2 / 2, x = log(OFF fuel / OFF prediction) of each group's OFF block, NaN where a group has none.
    OFF blocks carry no sail effect, so the campaign's value is free of effect variation and of anything done in ON
    blocks. Returns (q, cv): cv is q's coefficient of variation (Newey-West over the pair terms), the sampling error
    of the campaign's level that interval_from_eps mixes over. None without two consecutive OFF blocks."""
    d = x[1:] - x[:-1]
    t = d[np.isfinite(d)] ** 2 / 2
    n = t.size
    if n < 3:
        return None
    u = t - t.mean()
    lag = int(np.ceil(n ** (1 / 3)))
    v = (u @ u) / n + 2 * sum((1 - j / (lag + 1)) * (u[j:] @ u[:-j]) / n for j in range(1, lag + 1))
    return float(t.mean()), float(np.sqrt(max(v, 0.0) / n) / t.mean())


def window_q(Ag, Pg):
    """Expected off_pair_q of a training window over uniform OFF positions: for each consecutive pair of groups the
    mean of (x[g, b1] - x[g+1, b2])^2 / 2 over all block pairs, averaged over the pairs (C25)."""
    with np.errstate(divide="ignore", invalid="ignore"):
        x = np.where((Ag > 0) & (Pg > 0), np.log(Ag / Pg), np.nan)
    d = (x[:-1, :, None] - x[1:, None, :]) ** 2 / 2
    v = np.nanmean(d.reshape(len(d), -1), axis=1) if len(d) else np.zeros(0)
    v = v[np.isfinite(v)]
    return float(v.mean()) if v.size else None


def placebo_eps(rng, A, P, wt, L, G, B, n_target, windows=5):
    """Counterfactual calibration error under the same random design on pre-installation data.

    The error distribution is taken directly at the campaign's length: up to `windows` evenly spaced runs of
    `n_target` consecutive training groups (out-of-fold predictions), so the dependence between groups is the
    same as in the campaign and no 1/sqrt(n) extrapolation is needed. A campaign longer than the training
    data uses the whole training span and extrapolates with the variance-time exponent measured on it
    (alpha = log2(var of half span / var of full span), clipped to [0.5, 1]; 1 means independent groups).
    Each window also carries its noise level (window_q, C25), so interval_from_eps can rescale it to the campaign's.
    Returns [(eps, groups, alpha, q)]; interval_from_eps scales each by (groups / campaign groups) ** (alpha / 2)."""
    ngt = (len(A) // L) // G
    n = ngt * G * L
    cell = np.arange(n) // L  # (group, block) cell index
    Ag = np.bincount(cell, A[:n] * wt[:n], ngt * G).reshape(ngt, G)
    Pg = np.bincount(cell, P[:n] * wt[:n], ngt * G).reshape(ngt, G)
    if n_target <= ngt:
        starts = np.unique(np.linspace(0, ngt - n_target, min(windows, ngt - n_target + 1)).round().astype(int))
        return [(_eps_window(rng, Ag[s0:s0 + n_target], Pg[s0:s0 + n_target], G, B), n_target, 1.0,
                 window_q(Ag[s0:s0 + n_target], Pg[s0:s0 + n_target])) for s0 in starts]
    full = _eps_window(rng, Ag, Pg, G, B)
    h = ngt // 2
    half = np.var(np.concatenate([_eps_window(rng, Ag[:h], Pg[:h], G, B), _eps_window(rng, Ag[h:2 * h], Pg[h:2 * h], G, B)]))
    alpha = float(np.clip(np.log2(half / max(np.var(full), 1e-30)), 0.5, 1.0))
    return [(full, ngt, alpha, window_q(Ag, Pg))]


def interval_from_eps(S, eps_windows, n_groups=None, q=None):
    """S: per-group [ON fuel, ON pred, OFF fuel, OFF pred]; n_groups: groups that carry an OFF block (default len(S));
    q: the campaign's (level, cv) from off_pair_q over its groups' OFF blocks (C25). A single training window's
    realised noise level differs from the campaign's by 10-30% from run to run, which made the interval too narrow
    on average: each window is rescaled by sqrt(level / its own level), and the errors are mixed over the level's
    sampling error (log-scale spread cv / 2 at the MIX_XI quantiles)."""
    n = n_groups or len(S)
    eps = np.concatenate([e * (m / n) ** (al / 2) * (np.sqrt(q[0] / qw) if q and qw else 1.0) for e, m, al, qw in eps_windows])
    if q and q[1] > 0:
        eps = (eps[:, None] * np.exp(0.5 * q[1] * MIX_XI)[None, :]).ravel()
    Aon, Pon, Aoff, Poff = S.sum(0)
    k = Aoff / Poff
    lo, hi = np.percentile(eps, [2.5, 97.5])
    # r = 1 - X(1+eps)/k decreases in eps -> lower bound uses the upper eps quantile
    return 1 - (Aon / Pon) * (1 + hi) / k, 1 - (Aon / Pon) * (1 + lo) / k


def balance(xg_on, xg_off, scale, floor, z):
    """C11-style balance test on group means, Newey-West SE over consecutive groups. Returns (D, SE, flagged)."""
    d = (xg_off - xg_on) / scale
    d = d[np.isfinite(d)]
    n = len(d)
    if n < 3:
        return 0.0, np.inf, False
    D = d.mean()
    u = d - D
    lag = max(1, int(round(n ** (1 / 3))))
    v = (u @ u) / n + 2 * sum((1 - j / (lag + 1)) * (u[j:] @ u[:-j]) / n for j in range(1, lag + 1))
    SE = np.sqrt(max(v, 0.0) / n)
    return float(D), float(SE), bool(abs(D) >= max(floor, 1e-4) and abs(D) > z * SE)


def cross_fit_off(F, V, D, Uh, Hs, train, fold_h, model, K):
    """Newbuild mode (no pre-installation data): log-fuel baseline fitted on the campaign's own OFF hours, cross-fitted
    by contiguous folds of groups. A group's prediction uses only OFF blocks of the other folds, so it does not depend
    on that group's own random OFF position. Hours without data (obs) are left out by the caller's `train` mask."""
    # knots from each fit's own training hours, so the natural spline is linear (not cubic) outside the data it was
    # fitted on; a shared knot set let a fit extrapolate cubically where it had no OFF hours (OFF speed attacks)
    y = np.log(np.where(F > 0, F, np.nan))
    P = np.empty(len(F))
    for k in range(K):
        fi = np.flatnonzero(train & (fold_h != k))
        kn, beta = fit(model, V, D, Uh, Hs, y, fi)
        ev = fold_h == k
        P[ev] = predict(model, kn, beta, V[ev], D[ev], Uh[ev], Hs[ev])
    return P


def lag_semivariance(x, off_cell, g_idx, G, w=None):
    """Within-group semivariance of sail-free block values, from the OFF blocks of consecutive groups (C28).

    Consecutive groups' OFF blocks sit l = G - j + j' blocks apart; pairs with l = 1..G-1 estimate the semivariance at
    lag l, and lag weights G - l (as inside a group) give the mean within-group variance. w: optional pair weights
    within a lag. Returns (estimate, chi-square degrees of freedom), (nan, nan) when a lag has fewer than 3 pairs.
    Neighbouring pairs share an OFF block, so the variance of the estimate keeps adjacent-pair covariance (lag-1
    HAC); a sample variance of few squared differences is itself noisy and low exactly when the estimate is low, so
    it is never taken below the Gaussian value 2 gamma^2 / n."""
    nxt = np.flatnonzero(np.diff(g_idx) == 1)
    lag = G - off_cell[nxt] + off_cell[nxt + 1]
    d2 = (x[nxt] - x[nxt + 1]) ** 2 / 2
    wp = np.ones(len(d2)) if w is None else (w[nxt] + w[nxt + 1]) / 2
    c, e = np.zeros(len(d2)), np.zeros(len(d2))
    est, wsum, var_g = 0.0, 0.0, 0.0
    for ell in range(1, G):
        k = (lag == ell) & np.isfinite(d2)
        n = int(k.sum())
        if n < 3:
            return np.nan, np.nan
        ww = wp[k] / wp[k].sum()
        mu = float((ww * d2[k]).sum())
        c[k], e[k] = (G - ell) * ww, (d2[k] - mu) * np.sqrt(n / (n - 1))
        est += (G - ell) * mu
        wsum += G - ell
        var_g += (G - ell) ** 2 * 2 * mu * mu / n
    ce = c * e
    adj = (nxt[1:] == nxt[:-1] + 1) & (c[1:] > 0) & (c[:-1] > 0)
    var = max((ce * ce).sum() + 2 * (ce[1:] * ce[:-1])[adj].sum(), var_g)
    if not (est > 0 and var > 0):
        return np.nan, np.nan
    return est / wsum, 2 * est * est / var


def off_noise_share(A, Pc, off_cell, g_idx, G, adj=0.0):
    """Ratio of the OFF blocks' noise to the ON blocks' within-group spread, on the log scale (fallback of C28).

    Returns (ratio, degrees of freedom); (1, inf) when it cannot be formed."""
    with np.errstate(divide="ignore", invalid="ignore"):
        lx = np.log(A / Pc) - adj
    g = np.arange(len(A))
    on = np.ones_like(A, bool)
    on[g, off_cell] = False
    with np.errstate(invalid="ignore"):
        s_on = np.nanmean(np.nanvar(np.where(on & np.isfinite(lx), lx, np.nan), axis=1, ddof=1))
    est, df = lag_semivariance(lx[g, off_cell], off_cell, g_idx, G)
    if not (np.isfinite(est) and s_on > 0):
        return 1.0, np.inf
    return float(est / s_on), float(df)


def off_design_var(A, Pc, off_cell, g_idx, G):
    """Design variance of log(1 - r_hat) read from the OFF blocks alone (newbuild mode, C28).

    Moving a group's OFF block from position j changes log(1 - r_hat) by h_j = a_j (1/A0_on + 1/A_off) -
    p_j (1/P_on + 1/P_off), a_j the block's sail-free fuel (A0_on = A_on / (1 - r_hat)), so the variance is
    0.8 sum_g S^2_g(h) over the sail-free values. OFF blocks show them directly, one per group. Scaled by the group's
    predicted fuel, u = h / (p_bar_g (1/P_on + 1/P_off)) is close to the log residual and has about the same spread
    in every group; its within-group variance comes from lag_semivariance (pairs weighted by p_bar^2, so groups with
    more fuel count as in the sum) and the variance is 0.8 (1/P_on + 1/P_off)^2 sum_g p_bar_g^2 S^2(u). ON blocks
    are not used: their sail effect varies with the wind and their engine load is lower. Returns (variance, df)."""
    g = np.arange(len(A))
    on = np.ones_like(A, bool)
    on[g, off_cell] = False
    A_on, P_on = (A * on).sum(), (Pc * on).sum()
    A_off, P_off = A[g, off_cell].sum(), Pc[g, off_cell].sum()
    one_r = (A_on / P_on) / (A_off / P_off)
    k2 = 1 / P_on + 1 / P_off
    pbar = Pc.mean(1)
    u = (A[g, off_cell] * (one_r / A_on + 1 / A_off) - Pc[g, off_cell] * k2) / (k2 * pbar)
    est, df = lag_semivariance(u, off_cell, g_idx, G, pbar ** 2)
    return 0.8 * k2 * k2 * float((pbar ** 2).sum()) * est, df


def design_se(A, Pc, off_cell, adj=0.0):
    """Newbuild mode interval, from the randomisation itself (Neyman-style; no pre-installation data).

    A, Pc: block sums [group, block] of fuel and prediction for paired groups; off_cell: each group's OFF block.
    log(1 - r) moves with a group's OFF position j through h_j = a_j (1/A_on + 1/A_off) - p_j (1/P_on + 1/P_off),
    a_j the block's sail-free fuel; over the 5 equally likely positions its variance is (4/5) S^2_h. The four ON
    blocks are a simple random sample of the five, so their sample variance (fuel put back to sail-free by
    1 - r_hat) estimates S^2_h without bias; effect variation inside a group only adds to it (conservative).
    Groups are randomised independently, so the variances add. Returns (se of log(1 - r), degrees of freedom)."""
    g = np.arange(len(A))
    on = np.ones_like(A, bool)
    on[g, off_cell] = False
    A_on, P_on = (A * on).sum(), (Pc * on).sum()
    A_off, P_off = A[g, off_cell].sum(), Pc[g, off_cell].sum()
    one_r = (A_on / P_on) / (A_off / P_off)
    h = np.where(on, A / (one_r * np.exp(adj)) * (1 / A_on + 1 / A_off) - Pc * (1 / P_on + 1 / P_off), np.nan)
    with np.errstate(invalid="ignore"):
        s2 = np.nanvar(h, axis=1, ddof=1)
    k = np.isfinite(s2)
    return float(np.sqrt(0.8 * s2[k].sum())), int(3 * k.sum())


def sail_polar(U, th):
    """Expected sail thrust shape from wind speed and angle off the bow: grows with wind speed squared, saturates
    above about 14 m/s (sails are trimmed back), none with the wind within 20 degrees of the bow, largest across the
    wind. The sail maker's performance curve plays this role on a real ship (C28)."""
    return np.clip((U / 8.0) ** 2, 0, 3) * np.where(th > 20, np.sin(np.radians(th)) ** 2, 0.0)


def block_wind_features(U, th, cell, w, ng, G):
    """Block means [group, block, 2] of the polar thrust shape and of wind speed squared (newbuild variance, C28)."""
    nw = np.bincount(cell, w, ng * G)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.stack([np.bincount(cell, x * w, ng * G) / nw for x in (sail_polar(U, th), (U / 8.0) ** 2)],
                        -1).reshape(ng, G, 2)


def effect_shape(A, Pc, off_cell, Q):
    """How the sail effect moves with the wind, per ON block (newbuild mode, C28).

    Regressing the blocks' log(fuel / prediction) on [1, ON, Q, ON x Q], Q = block means of wind features from the
    independent reanalysis (speed^2 and its beam share; sail thrust grows with wind speed squared and is largest
    across the wind), gives the ON x Q slopes; a baseline misfit appears in both block types and stays in the Q
    terms. Returns the log effect deviation of each ON block from the ON blocks' fuel-weighted mean (0 for OFF
    blocks, and everywhere when it cannot be fitted)."""
    g = np.arange(len(A))
    on = np.ones_like(A, bool)
    on[g, off_cell] = False
    with np.errstate(divide="ignore", invalid="ignore"):
        y = np.log(A / Pc)
    ok = np.isfinite(y) & np.isfinite(Q).all(-1)
    nq = Q.shape[-1]
    if ok.sum() < 10 * (2 * nq + 2):
        return np.zeros_like(A)
    Qs = (Q - Q[ok].mean(0)) / np.maximum(Q[ok].std(0), 1e-12)
    X = np.concatenate([np.ones(A.shape + (1,)), on[..., None], Qs, on[..., None] * Qs], axis=-1)
    gam = np.linalg.lstsq(X[ok], y[ok], rcond=None)[0][2 + nq:]
    dev = np.where(on & ok, Qs @ gam, 0.0)
    w = np.where(on & ok, A, 0.0)
    return np.where(on & ok, dev - (w * dev).sum() / w.sum(), 0.0)


def newbuild_interval(r_hat, A, Pc, off_cell, g_idx, G, rescale=True, Q=None):
    """95% interval of the newbuild mode (C28), t quantile on log(1 - r_hat).

    Variance: the design variance read from the OFF blocks (off_design_var). When a lag has too few OFF pairs (short
    campaigns), the ON blocks' design variance is used instead, with ON blocks put back to sail-free fuel (campaign rate
    x wind-linked shape from Q) and rescaled by the OFF/ON noise ratio; its degrees of freedom combine both parts."""
    v, df = off_design_var(A, Pc, off_cell, g_idx, G) if rescale else (np.nan, np.nan)
    if np.isfinite(v) and v > 0:
        se = np.sqrt(v)
    else:
        adj = effect_shape(A, Pc, off_cell, Q) if Q is not None else 0.0
        se, df = design_se(A, Pc, off_cell, adj)
        if rescale:
            q, dfq = off_noise_share(A, Pc, off_cell, g_idx, G, adj)
            se, df = se * np.sqrt(q), 1 / (1 / df + 1 / dfq)
    z = student_t.ppf(0.975, max(df, 1))
    return 1 - (1 - r_hat) * np.exp(z * se), 1 - (1 - r_hat) * np.exp(-z * se)


# ---------------------------------------------------------------- stage 1: one campaign
def carry_state(sail_on, L, trans, tau):
    """Effective sail state when the effect follows each switch with a first-order lag of `tau` minutes (thrust
    build-up, hull surge, engine governor; Hu & Wager 2022 carryover). Minute-level state, averaged over the minutes
    of each hour that are measured: the first `trans` hours of each block are excluded (C19)."""
    u = np.repeat(np.asarray(sail_on, float), 60)
    a = np.exp(-1.0 / tau)
    x = lfilter([1.0 - a], [1.0, -a], u, zi=[a * u[0]])[0].reshape(-1, 60)
    e = x.mean(1)
    skip = np.clip(int(round(60 * trans)) - 60 * np.tile(np.arange(L), len(e) // L), 0, 60)
    for k in np.unique(skip[(skip > 0) & (skip < 60)]):
        e[skip == k] = x[skip == k, k:].mean(1)
    return e


def trans_weight(pos, trans):
    """Measured share of each hour (C19): the first `trans` hours of every block are excluded; `pos` is the hour's
    position in its block. trans <= 1 leaves (1 - trans) of the first hour, longer exclusions reach later hours."""
    return np.clip(pos + 1.0 - trans, 0.0, 1.0)


def storm_masks(c, st, sc, rng, off_eff, raw, s_h):
    """C17 masks over campaign hours: (excluded from the estimate, sail folded, settled at the upper bound, attacker's
    folded blocks).

    The captain folds an ON block when the ship anemometer reads >= storm_ms (SOLAS V/34-1: any time, any reason).
    storm_rule "itt" (v0.9.6, intention to treat): the folded hours stay in the estimate as commanded-ON hours, so the
    estimate is the saving the sail actually delivered under the operating policy. Nothing is left out by a choice of
    the crew, so no selection is possible (Montgomery et al. 2018), and folding only removes real savings: the payer
    saves phi < 1 of what it loses. att_fold folds the ON blocks with the highest forecast effect.
    storm_rule "group" (v0.9.5, kept for comparison): a confirmed fold (ship >= storm_ms and reanalysis >= storm_ref_ms)
    drops its whole group from the estimate and settles normally; att_fold fakes the ship reading where the reanalysis
    would confirm (forecast, OFF-residual or greedy selection).
    storm_rule "block" (tried and rejected): blocks with reanalysis >= storm_ref_ms left out whatever the crew does;
    a fold outside them is a refusal (third mask)."""
    ng, n, camp, grp, blk, G = st["ng"], st["n"], st["camp"], st["grp"], st["blk"], c["G"]
    tw, obs = st["tw"], st["obs"][camp]
    none = np.zeros(n, bool)
    if not (sc["storm"] or sc["att_fold"]):
        return none, none, none, none
    cell = grp * G + blk
    on = ~off_eff
    cells = lambda x: (np.bincount(cell, x, ng * G) > 0)[cell]  # noqa: E731  hour mask -> its whole block
    Uo, Uref = st["Uo"][camp], st["Uref"][camp]
    pick_cell, fake = None, none
    if sc["att_fold"] and sc["fold_oracle"]:  # the payer reproduces the verifier's estimate (public model and inputs)
        Vq = st["Vind"][camp] if c["speed_src"] == "ind" else st["Vo"][camp]
        Uq = (Uref * np.cos(np.radians(st["thref"][camp])), st["Href"][camp]) if c["wx_src"] == "ind" \
            else (Uo * np.cos(np.radians(st["tho"][camp])), st["Hso"][camp])
        Pq = predict(c["model"], st["kn"], st["beta"], Vq, st["Dobs"][camp], *Uq)
        sq = st["mcr"] * st["m_q"][camp]
        Fn = shaft_fuel(st["ell"][camp] * sq, st["mcr"], st["bq"])  # without sail
        Fq = shaft_fuel(st["ell"][camp] * (1 - s_h * on) * sq, st["mcr"], st["bq"])  # honest campaign
        w_on, w_off = on * tw * obs, off_eff * tw * obs
        lost = np.bincount(cell, (Fn - Fq) * w_on, ng * G)  # savings a fold gives up
    if c.get("storm_rule", "block") == "group":
        strong = (Uo >= c["storm_ms"]) & (Uref >= c["storm_ref_ms"]) & on
        if sc["att_fold"]:
            honest = cells(strong) & on
            elig = (Uref >= c["storm_ref_ms"]) & on & ~honest
            eg = np.bincount(grp, elig, ng) > 0
            if sc["fold_oracle"]:
                Sq = np.column_stack([np.bincount(grp, Fq * w_on, ng), np.bincount(grp, Pq * w_on, ng),
                                      np.bincount(grp, Fq * w_off, ng), np.bincount(grp, Pq * w_off, ng)])
                with np.errstate(divide="ignore", invalid="ignore"):
                    if sc["fold_oracle"] == "greedy":  # fold the cheapest eligible ON block where dropping its group pays
                        tot = Sq.sum(0)
                        gain = -FOLD_PHI * (ratio(tot[None, :] - Sq) - ratio(tot)) * tot[0]
                        cost = np.where(np.bincount(cell, elig, ng * G) > 0, lost, np.inf).reshape(ng, G)
                        pick_cell = np.argmin(cost, axis=1)
                        score = gain - cost.min(1)
                        eg &= score > 0
                    else:  # drop the groups whose OFF block ran furthest above the model
                        score = np.log(Sq[:, 2] / Sq[:, 3])
            else:  # same forecast threat model as withholding (M6)
                fc = raw * np.exp(rng.normal(0, sc["fc_noise"], n))
                on_m = np.bincount(grp, fc * on, ng) / np.maximum(np.bincount(grp, on.astype(float), ng), 1)
                off_m = np.bincount(grp, fc * off_eff, ng) / np.maximum(np.bincount(grp, off_eff.astype(float), ng), 1)
                score = on_m - off_m
            k = min(int(np.floor(sc["att_fold"] * ng + 1e-9)), int(eg.sum()))
            pick = np.zeros(ng, bool)
            pick[np.argsort(-np.where(eg & np.isfinite(score), score, -np.inf))[:k]] = True
            fake = elig & pick[grp] & ((blk == pick_cell[grp]) if pick_cell is not None else True)
            strong = strong | fake
            fake = cells(fake) & on & ~honest
        folded = cells(strong) & on
        return (np.bincount(grp, folded, ng) > 0)[grp], folded, none, fake
    capt = cells((Uo >= c["storm_ms"]) & on) & on  # the captain folds on the ship anemometer
    if c.get("storm_rule", "itt") == "block":  # tried and rejected (lit_check): weather exclusion by block
        storm = cells(Uref >= c["storm_ref_ms"])
        return storm | capt, capt, capt & ~storm, none
    # intention to treat: folds stay in the estimate as commanded-ON hours; nothing is left out
    if sc["att_fold"]:  # the payer folds the ON blocks with the highest expected effect, to lower the estimate
        cand = on & ~capt
        fc = raw * np.exp(rng.normal(0, sc["fc_noise"], n))
        sc_c = np.bincount(cell, fc * cand, ng * G) / np.maximum(np.bincount(cell, cand, ng * G), 1)
        k = int(np.floor(sc["att_fold"] * ng * (G - 1) + 1e-9))
        ok = np.zeros(ng * G, bool)
        ok[np.argsort(-np.where(np.bincount(cell, cand, ng * G) > 0, sc_c, -np.inf))[:k]] = True
        fake = ok[cell] & cand
    return none, capt | fake, none, fake


def prepare(c, seed):
    rng = np.random.default_rng(seed)
    vm, fref, load0 = SHIP[c["ship"]]
    um, usd, urho, am, asd, arho, amp = CLIM[c["clim"]]
    T, t0, L, G = c["train_h"] + c["camp_h"], c["train_h"], c["L"], c["G"]
    # voyages: alternating laden / ballast, 300-700 sailing hours
    lens = rng.integers(300, 701, size=T // 300 + 2)
    vid = np.repeat(np.arange(lens.size), lens)[:T]
    laden = ((vid + rng.integers(2)) % 2 == 0)
    D = np.where(laden, 1.0, 0.62)
    V = np.clip(vm + rng.normal(0, 0.5, lens.size)[vid] + ar1(rng, T, 0.99, 0.4), 10.0, vm + 3.0)
    ty = np.arange(T) / HPY
    U = np.clip(um * (1 + amp * np.sin(2 * np.pi * ty + rng.uniform(0, 6.3))) + ar1(rng, T, urho, usd), 0.3, 30.0)
    th = am + ar1(rng, T, arho, asd)
    th = np.abs(((th + 180.0) % 360.0) - 180.0)
    Hs = np.clip(0.3 + 0.025 * U ** 1.5 + ar1(rng, T, 0.98, 0.15), 0.1, None)
    Uh = U * np.cos(np.radians(th))
    if c["drydock"]:  # hull cleaned at installation; 2 years of fouling before
        foul = np.where(np.arange(T) < t0, 1 + c["foul"] * (2.0 + ty), 1 + c["foul"] * (ty - ty[t0]))
    else:
        foul = 1 + c["foul"] * ty
    w = 1 + np.maximum(0.0012 * Uh * np.abs(Uh), -0.04) + 0.02 * Hs ** 2
    # required propulsion power without sail, as engine load (shaft power / MCR); fuel follows from SFOC(load)
    ell = load0 * (V / vm) ** 3 * D ** (2 / 3) * w * foul * np.exp(ar1(rng, T, c["rho_e"], c["sd_e"]))
    mcr = fref / (load0 * sfoc(load0))  # MCR in fuel-equivalent units: fuel = fref at the mean load

    ng = (c["camp_h"] // L) // G
    n = ng * G * L
    camp = np.arange(t0, t0 + n)
    grp = np.repeat(np.arange(ng), G * L)
    blk = np.tile(np.repeat(np.arange(G), L), ng)
    is_off = blk == rng.integers(0, G, size=ng)[grp]
    tw = trans_weight(np.tile(np.arange(L), ng * G), c["trans"])  # transient exclusion (C19)
    th_c = th[camp]
    raw = sail_polar(U[camp], th_c)
    s_h = np.minimum(c["s"] * raw / max(raw.mean(), 1e-9), 0.45) if c["hetero"] else np.full(n, c["s"])

    # noise draws shared by every scenario
    m_fuel = np.exp(rng.normal(0, c["sd_m"], T))
    eta = np.exp(rng.normal(0, c["sd_eta"], T))
    nos = fuel_of(c, dict(mcr=mcr, eta=eta), ell, slice(None))  # no-sail fuel
    m_q = np.exp(rng.normal(0, c["sd_q"], T))
    Vo, Uo = V + rng.normal(0, 0.1, T), np.clip(U + rng.normal(0, 0.5, T), 0, None)
    tho = th + rng.normal(0, 5, T)
    Hso = np.clip(Hs + rng.normal(0, 0.2, T), 0.05, None)
    Dobs = D * np.exp(rng.normal(0, c["draft_sd"], T))  # reported draft (sensor noise)
    obs = rng.random(T) >= c["miss"]
    m_ba = np.exp(rng.normal(0, c["sd_m"], n))
    bdn = 1 + rng.normal(0, c["bdn_sd"], lens.size)
    # independent sources (C11 cross-checks, C17 storm check)
    Vind = V + ar1(rng, T, c["ind_v_rho"], c["ind_v_sd"]) + rng.normal(0, 0.05, T)
    Uref = np.clip(U + ar1(rng, T, c["ind_u_rho"], c["ind_u_sd"]), 0, None)
    if c["ind_u_hibias"]:
        Uref = np.clip(Uref - c["ind_u_hibias"] * np.maximum(U - 10.0, 0.0), 0, None)
    thref = th + ar1(rng, T, c["ind_th_rho"], c["ind_th_sd"])
    Href = np.clip(Hs + ar1(rng, T, c["ind_h_rho"], c["ind_h_sd"]), 0.05, None)

    # training period (no sail): SFOC calibration, baseline model, cross-fitted placebo
    tr = np.arange(t0)[obs[:t0]]
    meas_tr = nos[:t0] * m_fuel[:t0]
    # SFOC curve shape calibrated on training data (metered fuel / torque-meter shaft power vs load)
    shaft_tr = ell[:t0] * mcr * m_q[:t0]  # torque-meter reading
    bq = calibrate_sfoc(meas_tr, shaft_tr, mcr, tr)
    # fuel used by the estimator (C22): shaft power x calibrated SFOC on the meter's scale, or the meter itself
    fuel_tr = shaft_fuel(shaft_tr, mcr, bq) if c["fuel_src"] == "shaft" else meas_tr
    Uho = Uo * np.cos(np.radians(tho))
    y = np.full(T, np.nan)
    y[:t0] = np.log(fuel_tr)  # only the training part is used
    Vm = Vind if c["speed_src"] == "ind" else Vo  # speed fed to the baseline model
    if c["wx_src"] == "ind":  # weather inputs from the independent reanalysis instead of ship sensors
        Uho, Hso_m = Uref * np.cos(np.radians(thref)), Href
    else:
        Hso_m = Hso
    kn, beta = fit(c["model"], Vm, Dobs, Uho, Hso_m, y, tr)
    pred_tr = predict(c["model"], kn, beta, Vm[:t0], Dobs[:t0], Uho[:t0], Hso_m[:t0])
    eps = None
    if c["ci"] == "pcf":
        K = c["pcf_k"]
        gl = L * G
        fold = np.minimum((np.arange(t0) // gl) * K // max(t0 // gl, 1), K - 1)
        pcf = np.empty(t0)
        for k in range(K):
            ev, fi = np.flatnonzero(fold == k), np.flatnonzero(fold != k)
            fi = fi[obs[fi]]
            knk, bk = fit(c["model"], Vm, Dobs, Uho, Hso_m, y, fi)
            pcf[ev] = predict(c["model"], knk, bk, Vm[ev], Dobs[ev], Uho[ev], Hso_m[ev])
        twt = trans_weight(np.arange(t0) % L, c["trans"]) * obs[:t0]
        eps = placebo_eps(rng, fuel_tr, pcf, twt, L, G, c["B"], ng)
    return dict(c=c, seed=seed, rng_seed=seed + 7_777_777, T=T, t0=t0, ng=ng, n=n, camp=camp, grp=grp, blk=blk,
                is_off=is_off, tw=tw, raw=raw, s_h=s_h, V=V, D=D, U=U, th=th, nos=nos, ell=ell, mcr=mcr, vid=vid, fref=fref, load0=load0,
                m_fuel=m_fuel, eta=eta, m_q=m_q, Vo=Vo, Uo=Uo, tho=tho, Hso=Hso, Dobs=Dobs, obs=obs, m_ba=m_ba, bdn=bdn,
                Vind=Vind, Uref=Uref, thref=thref, Href=Href, kn=kn, beta=beta, pred_tr=pred_tr, meas_tr=meas_tr, fuel_tr=fuel_tr, shaft_tr=shaft_tr, eps=eps, bq=bq)


# ---------------------------------------------------------------- stage 2: one scenario
def evaluate(st, sc=None):
    c = st["c"]
    sc = dict(SCEN, **(sc or {}))
    rng = np.random.default_rng(st["rng_seed"])
    ng, n, camp, grp, blk, G, t0 = st["ng"], st["n"], st["camp"], st["grp"], st["blk"], c["G"], st["t0"]
    is_off, tw, raw, s_h = st["is_off"], st["tw"], st["raw"], st["s_h"]

    # selective withholding (M6). payer / investor rep reveal last and know the OFF position;
    # the verifier reveals first (C18) and can only use a group-level forecast.
    withheld = np.zeros(ng, bool)
    if sc["att_withhold"] > 0:
        fc = raw * np.exp(rng.normal(0, sc["fc_noise"], n))
        on_mean = np.bincount(grp, fc * ~is_off, ng) / np.bincount(grp, (~is_off).astype(float), ng)
        off_mean = np.bincount(grp, fc * is_off, ng) / np.bincount(grp, is_off.astype(float), ng)
        score = {"payer": on_mean - off_mean, "investor": off_mean - on_mean}.get(sc["att_who"], np.bincount(grp, fc, ng))
        k = int(np.floor(sc["att_withhold"] * ng + 1e-9))
        if k:
            withheld[np.argsort(-score)[:k]] = True
    off_eff = is_off & ~withheld[grp]

    # safety overrides (C17): weather exclusion, the captain's folds and the selective-fold attack
    excl, folded, unconf, fake_blk = storm_masks(c, st, sc, rng, off_eff, raw, s_h)

    viol_grp = rng.random(ng) < sc["att_offon"]  # sail kept ON during commanded OFF
    sail_on = (~off_eff & ~folded) | (off_eff & viol_grp[grp])

    V = st["V"][camp].copy()
    ell_n = st["ell"][camp].copy()
    if sc["att_speed"]:  # real speed change in OFF blocks (power ~ V^3)
        ell_n[off_eff] *= (1 + sc["att_speed"]) ** 3
        V[off_eff] *= 1 + sc["att_speed"]
    e = carry_state(sail_on, c["L"], c["trans"], sc["carry_tau"]) if sc["carry_tau"] else sail_on.astype(float)
    f = 1 - s_h * e  # required propulsion power with the sail / without it, at the same speed
    idle = raw <= 0  # wind within 20 degrees of the bow: the sail has no thrust and its controller stops it
    run_ = e * ~idle  # share of each hour the sail is spinning
    if c["park_cd"]:  # C30 v0.9.7: a stopped sail adds air drag (OFF blocks, folds, idle) as a share of the required power
        d_h = parked_drag_kw(st["U"][camp], st["th"][camp], V, c["sail_area"], c["park_cd"], c["eta_d"]) \
            / (ell_n * st["mcr"] / SFOC_REF)
        stopped = 1 - run_
        if sc["off_tilt"]:  # tilting sails lowered flat in commanded OFF blocks: no upright stopped-sail drag there
            stopped = stopped * ~off_eff
        f = f + d_h * stopped
    if sc["speed_resp"]:  # part of the sail's thrust shows as speed (power ~ V^3); nos is the no-sail fuel at that speed
        V = V * f ** (-sc["speed_resp"] / 3)
        ell_n = ell_n * f ** (-sc["speed_resp"])
    nos = fuel_of(c, st, ell_n, camp)
    ell_a = ell_n * f  # the sail lowers the propulsion power the engine has to deliver
    act = fuel_of(c, st, ell_a, camp)
    meas = act * st["m_fuel"][camp]
    shaft_m = ell_a * st["mcr"] * st["m_q"][camp]
    vid = st["vid"][camp]
    nv = vid.max() + 1
    if sc["att_meter"]:
        meas[off_eff] *= 1 - sc["att_meter"]
    if sc["att_shift"]:  # move readings from OFF to ON hours, keeping each voyage total
        x = sc["att_shift"]
        moved = np.bincount(vid, meas * off_eff * x, nv)
        on_tot = np.bincount(vid, meas * ~off_eff, nv)
        gain = np.divide(moved, on_tot, out=np.zeros_like(moved), where=on_tot > 0)
        meas = np.where(off_eff, meas * (1 - x), meas * (1 + gain[vid]))

    Vo = V + (st["Vo"][camp] - st["V"][camp])
    Uo, tho, Hso, Do = st["Uo"][camp].copy(), st["tho"][camp].copy(), st["Hso"][camp].copy(), st["Dobs"][camp].copy()
    if sc["att_report"]:  # reported-value manipulation in one block type
        what, size, where = sc["att_report"]
        h = off_eff if where == "off" else ~off_eff
        if what == "speed":
            Vo[h] *= 1 + size
        elif what == "wind":
            Uo[h] *= 1 + size
        elif what == "angle":
            tho[h] += size
        elif what == "wave":
            Hso[h] *= 1 + size
        elif what == "draft":
            Do[h] *= 1 + size
    Uho = Uo * np.cos(np.radians(tho))
    Vind = V + (st["Vind"][camp] - st["V"][camp])  # independent speed follows the real speed
    nb = c.get("newbuild", False)  # no pre-installation data: baseline from the campaign's OFF hours (C28)
    cacheable = not sc["att_report"] and not sc["att_speed"] and not sc["speed_resp"] and not nb
    if c["wx_src"] == "ind":
        Uh_m, Hs_m = st["Uref"][camp] * np.cos(np.radians(st["thref"][camp])), st["Href"][camp]
    else:
        Uh_m, Hs_m = Uho, Hso
    V_m = Vind if c["speed_src"] == "ind" else Vo
    if nb:
        P = None
    elif cacheable and "P0" in st:
        P = st["P0"]
    else:
        P = predict(c["model"], st["kn"], st["beta"], V_m, Do, Uh_m, Hs_m)
        if cacheable:
            st["P0"] = P

    obs = st["obs"][camp]
    # paired groups; refused groups re-enter below through their neighbours' OFF ratio (C24). Unpaired ON hours
    # with the campaign-wide OFF ratio would bring back slow residual drift (run_r4.py, rule include_on).
    inc = ~withheld[grp] & ~excl & obs
    if sc["exclude_viol"]:
        inc &= ~viol_grp[grp]
    w_on, w_off = (inc & ~off_eff) * tw, (inc & off_eff) * tw
    # shaft-implied fuel on the meter's scale; newbuild mode calibrates the shop curve on campaign hours (common to ON
    # and OFF, so it cancels in the ratio)
    bq = calibrate_sfoc(meas, shaft_m, st["mcr"], np.flatnonzero(obs)) if nb else st["bq"]
    fs = shaft_fuel(shaft_m, st["mcr"], bq)
    F = fs if c["fuel_src"] == "shaft" else meas
    if nb:
        first = (np.tile(np.arange(c["L"]), ng * G) == 0) | (tw < 1)  # hours with transition minutes (C19)
        P = cross_fit_off(F, V_m, Do, Uh_m, Hs_m, inc & off_eff & ~first, ((np.arange(ng) * c["pcf_k"]) // ng)[grp],
                          c["model"], c["pcf_k"])
    S_all = np.column_stack([np.bincount(grp, F * w_on, ng), np.bincount(grp, P * w_on, ng),
                             np.bincount(grp, F * w_off, ng), np.bincount(grp, P * w_off, ng)])
    ok_g = (S_all[:, 1] > 0) & (S_all[:, 3] > 0)
    S = S_all[ok_g]
    if c["refusal"] == "neighbor" and withheld.any():  # refused groups keep their ON hours (C24)
        w_ref = (withheld[grp] & ~excl & obs) * tw  # all five blocks were ON
        R = np.column_stack([np.bincount(grp, F * w_ref, ng), np.bincount(grp, P * w_ref, ng), S_all[:, 2], S_all[:, 3]])
        S = np.vstack([S, neighbor_rows(R, ok_g, withheld & (R[:, 1] > 0))])
    r_hat = float(ratio(S.sum(0)))
    if nb:
        cell = grp * G + blk
        Ab = np.bincount(cell, F * (w_on + w_off), ng * G).reshape(ng, G)[ok_g]
        Pb = np.bincount(cell, P * (w_on + w_off), ng * G).reshape(ng, G)[ok_g]
        off_cell = np.argmax(off_eff.reshape(ng, G * c["L"]), axis=1)[ok_g] // c["L"]
        Q = None
        if c.get("nb_shape", True):  # wind features of each block from the independent reanalysis
            Q = block_wind_features(st["Uref"][camp], st["thref"][camp], cell, w_on + w_off, ng, G)[ok_g]
        lb, ub = newbuild_interval(r_hat, Ab, Pb, off_cell, np.flatnonzero(ok_g), G, c.get("nb_shrink", True), Q)
    elif st["eps"] is not None:
        q_c = None
        if c["stud"]:  # campaign noise level from its paired groups' OFF blocks (C25)
            with np.errstate(divide="ignore", invalid="ignore"):
                q_c = off_pair_q(np.where(ok_g, np.log(S_all[:, 2] / S_all[:, 3]), np.nan))
        lb, ub = interval_from_eps(S, st["eps"], int(ok_g.sum()), q_c)
    else:
        lb, ub = np.percentile(ratio(boot_weights(rng, len(S), c["B"], c["ci"], c["mbb"]) @ S), [2.5, 97.5])

    # truth: fuel-weighted saving over commanded-ON hours the settlement multiplies (transient-weighted; folded hours
    # count with their real, zero saving; v0.9.5 rule: safety-override groups excluded, their fuel settles normally)
    on_all = (~off_eff & ~excl) * tw * st["obs"][camp]  # hours with data: kg_on only counts these
    truth = float(((nos - act) * on_all).sum() / (nos * on_all).sum())
    out = dict(r=r_hat, lb=float(lb), ub=float(ub), truth=truth, ng=int(ok_g.sum()))
    if sc["net"]:  # C30 v0.9.7 net settlement terms (kg): what the verifier deducts and what the payer really gains
        nb_ = sc["net"]
        rn = np.random.default_rng(st["rng_seed"] + 4_040)
        kw_true = c["sail_kw"] * run_ + c["standby_kw"] * (1 - run_)
        kw_meter = kw_true * (1 + rn.normal(0, nb_["meter_sd"])) * np.exp(rn.normal(0, 0.003, n))
        seen = obs.astype(float)  # the verifier deducts on hours with data
        # OFF blocks of tilting sails lowered flat ~ the ship without the sail: no drag to deduct (C30)
        # the verifier reads the controller's LOW state; "log_forged" is a log that says LOW while the sails stand
        tilted = nb_.get("off_state", "upright") == "tilted" and (sc["off_tilt"] or nb_.get("log_forged", False))
        drag, aux_ = {}, {}
        for side in ("lb", "mid"):
            if tilted:
                drag[side] = 0.0
            else:
                dP = net_bound_kw(st["Uref"][camp], st["thref"][camp], Vind, c["sail_area"], nb_["cd"], nb_["eta"], side)
                drag[side] = float((drag_fuel(shaft_m, st["mcr"], bq, dP * SFOC_REF) * seen).sum())
            aux_[side] = float((kw_meter * aux_rate(nb_["aux"], side) * seen).sum())
        drag_kg, aux_kg = drag["lb"], aux_["lb"]
        W = float((meas * ~off_eff * settle_weight(off_eff, tw, c["L"]) * obs).sum())  # kg_on the program multiplies
        out["net"] = dict(
            W=W, aux_kg=aux_kg, drag_kg=drag_kg, aux_mid_kg=aux_["mid"], drag_mid_kg=drag["mid"],
            # the payer's real gain over the campaign against the same ship without the sail: every hour's no-sail fuel
            # minus actual fuel (negative in stopped hours with drag), minus the generator fuel the sail used
            truth_kg=float((nos - act).sum() - (kw_true * c["aux_sfoc"]).sum()),
            truth_gross_kg=float(((nos - act) * ~off_eff).sum()), aux_true_kg=float((kw_true * c["aux_sfoc"]).sum()),
            drag_true_kg=float(((act - nos) * (1 - run_)).sum()),  # stopped hours' extra fuel (signed)
            nos_kg=float(nos.sum()))
    if sc["carry_diag"]:  # C19 carryover check (Bojinov et al. 2023): first measured hour vs the rest, inside OFF blocks
        pos = np.tile(np.arange(c["L"]), ng * G)
        first = pos == int(np.argmax(trans_weight(np.arange(c["L"]), c["trans"]) > 0))  # first hour with measured minutes
        with np.errstate(divide="ignore", invalid="ignore"):
            d = np.log(np.bincount(grp, F * w_off * first, ng) / np.bincount(grp, P * w_off * first, ng)) \
                - np.log(np.bincount(grp, F * w_off * ~first, ng) / np.bincount(grp, P * w_off * ~first, ng))
        d = d[np.isfinite(d)]
        out["carry_t"] = float(d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))) if len(d) > 2 else 0.0
    if sc["storm"] or sc["att_fold"]:  # settlement shares of commanded-ON fuel with data (C17)
        on_w = ~off_eff * tw * st["obs"][camp]
        tot = (nos * on_w).sum()
        out["unconf_groups"] = np.flatnonzero(np.bincount(grp, unconf, ng)).tolist()
        out["unconf_share"] = float((act * unconf * on_w).sum() / tot)  # folds outside excluded blocks (refusals)
        out["fold_fuel"] = float(((nos - fuel_of(c, st, ell_n * (1 - s_h), camp)) * fake_blk * on_w).sum() / tot)
        out["fold_groups"] = int(np.bincount(grp, fake_blk, ng).astype(bool).sum())

    if c["ba"]:  # before-after comparator: same ship with sail always ON after installation
        pre = np.arange(int(t0 * 0.75), t0)
        full_ba = fuel_of(c, st, ell_n * (1 - s_h), camp)
        act_ba = full_ba * st["m_ba"]
        # newbuild mode compares with the before/after method the same ship would get with pre-installation data
        P_ba = predict(c["model"], st["kn"], st["beta"], V_m, Do, Uh_m, Hs_m) if nb else P
        out["r_ba"] = float(1 - (act_ba.sum() / P_ba.sum()) / (st["meas_tr"][pre].sum() / st["pred_tr"][pre].sum()))
        out["truth_ba"] = float((nos - full_ba).sum() / nos.sum())

    if c["det"]:  # verifier manipulation checks on included groups (C11, C13)
        # groups that contain a voyage change (port call) are left out of the balance tests
        vg = vid.reshape(ng, -1)
        same_voy = (vg == vg[:, :1]).all(1)
        keep = np.flatnonzero(ok_g & same_voy)
        c_on, c_off = np.bincount(grp, w_on, ng)[keep], np.bincount(grp, w_off, ng)[keep]

        def test(x, scale, floor, z):
            return balance(np.bincount(grp, x * w_on, ng)[keep] / c_on, np.bincount(grp, x * w_off, ng)[keep] / c_off,
                           scale, floor, z)[2]

        z, fl = c["cov_z"], c["cov_floor"]
        flags = dict(
            # balance of the reported inputs (catches real behaviour such as slowing down in OFF blocks)
            speed=test(Vo, Vo.mean(), c["speed_floor"], c["speed_z"]),
            draft=test(Do, Do.mean(), 0.0, z),
            headwind=test(Uho, Uo.mean(), fl, z),
            wave=test(Hso, Hso.mean(), fl, z),
            # balance of reported minus independent values (catches falsified reports)
            speed_x=test(Vo - Vind, Vo.mean(), 0.0, z),
            wind_x=test(Uo - st["Uref"][camp], Uo.mean(), 0.0, z),
            angle_x=test(tho - st["thref"][camp], 90.0, 0.0, z),
            wave_x=test(Hso - st["Href"][camp], Hso.mean(), 0.0, z),
        )
        q = meas / fs
        flags["fuel_shaft"] = test(q, 1.0, c["q_floor"], c["q_z"])
        # voyage bunker mass balance: tolerance max(0.5%, z x statistical sd)
        hours = np.bincount(vid, minlength=nv)
        tot_m = np.bincount(vid, meas, nv)
        tot_t = np.bincount(vid, act, nv) * st["bdn"][:nv]
        sq = np.std(np.log(q))
        with np.errstate(invalid="ignore", divide="ignore"):
            sd_v = np.sqrt(sq ** 2 * np.bincount(vid, meas ** 2, nv) / tot_m ** 2 + c["bdn_sd"] ** 2)
            dev = np.abs(tot_m - tot_t) / tot_m
        used = hours >= 200  # voyages with at least 200 campaign hours (partial ends carry over)
        flags["mass"] = bool((dev > np.maximum(c["mass_tol"], c["mass_z"] * sd_v))[used].any())
        out["flags"] = flags
        out["detected"] = bool(any(flags.values()))
    return out


def run_one(c, seed, sc=None):
    return evaluate(prepare(c, seed), sc)


# ---------------------------------------------------------------- summaries
def summarize(rows):
    r = np.array([x["r"] for x in rows])
    lb = np.array([x["lb"] for x in rows])
    ub = np.array([x["ub"] for x in rows])
    tr = np.array([x["truth"] for x in rows])
    err = (r - tr) * 100
    pos = tr > 0
    n = len(rows)
    out = dict(n=n, bias=float(err.mean()), bias_se=float(err.std(ddof=1) / np.sqrt(n)),
               err_p95=float(np.percentile(np.abs(err), 95)),
               lb_pos=int((lb > 0).sum()), lb_le_truth=int((lb <= tr).sum()), ub_ge_truth=int((ub >= tr).sum()),
               payout=float((np.clip(lb, 0, None)[pos] / tr[pos]).mean() * 100) if pos.any() else None)
    if "r_ba" in rows[0]:
        out["ba_bias"] = float(np.mean([(x["r_ba"] - x["truth_ba"]) * 100 for x in rows]))
    if "detected" in rows[0]:
        det = np.array([x["detected"] for x in rows])
        out["detected"] = int(det.sum())
        out["bias_undetected"] = float((err * ~det).sum() / n)  # detected runs settle as violations (PRD 1.3)
        for k in rows[0]["flags"]:
            out[f"flag_{k}"] = int(sum(x["flags"][k] for x in rows))
    return out
