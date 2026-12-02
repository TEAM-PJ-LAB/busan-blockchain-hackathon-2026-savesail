# research — 측정·경제성 실험 (PRD 8장)

이 폴더의 코드는 SaveSail의 두 가지 주장을 숫자로 확인한다.

1. **측정**: 체인에 미리 고정한 무작위 ON/OFF 일정으로 잰 절감률은 편향이 없고, 하한으로 정산하면 투자자에게 과다 지급하지 않으며, 지급자·투자자 대표·검증기관이 할 수 있는 조작은 잡히거나 해가 없다(PRD 1.3절 M1\~M10).
2. **경제성**: 그 측정 결과로 정산하는 구조에서 후순위 수익률, 선순위 손실 확률, 지급자 손익이 목표를 만족한다(PRD 1.4절 F1\~F5).

## 재현

```bash
pip install numpy==2.5.3 scipy==1.18.1
python3 research/run_all.py                     # 전체(격자 R8·A·B·C·D → 판정 → 지급 비율 표 → 경제성 → 경쟁 방식 비교)
python3 research/run_all.py --quick 20 --twice  # 축소판을 두 번 돌려 결과 파일 sha256이 같은지 확인
```

모든 난수는 (격자, 조건 번호, 반복 번호)로 시드를 잡으므로 같은 명령이면 같은 파일이 나온다. `run_all.py`는 단계별 실행 시간과 결과 파일의 sha256을 `results/run_all.json`에 남긴다. 전체 실행은 GitHub Actions `research` 워크플로가 20개 작업으로 나눠 돌리고(`.github/workflows/research.yml`), 결과는 실행마다 `research-results-<실행 번호>` 브랜치(결과 파일만 담은 커밋)에 올린다.

## 파일

| 파일 | 하는 일 |
|---|---|
| `measure.py` | 측정 시뮬레이터 v2. `prepare(c, seed)`가 설치 전 1년 학습 데이터와 캠페인 데이터(시간 단위 운항·날씨·연료), 기준 모델, 위약 보정 분포를 만들고, `evaluate(st, sc)`가 정직한 실행 또는 조작 시나리오 하나를 적용해 추정치·신뢰구간·검사 결과와 참값을 돌려준다 |
| `grids.py` | 시험 격자 A\~D와 방법 비교 격자 R8, 신조선 모드 격자 NA\~ND(A\~D와 같은 조건·시드)와 재확인 격자 NR(기준 근처 15개 조건, 새 시드 10,000회), 조작 묶음 `attack_panel()`(137가지) |
| `run_grid.py` | 격자 실행(작업 분할·이어서 실행, 비용이 큰 묶음부터 작업에 고르게 배분). `results/raw/<격자>_<작업>.jsonl`. `<격자>@S/N`은 N개 작업 실행의 S번 작업 몫만 다시 나눠 돌린다(시간 제한에 걸린 작업 재실행, 같은 시드) |
| `judge.py` | PRD 1.3절 판정 규칙(조건별 단측 이항 검정 α = 0.1%, 격자 합산 ±2SE) 적용 → `results/judgement.json`, `judgement.md` |
| `payout_table.py` | 데모 조건(벌크선·무역풍·바람 연동 7%, 로터 5기 125 kW)에서 누적 항해시간별 **순 절감** 지급 비율 h(H) = E[max(순 하한, 0)/지급자 실제 이득] (v0.9.7, 기울이는 세일이 기본, `upright` 세워 두는 세일, `gross_mean` v0.9.6 총 절감 비율) → `results/payout_table.json` |
| `econ.py`, `run_econ.py` | 경제성 모형(정산 방식 3 × 계약 기간 3 × 연료가 경로 5, 경로 20,000개)과 F1\~F5 판정 → `results/econ.json`, `econ.md` |
| `m9_bound.py` | 유량계 잡음·캠페인 길이별로 M9-3 탐지율의 정보 이론적 상한 계산 → `results/m9_bound.json` |
| `m9_check.py` | M9-3을 못 넘은 격자 조건마다 그 조건의 이론 상한(`m9_bound.best_power`) → `results/m9_check.json` |
| `method_note.py` | 방법 비교표(R8)를 읽는 데 필요한 수치: R8 효과 0 표본 크기·표준오차, v2.0 유량계 기준 추정의 M9-2 실패 수 → `results/method_note.json` |
| `recheck.py` | 기준을 못 넘은 조건을 새 시드 10,000회로 다시 돌려 우연인지 판정(PRD 10장) → `results/recheck_<격자><조건>.json` |
| `run_r4.py` | 선택적 공개 거부의 이득(10년 정산액 대비, 거부 처리 규칙 5가지 비교)과 상한 안 거부의 편향(M6 ①②) → `results/r4.json`, `r4.md` (R4, PRD C24) |
| `run_all.py` | 위 단계를 한 번에 실행하고 시간·sha256 기록(R7) |
| `fuelcast_check.py` | 공개 실선박 운항 데이터(FuelCast, CC BY-NC-ND 4.0)에 무작위 ON/OFF와 알려진 세일 효과를 넣어 같은 추정기·하한·판정 규칙을 적용 → `results/fuelcast.json`(README 5.3절). 원자료는 저장소에 없고 `python3 research/fuelcast_check.py <파일 폴더>`로 실행하며 `pandas`·`pyarrow`가 필요하다. `run_all.py`에는 들어 있지 않다 |
| `compare.py` | 경쟁 방식 비교(README 10.2, PRD R11): 격자 A·B·D 186개 조건을 run_grid.py와 같은 시드로 만들고 SaveSail(표준·신조선), 전후 비교(점추정·정답으로 맞춘 안전 여유), 승무원·지급자·제조사가 고르는 ON/OFF, FEET식 전환 비교(평균·신뢰구간 하한), 제조사 예측(약속대로·성능 불확실성 반영)으로 같은 캠페인을 정산 → `results/raw/cmp/`, `results/compare.json`, `compare.md`. GitHub Actions `research` 워크플로에서 격자 이름 `CMP`로 실행 |
| `fuelcast_compare.py` | 같은 비교를 실선박 데이터(fuelcast_check.py의 9개 조건)에서 → `results/fuelcast_compare.json` |
| `econ_compare.py` | 금융 구조 비교(README 10.4): 고정 리스, 제조사 예측 정산, 전후 비교 정산, 직접 구매(해진공 보증 대출)를 econ.py와 같은 경로 2만 개에서 투자자 수익률 중앙값을 맞춰 비교, 지급자 NPV 차이 분해, 선사 부도(2년 연속 적자면 포기) 시나리오 → `results/econ_compare.json`, `econ_compare.md` |
| `interval_alt.py` | 투자자 몫을 올릴 수 있는지: 표준 추정에 신조선 모드의 설계 기반 신뢰구간을 붙여 채택 구간과 비교(12개 조건 × 2,000회) → `results/interval_alt.json` |
| `lit_check.py` | 문헌 기반 견고성 점검([`docs/evidence.md`](../docs/evidence.md)): 전환 잔류(지연 τ, 제외 길이, 캠페인 중 점검), 속력 반응, 재분석 속력·풍속 오차와 강풍 과소, 계측 잡음, 오염, 안전 예외 규칙(v0.9.5·기각안·ITT)과 골라 접기 공격, 46개 조건 × 2,000회 → `results/lit_check.json`, `lit_check.md` |
| `storm_patch.py` | C17 변경 뒤 저장된 격자 원자료에서 강풍 시나리오만 같은 시드로 다시 실행(연구 워크플로 `grids=STORM`, `patch_branch`) |
| `fold_econ.py` | ITT(C17 v0.9.6)의 강풍 접기 손실(같은 시드 정직한 캠페인 400회)과 그 손실을 넣은 금융 모형: 같은 φ와 IRR 12%로 다시 푼 φ, 5개 연료가 경로 → `results/fold_econ.json`, `fold_econ.md` |
| `net_check.py` | 순 절감 정산 점검(PRD C30\~C34, README 5.6): 각 배의 참 정지 저항 계수·추진 효율·발전기 연료 소비율을 계약 범위 안에서 뽑아 순 하한과 지급자 실제 이득을 비교(15개 조건 × 400회, 범위 밖 스트레스 3개 포함), 같은 캠페인의 v0.9.6 총 절감 정산 손실, 순 절감 지급 비율로 다시 푼 φ와 선별 기준(φ ≤ 0.85가 되는 최소 순 절감) → `results/net_check.json`, `net_check.md` |
| `results/newbuild/` | 신조선 모드(PRD C28, README 5.4절) 판정: `judgement.json`(격자 NA\~ND), `m9_check.json`, `recheck_NR.json`(새 시드 재확인). `v1`·`v2`·`v3`은 기준을 넘지 못한 이전 방식의 판정(보관) |
| `legacy/` | v1(6시간 블록·로그선형 모델·그룹 부트스트랩) 실험 E1\~E7 재현용. 결과는 `results/v1/` |

