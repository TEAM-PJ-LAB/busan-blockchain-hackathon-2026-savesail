// Loads the executor's run record at build time (PRD 7.4/7.5). Every number on the site comes from here or the chain.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

export type Tx = { step: string; sig: string; slot: number; cu?: number };
export type Period = {
  period: number; outcome: number; due: string; entitlement: string; dist: string[]; lb: number; est: number; ub: number;
  flags: number; excluded: number;
  /** v0.9.7 net settlement (absent in older records): rates the payload carries and the deducted sail fuel, kg */
  net?: { lb: number; est: number; ub: number; on_fuel_kg: number; sail_kwh: number; aux_kg: number; drag_kg: number;
    deemed_kg: number; delta: number } | null;
  payload: { kg_on: number; kg_miss_payer: number; kg_miss_inv: number; lb_bps: number; est_bps: number; ub_bps: number;
    compliance_bps: number; flags: number; report_hash: string; override_groups: number };
};
export type Run = {
  cluster: string; program: string; started: string; finished: string; seconds: number; tx_count: number; txs: Tx[];
  steps: { step: string; rejected: string }[]; periods: Period[]; schedule: { off: number; missing: number }[];
  accounts: { deal: string; campaign: string; mint: string; vaults: Record<string, string>; roles: Record<string, string>; periods: string[] };
  deal: { phi_bps: number; ref_rate_bps: number; entitlement: string; paid_cum: string; last_lb_bps: number | null; acc: string[];
    reserve: string; opex_arrears: string; senior_arrears: string; install_cost: string; caps: string[]; raised: string[];
    comp_min_bps: number; miss_max_bps: number; opex_per_period: string; reserve_target: string; n_periods: number;
    senior_per_period: string; n_groups: number; groups_per_period: number; bond_amount: string; slash_per_miss: string; retail_limit: string };
  balances: Record<string, string>;
  token_accounts: Record<string, string>;
  positions: { investor: string; tranche: number; address: string; units: string; claimed: string }[];
  scenario: { withhold: Record<string, number>; off_violations: number[]; groups_per_period: number };
};

export function loadRun(): Run {
  // devnet record (written by .github/workflows/devnet.yml) if present, else the committed local-chain record
  for (const p of [join(process.cwd(), "public/run.json"), join(process.cwd(), "fixtures/run-local.json")]) {
    if (existsSync(p)) return JSON.parse(readFileSync(p, "utf8"));
  }
  throw new Error("run.json not found: run the executor first (scripts/run)");
}

export const usd = (base: string | number | bigint, digits = 0) => {
  const v = Number(base) / 1e6;
  return v.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
};
export const pct = (x: number, d = 2) => (x * 100).toFixed(d) + "%";
/** PRD C12: a period whose cumulative sailing time is below this is out of range and uses no lower bound. */
export const MIN_HOURS = 1800;
export const ROLE = ["지급자", "투자자 대표", "검증기관"];
const roles = (mask: number) => ROLE.filter((_, i) => mask >> i & 1).join("·");
const bp = (bps: number) => (bps / 100).toFixed(2) + "%";
const F_FEW_GROUPS = 4;
const PAYER_FLAGS: [number, string][] = [[1, "공변량 불균형"], [2, "유량계 검사"], [8, "데이터 품질"]];

export type Verdict = { label: string; why: string; kind: "ok" | "warn" | "bad"; lbUsed: boolean };
/** Plain-language verdict of a finalized period, following programs/savesail/src/logic/settle.rs (classify, finalize). */
export function verdict(run: Run, p: Period): Verdict {
  const d = run.deal, pl = p.payload;
  switch (p.outcome) {
    case 0:
      return { label: "정상", kind: "ok", lbUsed: true, why: `하한 ${bp(pl.lb_bps)}를 지금까지 쌓인 정상 연료 전체에 적용해 정산` };
    case 1: {
      const reason = pl.compliance_bps < d.comp_min_bps ? `OFF 블록 준수율 ${(pl.compliance_bps / 100).toFixed(1)}% < ${d.comp_min_bps / 100}%`
        : PAYER_FLAGS.some(([b]) => pl.flags & b) ? `지급자 쪽 검사 걸림(${PAYER_FLAGS.filter(([b]) => pl.flags & b).map(([, n]) => n).join(", ")})`
        : `지급자 공개 거부(허용 ${d.miss_max_bps / 100}% 초과)`;
      return { label: "지급자 위반", kind: "bad", lbUsed: false,
        why: `${reason} → 이 분기 연료를 상한·기준 절감률 중 큰 값 ${bp(Math.max(pl.ub_bps, d.ref_rate_bps))}로 정산(지급자에게 불리)` };
    }
    case 2:
      return { label: "투자자 대표 공개 거부", kind: "bad", lbUsed: false,
        why: `허용 ${d.miss_max_bps / 100}%를 넘겨 공개를 거부 → 이 분기 정상 연료를 0으로 정산(투자자에게 불리)` };
    case 3: {
      const hours = (p.period + 1) * d.groups_per_period * 15;
      const reason = pl.flags & F_FEW_GROUPS ? `누적 ${hours.toLocaleString()}항해시간 < ${MIN_HOURS.toLocaleString()}시간(데이터 부족)`
        : `검증기관 공개 거부(허용 ${d.miss_max_bps / 100}% 초과)`;
      return { label: "하한 보류", kind: "warn", lbUsed: false, why: `${reason} → 이번 지급 0, 다음 정상 분기의 하한으로 이 분기 연료까지 정산` };
    }
    default:
      return { label: `알 수 없는 판정(${p.outcome})`, kind: "bad", lbUsed: false, why: "" };
  }
}

/** Subject particle 이/가 for a Korean noun. */
const ga = (w: string) => { const c = w.charCodeAt(w.length - 1) - 0xac00; return w + (c >= 0 && c < 11172 && c % 28 ? "이" : "가"); };

/** The non-normal periods of this run in plain words: what the rules held back, and what was injected on purpose (scenario). */
export function exceptions(run: Run): string[] {
  const d = run.deal, gpp = d.groups_per_period, q = (g: number) => Math.floor(g / gpp) + 1;
  const out: string[] = [];
  for (const p of run.periods.filter((x) => x.outcome === 3 && x.payload.flags & F_FEW_GROUPS)) {
    const hours = (p.period + 1) * gpp * 15;
    out.push(`${p.period + 1}분기: 누적 항해시간이 ${hours.toLocaleString()}시간으로 기준 ${MIN_HOURS.toLocaleString()}시간보다 적어 하한을 보류했다. 일부러 넣은 상황이 아니라 규칙상 초기 분기에 생기는 일이다.`);
  }
  const viol = run.scenario?.off_violations ?? [];
  if (viol.length) {
    const qs = [...new Set(viol.map(q))];
    out.push(`${qs.join("·")}분기: 지급자가 OFF 블록에 세일을 켠 그룹 ${viol.length}개(${viol.join(", ")}번)를 일부러 넣었다.`);
  }
  run.schedule.forEach((s, g) => { if (s.missing) out.push(`${q(g)}분기: ${g}번 그룹에서 ${ga(roles(s.missing))} 공개를 거부하는 경우를 일부러 넣었다.`); });
  return out;
}
export const explorer = (run: Run, sig: string) =>
  run.cluster === "devnet" ? `https://explorer.solana.com/tx/${sig}?cluster=devnet` : null;
export const findTx = (run: Run, prefix: string) => run.txs.find((t) => t.step.startsWith(prefix));

/** P1 record (scripts/run/p1.ts): Token-2022 tranche tokens gated by Token ACL. */
export type P1Run = {
  cluster: string; program: string; token_acl: string; gate: string; deal: string;
  mints: { tranche: string; address: string; default_account_state: string; token_acl: string | null; supply: string;
    mint_config: { address: string; gating_program: string; permissionless_thaw: boolean } }[];
  allow_list: { address: string; mode: string; wallets: number };
  holders: { name: string; listed: boolean; account: string; position: string; frozen_at_creation: boolean; state: string; balance: string; units: string }[];
  steps: { step: string; signature: string }[];
  rejected: { label: string; signature: string | null; err: string; expect: string }[];
  checks: Record<string, boolean>;
};
export function loadP1(): P1Run | null {
  const p = join(process.cwd(), "public/p1-run.json");
  return existsSync(p) ? JSON.parse(readFileSync(p, "utf8")) : null;
}
export const explorerOf = (cluster: string, kind: "tx" | "address", id: string) =>
  cluster === "devnet" ? `https://explorer.solana.com/${kind}/${id}?cluster=devnet` : null;