## 측정 방법 (채택안, PRD 7.2절)

- **설계**: 3시간 블록, 5블록(15시간) 그룹마다 OFF 1블록. OFF 위치는 세 참여자의 해시 체인 값을 합친 sha256으로 정해져 아무도 고를 수 없다. 블록 첫 15분은 전환 과도 구간으로 뺀다(첫 시간 가중치 0.75).
- **기준 모델**: log(무세일 연료)를 독립 속력(제3자 AIS + 해류 보정)·보고 흘수·재분석 맞바람 성분·재분석 파고의 자연 3차 스플라인으로 예측. 설치 전 데이터로만 학습. 설치 전 데이터가 없는 신조선은 신조선 모드(`newbuild=True`, PRD C28): 캠페인의 OFF 블록으로 교차 적합하고, 신뢰구간은 OFF 블록에서 읽은 설계 기반 분산(`off_design_var`)으로 구한다.
- **추정치**: `r̂ = 1 − (ΣON 실제/ΣON 예측) ÷ (ΣOFF 실제/ΣOFF 예측)`. 같은 날씨·선체 상태가 ON·OFF에 무작위로 섞이므로 모델 오차가 상쇄된다.
- **신뢰구간**: 교차 적합 위약 보정. 설치 전 데이터를 시간순 5등분해 표본 밖 예측을 만들고, 거기에 캠페인과 같은 무작위 일정을 1,000번 가상으로 적용해 "효과가 없을 때 나오는 추정 오차" 분포를 잰다. 그 2.5·97.5% 분위수로 하한·상한을 만든다.
- **조작 검사**: 공변량 균형(속력·흘수·맞바람·파고와 보고값−독립값의 ON·OFF 차이, Newey–West 표준오차, z = 4), 연료/축동력 균형(엔진 시험 곡선으로 보정, z = 4), 항차별 연료 수급 서류(BDN) 대조(max(0.5%, 4σ)), 계측기 Ed25519 서명.

## 판정 기준

`judge.py`는 PRD 1.3절 기준표를 그대로 코드로 옮겼다. 기준은 팀이 먼저 정한 고정값이며 결과를 보고 낮추지 않는다. 기준을 벗어난 조건은 같은 조건을 다른 시드로 10,000회 다시 돌려 우연인지 확인하고, 그래도 벗어나면 방법을 고쳐 격자 전체를 다시 돌린다(PRD 10장). 결과와 수정 내역은 `results/`에 남는다.
