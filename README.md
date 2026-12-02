# SaveSail

**선박 풍력 세일을 선사 초기 비용 없이 달고, 검증된 순 절감액으로만 갚는 실물자산 금융**

> 부산 블록체인 해커톤 2026 · Busan RWA 트랙 · Team PJ
> 상태(2026-11-29): **순 절감 정산(v0.9.7)** — 세일이 쓴 전기와 세워 둔 세일의 공기 저항을 정산에서 빼서, 지급자가 세일이 없을 때보다 손해 보지 않게 했다(5.6절). 솔라나 프로그램 20개 명령(P0 15 + 토큰화 P1 5) 구현·테스트 완료, 오프체인 검증기·실행기·웹 완료, 측정 격자 A\~D·경제성 모의실험 완료, 공개 실선박 데이터 시험 9개 조건 통과(5.3절), 설치 전 데이터가 없는 신조선 모드 모의실험 통과(5.4절), devnet 전체 흐름 3회 연속 성공(v0.9.7 순 절감 정산, 회당 525건, 1,483\~1,494초), devnet에서 Token-2022 수익권 토큰 + Token ACL 허용 목록 동작 확인([`docs/deployments.md`](docs/deployments.md))

| | |
|---|---|
| 데모 | https://team-pj-lab.github.io/busan-blockchain-hackathon-2026-savesail/ (GitHub Pages, devnet 실행 기록과 체인 계정을 자동 대조) |
| 빌드 | `cargo build-sbf` |
| 테스트 | `cargo build-sbf && cargo test && python3 scripts/check_k2.py && python3 -m pytest offchain/tests` |
| 데모 흐름 실행 | `cd scripts && npm ci && npx tsx run/run.ts local` (devnet: `.github/workflows/devnet.yml`), 토큰화: `npx tsx run/p1.ts local` (devnet: `devnet-p1.yml`) |
| 실험 재현 | `python3 research/run_all.py` (같은 시드면 결과 파일 sha256이 같음) |
| 문서 | [개발 PRD](docs/PRD.md) · [텀시트](docs/termsheet.md) · [DB증권 실증 비교](docs/db-comparison.md) · [예상 질문](docs/qna.md) · [실험](research/README.md) |

### 솔라나 활용 내역

| 솔라나 기능 | SaveSail에서 하는 일 | 확인 |
|---|---|---|
| Anchor 프로그램(명령 20개) | 모집·일정·검증·정산·배분·청구를 전부 체인에서 집행 | 오류 경로 155건, 오류 코드 36개 전부 발생([6.1절](#61-프로그램-구성-구현)) |
| 해시 체인 커밋·공개 | 지급자·투자자 대표·검증기관이 미리 묶은 값으로 OFF 블록을 정해 아무도 일정을 고를 수 없음 | 공개값을 앵커와 체인이 직접 대조([4.3절](#43-일정을-아무도-고를-수-없게-만드는-방법)) |
| 다자 확정 | 검증기관 3곳 중 2곳 투표와 판정 설정 해시로 정산 확정 | 6.1절 |
| Token-2022 (DefaultAccountState·Transfer Hook·메타데이터) | 선·후순위 수익권 토큰. 새 계정은 동결, 이전 때 훅이 양쪽 미청구 배분을 먼저 확정 | 훅 14,197 CU, 무작위 이전·배분 1,000회에서 끝수 외 차이 0 |
| Token ACL(sRFC 37) + 허용 목록 게이트 | 허용 목록 지갑만 스스로 동결을 풀고 수령 | devnet에서 목록 밖 지갑 실패까지 확인([`deployments.md`](docs/deployments.md) P1절) |
| Ed25519 사전 컴파일 | 검증기관은 서명만, 제출은 누구나(대리 승인) | 최대 66,923 CU |
| PDA 상태 계정 + 금고 6개 | 워터폴(운영비 → 선순위 → 준비금 → 후순위) 금고, 단위당 누적 배분 청구 | 금고 잔액 = 장부(무작위 흐름 300회) |
| devnet 실행 | 배포부터 청구까지 525건 자동 전송, 웹이 체인 계정과 대조 | 3회 연속 성공, 화면 값 333/333 일치 |

---

## 목차

1. [한눈에 보기](#1-한눈에-보기)
2. [문제: 세일은 연료를 아끼는데 왜 안 다는가](#2-문제-세일은-연료를-아끼는데-왜-안-다는가)
3. [해결책: SaveSail 구조](#3-해결책-savesail-구조)
4. [핵심 기술: 체인에 미리 고정한 무작위 ON/OFF 검증](#4-핵심-기술-체인에-미리-고정한-무작위-onoff-검증)
5. [사전 실험 결과](#5-사전-실험-결과)
6. [솔라나 설계](#6-솔라나-설계)
7. [국내 법·제도 경로](#7-국내-법제도-경로)
8. [왜 부산인가](#8-왜-부산인가)
9. [시장과 사업 모델](#9-시장과-사업-모델)
10. [기존 방식과 비교](#10-기존-방식과-비교)
11. [위험과 대응](#11-위험과-대응)
12. [진행 현황과 로드맵](#12-진행-현황과-로드맵)
13. [팀](#13-팀)
14. [참고 자료](#14-참고-자료)

---

## 1. 한눈에 보기

| 항목 | 내용 |
|---|---|
| 기초자산 | 선박에 설치하는 풍력보조추진장치(WAPS: 로터세일, 석션세일 등)와 그 장치가 만드는 연료 절감 현금흐름 |
| 문제 | 세일은 연료를 6\~10% 줄이지만 [[1]](#14-참고-자료) [[2]](#14-참고-자료), 선사는 초기 비용과 "정말 그만큼 아끼는지" 불확실성 때문에 투자를 미룬다. 연료비를 용선주가 내는 경우 선사가 투자해도 이익은 용선주에게 가는 분할 인센티브도 있다 |
| 해결 | 신탁(SPV)이 설치비 100%를 대고, 연료비를 부담하는 쪽(선사 또는 용선주)은 **검증된 순 절감액의 일정 비율(φ)만** 낸다. 순 절감은 세일을 켜서 아낀 연료에서 세일이 쓴 전기의 발전기 연료와 세워 둔 세일의 공기 저항을 뺀 값이다. 고정 지급이 없고 순 절감으로 정산하니, 지급자는 세일이 없을 때보다 손해를 볼 수 없다(5.6절) |
| 핵심 기술 | 세일을 **미리 체인에 고정한 무작위 일정**으로 켜고 끈다(3시간 블록, 5블록 중 1개 OFF). 아무도 일정을 고를 수 없으니 절감량 추정에 편향이 생기지 않는다 |
| 투자자 구조 | 선순위(안전, 개인 투자자 대상 후보)와 후순위(위험, 용선주·세일 제조사·기관 후보)로 나눈다. 선순위는 보수적 연료가격으로 설치비의 19.4%<!--n:econ.json:table.35.senior_share:.1f-->만 잡아, 연료가가 2년차부터 460달러로 떨어져도 미상환 확률 0.035%<!--n:econ.json:checks.F2.senior_loss.drop460:.3f-->(모의실험 경로 20,000개) |
| 왜 솔라나 | 무작위 일정 고정, 검증 결과 서명, 현금흐름 배분(워터폴), 투자자 자격·한도 통제를 누구도 몰래 바꿀 수 없는 공개 기록으로 남긴다 |
| 왜 부산 | 부산으로 본사를 옮긴 선사(에이치라인해운, SK해운, HMM, 흥아해운 예정), DB증권 BIFC 입주, 해양진흥공사·한국선급·마리나체인이 모두 부산에 있다. DB증권이 진행 중인 부산 탄소감축 STO 실증(선박 탈황장치 리스채권)의 다음 단계가 될 수 있다 |
| 경쟁 방식 대비 | 같은 캠페인 186개 조건을 10가지 방식(SaveSail 표준·신조선 포함)으로 정산했을 때, 효과 0인데 지급하거나 참값보다 많이 지급할 확률을 모든 조건에서 2.5% 안으로 지킨 방식은 SaveSail뿐이다. 전후 비교는 그 확률이 54.7%<!--n:compare.json:summary.BA.overpay:.1f*100-->, FEET식 전환 비교는 효과 0일 때 54.6%<!--n:compare.json:summary.FT.false_pay:.1f*100-->다(10장) |
| 선례와 다른 점 | 절감액으로 갚는 개조 금융 자체는 새롭지 않다. 2014년 SSI가 Save As You Sail을 제안했고 [[64]](#14-참고-자료), 2025년 GCMD 등이 FEET를 만들었다 [[65]](#14-참고-자료). SaveSail이 더하는 것은 ① 누구도 고를 수 없는 무작위 측정 ② 세일 자체 연료까지 뺀 순 절감 정산 ③ 개인 투자자가 살 수 있는 선순위 토큰이다(10.1절) |
| 누구에게 파나 | 두 갈래. **금융(Finance)**: 설비 투자 여력이 부족한 선사와 연료비를 내는 용선주. **검증(Verify)**: 돈은 있지만 "정말 얼마나 아끼나"를 재야 하는 선사(HMM처럼 자체 실증 중인 곳)와 FEET 같은 펀드, 선급. 금융은 선별 기준(지급자 몫 15% 이상)을 넘는 배만 받는다(5.6절, 9.3절) |
| 해커톤 범위 | 솔라나 devnet에서 100% 동작하는 데모(합성 데이터): 일정 고정 → 운항 데이터 해시 기록 → 검증 서명 → 정산 → 선·후순위 배분 |

한 줄로 말하면, **"아낀 만큼만 갚는 세일 금융"을, 아낀 양을 누구도 조작할 수 없게 재는 방법과 함께 솔라나 위에 올린 것**이다.

---

## 2. 문제: 세일은 연료를 아끼는데 왜 안 다는가

### 2.1 세일은 실제로 연료를 줄인다

- 2026년 발표된 연구는 풍력 추진이 선종에 따라 연료 소비를 1\~12.5%, 바람 조건이 맞는 선박 전체로는 세일 수에 따라 6.3\~9.4% 줄일 수 있다고 추정했다. [[1]](#14-참고-자료)
- 브라질 광산회사 Vale는 자사 전용선의 로터세일이 선박에 따라 연료 소비를 최대 10% 줄인다고 밝혔고, 브라질–아시아 항로가 바람 조건에서 유리하다고 설명했다. [[2]](#14-참고-자료) [[3]](#14-참고-자료)
- 공개된 실측 결과도 같은 범위다. Maersk Pelican(LR2 유조선)은 1년간 연료를 8.2% 줄였는데, 설치 전에 만든 기준선과 비교한 값이다(Lloyd's Register 검증). [[34]](#14-참고-자료) 캄사르막스 벌크선 TR Lady는 167회가 넘는 ON/OFF 시험에서 순 연료 절감 9.1%(운항일당 1.9톤)가 나왔다(Lloyd's Register Advisory 검증). [[35]](#14-참고-자료) 2010\~2025년 로터세일 25척의 공개 자료를 모은 연구는 절감률을 보통 4\~15%로 정리했다. [[36]](#14-참고-자료)
- 국제풍력선박협회(IWSA) 집계로 2026년 9월 기준 400GT 이상 선박 116척이 약 250기의 장치를 달고 운항 중이며, 약 80척이 발주·설치 계약 단계다. 유조선과 벌크선이 설치 대수에서 앞선다. [[4]](#14-참고-자료) [[5]](#14-참고-자료)

### 2.2 그래도 안 다는 이유 세 가지

1. **초기 비용과 재무 부담.** 세일은 척당 수백만 달러 단위의 설비다. 대규모 선박 투자로 차입이 늘어난 선사에게는 추가 차입 자체가 부담이다. 예를 들어 에이치라인해운은 2026년 상반기 부채비율 362.7%를 기록했고 신규 투자를 줄이는 중이라고 보도됐다. [[6]](#14-참고-자료)
2. **분할 인센티브.** 정기용선에서는 선주가 장비 비용을 내도 연료 절감 이익은 용선주가 가져간다. 건화물 정기용선 시장을 분석한 연구는 선주가 용선료로 되찾는 몫이 보통 연료 절감의 14\~27%에 그친다고 추정했고 [[62]](#14-참고-자료), 다른 보고서는 용선주가 연료비를 내는 경우를 약 70%로 봤다 [[63]](#14-참고-자료). BIMCO가 2026년 10월 이 문제를 풀기 위해 「Energy Saving Device Retrofit Addendum 2026」을 채택했을 정도로 업계의 오래된 장벽이다. [[7]](#14-참고-자료) [[8]](#14-참고-자료)
3. **측정 불신.** "정말 그만큼 아꼈는가"를 믿을 수 없으면 절감액 연동 금융은 성립하지 않는다. 세계 최초의 절감액 연동(pay-as-you-save) 선박 개조 펀드인 FEET 관계자들도 이 구조의 신뢰성은 측정 품질에 달려 있다고 강조했다. [[9]](#14-참고-자료)

### 2.3 측정이 왜 어려운가: 전후 비교의 함정

가장 흔한 방법은 "설치 전 연비"와 "설치 후 연비"를 비교하는 것이다. 그런데 선체 오염, 엔진 상태, 항로, 계절, 화물량이 시간에 따라 함께 변한다. 우리 모의실험(5.1절)에서 같은 선박을 설치 전후로 비교하면 **전후 비교 편향의 중앙값이 2.21%p<!--n:judgement.json:summary.ba_median_abs:.2f-->**였다(편향 0.5%p 이상인 조건 기준). 공개된 실선박 운항 데이터로 같은 비교를 해도 효과가 0인데 2.04<!--n:fuelcast.json:summary.ba_abs_min:.2f-->\~2.93%p<!--n:fuelcast.json:summary.ba_abs_max:.2f-->의 가짜 효과가 나왔다(5.3절). 이 오차를 없애지 못하면 투자자도 지급자도 숫자를 믿을 수 없다.

---

## 3. 해결책: SaveSail 구조

### 3.1 참여자와 흐름

```mermaid
flowchart LR
    subgraph 투자자
        S["선순위 투자자<br/>개인·기관"]
        J["후순위 투자자<br/>용선주·세일 제조사·기관"]
    end
    T["신탁/SPV<br/>세일 소유"]
    M["세일 제조사"]
    P["지급자<br/>연료비 부담 선사 또는 용선주"]
    V["검증기관<br/>2-of-3 서명"]
    C[("솔라나<br/>일정·해시·정산 기록")]

    S -->|"투자금"| T
    J -->|"투자금"| T
    T -->|"설치비 100%"| M
    M -->|"세일 설치"| P
    P -->|"운항 데이터 해시"| C
    V -->|"검증 절감액 서명"| C
    P -->|"검증 절감액 × φ"| T
    T -->|"1순위 원리금"| S
    T -->|"잔여 현금"| J
```

### 3.2 단계별 동작

1. **계약.** 신탁이 세일을 사서 소유하고, 지급자와 성과연동 이용계약을 맺는다. 지급자는 연료비를 실제로 부담하는 쪽이다. 정기용선이면 용선주, 선주가 연료비를 내는 운송계약이면 선주다. 선주·용선주 사이의 비용·이익 배분은 BIMCO 2026 부속서 같은 표준 계약 틀로 정한다.
2. **설치.** 신탁이 설치비 100%를 낸다. 지급자의 초기 비용은 0원이다.
3. **일정 고정.** 검증 기간이 시작되기 전에 선사·투자자 대표·검증기관이 각자 비밀값을 체인에 약속(commit)한다. 이 값들로 ON/OFF 일정이 정해지며, 누구도 혼자 일정을 고를 수 없다(4장).
4. **운항과 기록.** 세일은 일정대로 켜지고 꺼진다. 연료 유량계·세일 제어기·위치(AIS)·기상 데이터의 해시가 주기적으로 체인에 남는다. 원본 데이터는 선사 영업 비밀이므로 체인에 올리지 않고 검증기관이 보관한다.
5. **검증.** 검증기관이 ON 구간과 OFF 구간의 연비를 비교해 절감률을 계산한다. 여기서 **세일 자체가 쓴 연료를 뺀다.** 봉인 급전 계량기로 잰 세일 전력의 발전기 연료, 그리고 세워 둔 세일의 공기 저항이다(계약에 고정한 범위에서 지급자에게 유리한 끝). 이 순 절감의 **95% 신뢰구간 하한**을 정산 기준으로 서명한다. 지급자가 실제 이득보다 많이 낼 가능성은 2.5% 안으로 묶인다(5.6절 시험의 현재 규칙 조건에서 최대 0.25%<!--n:net_check.json:by.tilt_s0.over:.2f*100-->).
6. **정산.** 지급자는 `검증 순 절감 연료량 × 계약 지정 연료가격 지수 × φ`만 낸다. 순 절감이 0 이하이면 지급도 0이다.
7. **배분(워터폴).** 들어온 돈은 ① 운영·정비 비용 → ② 선순위 원리금 → ③ 준비금 → ④ 후순위 순서로 자동 배분된다. 선순위가 못 받은 금액은 다음 기간으로 이월된다.
8. **종료.** 계약 기간(기본 10년, 지급자 몫 15%를 못 지키는 배는 12년)이 끝나면 세일 소유권이 선박 쪽으로 넘어가고, 이후 절감액은 100% 선박 쪽 몫이다.

### 3.3 참여자별로 얻는 것

| 참여자 | 얻는 것 | 부담하는 위험 |
|---|---|---|
| 지급자(선사·용선주) | 초기 비용 0, 고정 지급 0. 계약 기간에는 순 절감액의 (1−φ, 계약상 최소 15%), 종료 후에는 100%. 연료 절감에 딸린 규제 비용 절감(EU ETS 배출권, IMO 규제가 생기면 그 부담금)은 전부 지급자 몫 | 지급 때문에 생기는 금전 손실은 없다(순 절감으로 정산하므로 지급액이 세일이 없을 때 대비 실제 이득을 넘지 않는다, 5.6절). 세일이 고장 나 추력 없이 돌면 그 전기는 지급자가 쓰므로 제조사 가용성 보증과 제어기 정지 규칙으로 막는다. 다만 설치 기간 운항 중단, 갑판 공간·운항 제약 같은 비금전 비용은 계약으로 배분해야 한다 |
| 선순위 투자자 | 연 5%(모의실험 가정) 고정 일정의 원리금, 1순위 변제 | 연료가 급락 + 성능 부진이 동시에 오는 극단 상황 |
| 후순위 투자자 | 잔여 현금 전부. 기준 시나리오 중앙값 IRR 약 12%(모의실험) | 성능·연료가격 위험의 대부분 |
| 세일 제조사 | 금융이 붙은 판매 채널. 후순위 참여 시 자사 성능에 대한 신뢰를 직접 증명 | 후순위 참여분 |
| 검증기관 | 표준화된 검증 업무 | 서명 책임 |

후순위 후보로 용선주를 꼽는 이유가 있다. 정기용선에서는 용선주가 연료비를 내므로, 연료가가 떨어져 후순위 수익이 줄 때 용선주의 연료비 부담도 함께 줄어든다. 위험이 자연스럽게 상쇄되는 구조다. 다만 실제 참여 의사는 확인되지 않았다(11장).

### 3.4 φ(지급 비율)는 어떻게 정하나

φ는 후순위 투자자가 목표 수익(모의실험에서는 중앙값 IRR 12%)을 얻을 수 있는 최소 비율로 정한다. 하한 정산, 누적 재정산, 순 절감 정산까지 넣은 모의실험에서 기준 사례(설치비 400만 달러, 연 순 절감 1,500톤, 연료 750달러/톤, OFF 블록에서 눕히는 기울이는 세일)의 φ는 7년 계약 1.040<!--n:econ.json:phi.trueup_7:.3f-->, 10년 계약 0.841<!--n:econ.json:phi.trueup_10:.3f-->, 12년 계약 0.768<!--n:econ.json:phi.trueup_12:.3f-->였다(5.2절). 7년은 φ가 1을 넘어 성립하지 않는다. 그래서 **10년 계약을 기본안**으로 두고, 데모 계약도 φ = 0.841<!--n:econ.json:phi.trueup_10:.3f-->을 쓴다.

**계약 규칙: 지급자 몫은 15% 이상(φ ≤ 0.85).** φ가 높을수록 지급자는 1톤을 더 아껴도 가져가는 몫이 작아, 세일을 잘 쓸 이유가 약해진다. 그래서 상한을 두고, 기본 기간에 상한을 넘는 배는 12년으로 늘리며, 그래도 넘으면 금융하지 않고 검증 모듈만 제공한다. 같은 계산으로 나온 선별 기준은 설치비 400만 달러당 연 순 절감 1,483<!--n:net_check.json:finance.tilted_10.s0_min:.0f-->톤 이상(기울이는 세일, 10년), 세워 두는 세일은 12년에 1,512<!--n:net_check.json:finance.upright_12.s0_min:.0f-->톤 이상이다. 순 절감 기준 단순 회수기간으로 3.60<!--n:net_check.json:finance.tilted_10.payback_max_y:.2f-->년, 3.53<!--n:net_check.json:finance.upright_12.payback_max_y:.2f-->년 이하다(5.6절). 운항 쪽 유인은 신고 없는 정지 조항(4.5절)과 규제 비용 절감의 지급자 귀속(3.3절)으로 보탠다.

---

## 4. 핵심 기술: 체인에 미리 고정한 무작위 ON/OFF 검증

### 4.1 원리

신약 임상시험이 약과 위약을 무작위로 배정하듯, 세일을 켜는 시간과 끄는 시간을 무작위로 배정한다. 그러면 날씨, 선체 오염, 항로, 화물량 같은 모든 외부 요인이 ON과 OFF에 평균적으로 똑같이 섞인다. 두 구간의 연비 차이는 세일 효과만 남는다.

DNV의 WAPS 성능 평가 권고안(RP)도 비슷한 운항·환경 조건에서 장치를 켜고 끄는 on/off 방법을 제안한다. [[10]](#14-참고-자료) Lloyd's Register Advisory가 검증한 TR Lady 사례도 ON/OFF 시험으로 절감을 쟀다. [[35]](#14-참고-자료) 다만 이런 실선 ON/OFF 원자료는 공개되지 않는다. 2026년 연구도 풍력 보조 추진 선박의 실선 운항 데이터는 산업 기밀 때문에 공개 데이터가 드물다고 적었다. [[37]](#14-참고-자료) 그래서 세일이 없는 공개 실선박 데이터로 방법을 따로 시험했다(5.3절). SaveSail은 여기에 두 가지를 더한다.

1. **무작위 배정을 미리 체인에 고정한다.** 사람이 "오늘은 바람이 좋으니 켜자"처럼 고르면 편향이 생긴다. 일정이 체인에 먼저 고정되면 누구도 결과를 유리하게 만들 수 없다.
2. **정산 규칙까지 코드로 고정한다.** 어떤 데이터로, 어떤 식으로, 어떤 신뢰구간으로 정산하는지 사전에 공개되어 있다.

### 4.2 일정 설계

| 항목 | 값 | 근거 |
|---|---|---|
| 블록 길이 | 항해 시간 3시간, 블록 첫 15분은 전환 구간으로 계산에서 제외. 제외 길이는 배마다 시운전에서 잰 응답 시간 상수 τ로 `max(15분, 3τ)`, 3τ가 1시간을 넘으면 6시간 블록 | 6시간보다 오차가 작다(R8, `research/results/judgement.md`). 전환 직후 잔여 효과가 하한을 깎지 않게 한다. 캠페인 중에도 OFF 블록 첫 시간의 잔류를 점검한다([근거 문서 2.3절](docs/evidence.md#23-전환-뒤-제외-구간과-잔류-효과-점검)) |
| 그룹 | 연속 5블록(15시간)마다 정확히 1블록 OFF | OFF 20%: 정밀도와 잃는 절감의 절충(v1 실험) |
| 1년차 | 3,600 항해시간 전부 적용 → OFF 20% | 첫해에 성능을 정밀하게 확정 |
| 2년차 이후 | 매년 900시간 확인 캠페인 | 성능 저하 감시와 누적 재정산 갱신 |
| 최소 데이터 | 누적 1,800 항해시간 전에는 하한을 쓰지 않음 | 짧은 데이터의 잘못된 지급 방지 |
| 적용 범위 | 대양 항해 구간(대수속력 10노트 이상), 입출항·정박 제외 | 운항 안전과 데이터 품질 |
| OFF 상태 | 기울일 수 있는 세일은 OFF 블록에서 눕힌다(제어기 기록 `LOW`). 세워 두는 세일은 멈춰 두고 그 공기 저항을 정산에서 뺀다 | 멈춘 로터도 공기 저항이 있어 'OFF'와 '세일 없는 배'는 다르다(Anemoi·Lloyd's Register 검증 문서) [[35]](#14-참고-자료). 데모 배치(24 m × 4 m 로터 5기)는 판오션 VLOC Sea Zhoushan과 같고, 이 배의 로터는 기울일 수 있다 [[61]](#14-참고-자료) |
| 안전 예외 | 선장은 언제든 세일을 접을 수 있다. 접은 시간도 지시상 ON 시간으로 추정에 그대로 남긴다(ITT). 기상 확인도, 거부 상한 계산도 없다 | 지급자의 선택으로 빠지는 시간이 없어 고를 수 없고, 접으면 실제 절감만 사라져 지급자가 덜 내는 몫(φ)이 잃는 절감보다 작다. 그래서 접는 판단에 돈 문제가 끼지 않는다(PRD C17 v0.9.6, [근거 문서 6장](docs/evidence.md#6-강풍-안전-예외c17--v096에서-고침)) |

세일을 꺼서 잃는 절감액은 경제성 모델에 모두 반영했다(5.2절).

### 4.3 일정을 아무도 고를 수 없게 만드는 방법

```mermaid
sequenceDiagram
    participant V as 검증기관
    participant O as 지급자
    participant I as 투자자 대표
    participant C as 솔라나 프로그램
    O->>C: 해시 체인 앵커 등록
    I->>C: 해시 체인 앵커 등록
    V->>C: 해시 체인 앵커 등록
    Note over C: 캠페인 시작. 앵커 변경 불가
    loop 그룹(15시간)마다
        V->>C: 이번 그룹 값 먼저 공개
        O->>C: 이번 그룹 값 공개
        I->>C: 이번 그룹 값 공개
        C->>C: 체인 값 검증 후 세 값의 sha256 → OFF 블록 결정
    end
```

- 각 참여자는 캠페인 시작 전에 자신만 아는 값으로 만든 **해시 체인의 끝값(앵커)**만 등록한다. 그룹마다 다음 값을 공개하면 프로그램이 앵커와 이어지는지 확인하고 세 값을 합쳐 OFF 블록을 정한다.
- **검증기관이 먼저 공개한다.** 마지막 공개자는 결과를 계산한 뒤 거부를 고를 수 있는데, 지급자·투자자 대표에게는 불리 정산이 있지만 검증기관에게는 없기 때문이다(PRD C18).
- 공개를 거부한 그룹은 다섯 블록을 모두 켠 채 추정에서 빼고, 거부한 쪽 보증금을 깎고, 거부한 쪽에 불리하게 정산한다. 슬롯 해시 같은 대체 난수는 쓰지 않는다. 대체 처리를 보내는 쪽이 시점을 골라 결과를 고를 수 있기 때문이다(PRD C2, C14).
- 세 참여자 중 한 명만 정직해도 결과는 예측할 수 없다. 승무원은 다가오는 15시간 일정만 알게 된다.

### 4.4 절감률 계산과 정산 기준

1. **연료.** 추정에 쓰는 연료는 봉인 토크미터의 축동력을 엔진 시험 곡선(부하별 연료 소비율)으로 바꾼 값이다. 곡선의 수준·기울기만 설치 전 데이터의 유량계/축동력 비로 보정한다. 유량계는 균형 검정과 지급 연료량 집계에 쓴다. 이렇게 하면 유량계 조작이 추정에 닿지 않는다(PRD C22, 5.1절).
2. **기준 모델.** 제3자 AIS로 받은 속력, 보고 흘수, 공개 재분석 자료의 바람·파고로 "세일이 없을 때의 연료"를 예측하는 회귀(자연 3차 스플라인). 선박이 보고하는 속력·풍속 대신 독립 값을 쓰므로 보고값을 블록 종류별로 바꿔도 추정이 움직이지 않는다(PRD C20).
3. **추정식.** `절감률 = 1 − (ON 실제/ON 예측) ÷ (OFF 실제/OFF 예측)`. 모델은 정밀도만 높인다. 편향이 없다는 보장은 무작위 배정에서 나온다.
4. **신뢰구간.** 설치 전 데이터에서 캠페인과 같은 길이의 구간에 같은 무작위 일정을 1,000번 가상으로 적용해 "효과가 없을 때의 오차" 분포를 재고, 그 2.5·97.5% 분위수로 하한·상한을 만든다(PRD C9, C23).
5. **정산.** 분기마다 지금까지 쌓인 데이터 전체로 하한을 다시 구하고, 누적 정산액과 이미 낸 돈의 차액만 낸다(누적 재정산). 하한이 오르면 앞선 분기 연료까지 다시 평가된다(PRD C1). 정산에 곱하는 ON 연료는 OFF→ON 전환 직후 15분만 빼고 전부 센다. v0.9.6은 전환이 없는 블록까지 첫 15분을 빼서 ON 연료의 8.3%가 정산에서 빠졌다(PRD C31).
6. **연료 가격.** 계약에서 정한 공개 벙커유 가격 지수(데모 750달러/톤 고정).
7. **순 절감(정산 값, PRD C30).** 위 하한으로 계산한 절감 연료에서 ① 봉인 급전 계량기 전력량 × 발전기 연료 소비율(시운전 성적서 범위의 상한) ② 세워 둔 세일의 공기 저항 연료를 뺀다. 공기 저항은 멈춘 원기둥의 항력 `0.5 ρ C_d A V_a (U cos θ + V)`를 추진 효율로 나눈 축동력이고, 풍속·풍향은 재분석, 속력은 AIS 값을 쓴다. 저항 계수 범위의 상한 0.7은 고레이놀즈수 원기둥 실험값이다 [[58]](#14-참고-자료). 체인 프로그램은 절감액을 `ON 연료 × r/(1−r)`로 계산하므로, 검증기는 그 값이 순 절감이 되는 비율 r을 서명한다. 프로그램은 바꾸지 않았다.

### 4.5 조작과 대응

| 시도 | 대응 | 실험 결과(5.1절) |
|---|---|---|
| OFF 블록에 세일을 켬 | 제조사 키로 서명한 제어기 로그로 탐지, 위반 그룹 제외, 준수율 95% 미만이면 그 분기를 누적 상한과 기준 절감률 중 큰 값으로 정산 | M7 |
| 결과를 보고 공개 거부 | 검증기관 선공개, 거부 상한 0.5%, 거부한 쪽에 불리 정산, 보증금 차감 | M6 |
| OFF 구간에서 감속 | 독립 속력이 모델에 들어가고, 속력·흘수·맞바람·파고 ON/OFF 균형 검정 | M8 |
| 보고 속력·풍속·풍향·파고·흘수 조작 | 독립 값으로 추정, 보고값−독립값 균형 검정 | M8 |
| 유량계 조작(덜 읽기, 합계 맞추며 옮기기) | 추정은 축동력 기준, 연료/축동력 균형 검정과 항차 연료 수급 서류(BDN) 대조, 계측기 서명 | M9 |
| 강풍 핑계로 세일 접기 | 접은 시간도 추정에 남김(ITT): 고를 수 있는 시간이 없고, 접으면 지급자가 손해 | M6, [`lit_check`](docs/evidence.md#6-강풍-안전-예외c17--v096에서-고침) |
| 신고 없이 ON 블록에서 세일을 멈춤 | 선장 안전 신고, 제어기 고장 기록, 재분석 강풍(13.9 m/s 이상)이 없으면 그 시간은 하한 절감률로 돌린 것처럼 정산(PRD C33). 선장의 안전 판단은 신고만 하면 그대로 존중 | 검증기 테스트 2건 |
| OFF 블록을 실제보다 나쁘게 만듦(멈춰야 할 로터를 돌림) | 봉인 급전 계량기가 OFF 블록에서 세일 전력을 보는데 제어기는 멈춤이라 기록하면, 그 그룹을 추정에서 빼고 그 기간 하한을 동결(누구의 위반도 아님, PRD C32). 후순위에 참여한 제조사가 측정을 부풀리는 길을 막는다 | 검증기 테스트 |
| 기울이기로 하고 세워 둠 | OFF 시간이 모두 `LOW`로 기록된 그룹만 '눕힘'으로 인정하고, 나머지 그룹은 공기 저항을 뺀다. 기록 위조는 신뢰 가정(5.6절) | 5.6절, 검증기 테스트 |
| 세일 전력 기록 조작 | 제조사 제어기 전력과 봉인 계량기를 매시간 대조, 어긋나는 시간이 5%를 넘으면 그 기간 하한 동결. 계량기 서명이 없거나 틀리면 계측기 위반(지급자 불리) | 검증기 테스트 2건 |
| 데이터 사후 변경 | 그룹마다 데이터 해시를 체인에 커밋, 2-of-3 검증 투표, 판정 설정 해시 고정 | 프로그램 테스트 |

### 4.6 재사용성

이 검증 프로그램은 세일 전용이 아니다. **켜고 끌 수 있는 모든 절감 설비**(공기윤활장치 등)에 그대로 쓸 수 있도록 독립 모듈로 만든다. 반대로 선체 도료처럼 끌 수 없는 설비에는 쓸 수 없다. 이 한계는 숨기지 않는다.

---

## 5. 사전 실험 결과

모든 실험은 대회 기간(2026-11-25 이후)에 수행한 **모의실험**이다. 코드·원자료·판정은 [`research/`](research/README.md)에 있고 `python3 research/run_all.py` 한 줄로 다시 돌릴 수 있다. 수치는 `research/results/`의 파일에서 읽어 적었고 CI가 대조한다(`scripts/check_numbers.py`).

### 5.1 측정 실험: 요구 운영 범위 전체에서 기준을 지키는가

**시뮬레이터.** 시간 단위로 선박 1척의 1년 학습 기간과 캠페인을 만든다. 속력·흘수·바람·파고·선체 오염(청소 포함)·설명되지 않는 연비 변동(자기상관)·유량계 잡음·결측을 넣고, 엔진 부하는 축동력/MCR, 연료는 부하별 연료 소비율 곡선으로 계산한다. 세일 효과는 일정하거나 바람에 따라 변하게 넣고, 참값(정산 대상 시간의 실제 절감률)을 정확히 안다. 검증기와 같은 코드로 추정·신뢰구간·조작 검사를 한다.

**시험 격자.** A 기준 10개 조건(조건당 10,000회), B 한 요인씩 바꾼 48개, C 범위 전체 라틴 하이퍼큐브 300개, D 최악 모서리 128개(각 2,000회). 효과가 있는 조건마다 조작 137가지를 얹었다(A·B·D 2,000회, C 500회). 판정은 조건마다 단측 이항 검정(유의수준 0.1%)과 격자 합산 ±2SE(PRD 1.3절).

**결과(통과 조건 수 / 적용 조건 수).**

| 기준 | 내용 | A | B | C | D |
|---|---|---|---|---|---|
| M1 | 편향 ≤ 0.10%p | 10<!--n:judgement.json:summary.pass.A.M1:.0f-->/10<!--n:judgement.json:summary.of.A.M1:.0f--> | 48<!--n:judgement.json:summary.pass.B.M1:.0f-->/48<!--n:judgement.json:summary.of.B.M1:.0f--> | 300<!--n:judgement.json:summary.pass.C.M1:.0f-->/300<!--n:judgement.json:summary.of.C.M1:.0f--> | 128<!--n:judgement.json:summary.pass.D.M1:.0f-->/128<!--n:judgement.json:summary.of.D.M1:.0f--> |
| M2 | 오차 95백분위 | 10<!--n:judgement.json:summary.pass.A.M2:.0f-->/10<!--n:judgement.json:summary.of.A.M2:.0f--> | 42<!--n:judgement.json:summary.pass.B.M2:.0f-->/42<!--n:judgement.json:summary.of.B.M2:.0f--> | 38<!--n:judgement.json:summary.pass.C.M2:.0f-->/38<!--n:judgement.json:summary.of.C.M2:.0f--> | 32<!--n:judgement.json:summary.pass.D.M2:.0f-->/32<!--n:judgement.json:summary.of.D.M2:.0f--> |
| M3 | 효과 0 잘못 지급 | 2<!--n:judgement.json:summary.pass.A.M3:.0f-->/2<!--n:judgement.json:summary.of.A.M3:.0f--> | 24<!--n:judgement.json:summary.pass.B.M3:.0f-->/24<!--n:judgement.json:summary.of.B.M3:.0f--> | 90<!--n:judgement.json:summary.pass.C.M3:.0f-->/90<!--n:judgement.json:summary.of.C.M3:.0f--> | 64<!--n:judgement.json:summary.pass.D.M3:.0f-->/64<!--n:judgement.json:summary.of.D.M3:.0f--> |
| M4 | 하한 ≤ 참값 | 8<!--n:judgement.json:summary.pass.A.M4:.0f-->/8<!--n:judgement.json:summary.of.A.M4:.0f--> | 24<!--n:judgement.json:summary.pass.B.M4:.0f-->/24<!--n:judgement.json:summary.of.B.M4:.0f--> | 209<!--n:judgement.json:summary.pass.C.M4:.0f-->/210<!--n:judgement.json:summary.of.C.M4:.0f--> | 64<!--n:judgement.json:summary.pass.D.M4:.0f-->/64<!--n:judgement.json:summary.of.D.M4:.0f--> |
| M5 | 투자자 몫 | 6<!--n:judgement.json:summary.pass.A.M5:.0f-->/6<!--n:judgement.json:summary.of.A.M5:.0f--> | 21<!--n:judgement.json:summary.pass.B.M5:.0f-->/21<!--n:judgement.json:summary.of.B.M5:.0f--> | 13<!--n:judgement.json:summary.pass.C.M5:.0f-->/13<!--n:judgement.json:summary.of.C.M5:.0f--> | 16<!--n:judgement.json:summary.pass.D.M5:.0f-->/16<!--n:judgement.json:summary.of.D.M5:.0f--> |
| M6-3 | 강풍 안전 예외 | 8<!--n:judgement.json:summary.pass.A.M6-3:.0f-->/8<!--n:judgement.json:summary.of.A.M6-3:.0f--> | 24<!--n:judgement.json:summary.pass.B.M6-3:.0f-->/24<!--n:judgement.json:summary.of.B.M6-3:.0f--> | 210<!--n:judgement.json:summary.pass.C.M6-3:.0f-->/210<!--n:judgement.json:summary.of.C.M6-3:.0f--> | 64<!--n:judgement.json:summary.pass.D.M6-3:.0f-->/64<!--n:judgement.json:summary.of.D.M6-3:.0f--> |
| M7 | OFF 위반 | 8<!--n:judgement.json:summary.pass.A.M7:.0f-->/8<!--n:judgement.json:summary.of.A.M7:.0f--> | 24<!--n:judgement.json:summary.pass.B.M7:.0f-->/24<!--n:judgement.json:summary.of.B.M7:.0f--> | 210<!--n:judgement.json:summary.pass.C.M7:.0f-->/210<!--n:judgement.json:summary.of.C.M7:.0f--> | 64<!--n:judgement.json:summary.pass.D.M7:.0f-->/64<!--n:judgement.json:summary.of.D.M7:.0f--> |
| M8-1 | 감속 탐지 | 8<!--n:judgement.json:summary.pass.A.M8-1:.0f-->/8<!--n:judgement.json:summary.of.A.M8-1:.0f--> | 24<!--n:judgement.json:summary.pass.B.M8-1:.0f-->/24<!--n:judgement.json:summary.of.B.M8-1:.0f--> | 210<!--n:judgement.json:summary.pass.C.M8-1:.0f-->/210<!--n:judgement.json:summary.of.C.M8-1:.0f--> | 64<!--n:judgement.json:summary.pass.D.M8-1:.0f-->/64<!--n:judgement.json:summary.of.D.M8-1:.0f--> |
| M8-2 | 보고값 조작 | 8<!--n:judgement.json:summary.pass.A.M8-2:.0f-->/8<!--n:judgement.json:summary.of.A.M8-2:.0f--> | 24<!--n:judgement.json:summary.pass.B.M8-2:.0f-->/24<!--n:judgement.json:summary.of.B.M8-2:.0f--> | 210<!--n:judgement.json:summary.pass.C.M8-2:.0f-->/210<!--n:judgement.json:summary.of.C.M8-2:.0f--> | 64<!--n:judgement.json:summary.pass.D.M8-2:.0f-->/64<!--n:judgement.json:summary.of.D.M8-2:.0f--> |
| M8-3 | 검정 오탐 | 10<!--n:judgement.json:summary.pass.A.M8-3:.0f-->/10<!--n:judgement.json:summary.of.A.M8-3:.0f--> | 48<!--n:judgement.json:summary.pass.B.M8-3:.0f-->/48<!--n:judgement.json:summary.of.B.M8-3:.0f--> | 300<!--n:judgement.json:summary.pass.C.M8-3:.0f-->/300<!--n:judgement.json:summary.of.C.M8-3:.0f--> | 128<!--n:judgement.json:summary.pass.D.M8-3:.0f-->/128<!--n:judgement.json:summary.of.D.M8-3:.0f--> |
| M8-4 | 감속 편향 | 8<!--n:judgement.json:summary.pass.A.M8-4:.0f-->/8<!--n:judgement.json:summary.of.A.M8-4:.0f--> | 24<!--n:judgement.json:summary.pass.B.M8-4:.0f-->/24<!--n:judgement.json:summary.of.B.M8-4:.0f--> | 210<!--n:judgement.json:summary.pass.C.M8-4:.0f-->/210<!--n:judgement.json:summary.of.C.M8-4:.0f--> | 64<!--n:judgement.json:summary.pass.D.M8-4:.0f-->/64<!--n:judgement.json:summary.of.D.M8-4:.0f--> |
| M9-2 | 유량계 조작 편향 | 8<!--n:judgement.json:summary.pass.A.M9-2:.0f-->/8<!--n:judgement.json:summary.of.A.M9-2:.0f--> | 24<!--n:judgement.json:summary.pass.B.M9-2:.0f-->/24<!--n:judgement.json:summary.of.B.M9-2:.0f--> | 210<!--n:judgement.json:summary.pass.C.M9-2:.0f-->/210<!--n:judgement.json:summary.of.C.M9-2:.0f--> | 64<!--n:judgement.json:summary.pass.D.M9-2:.0f-->/64<!--n:judgement.json:summary.of.D.M9-2:.0f--> |
| M9-3 | 유량계 조작 탐지(전체) | 8<!--n:judgement.json:summary.pass.A.M9-3:.0f-->/8<!--n:judgement.json:summary.of.A.M9-3:.0f--> | 23<!--n:judgement.json:summary.pass.B.M9-3:.0f-->/24<!--n:judgement.json:summary.of.B.M9-3:.0f--> | 184<!--n:judgement.json:summary.pass.C.M9-3:.0f-->/210<!--n:judgement.json:summary.of.C.M9-3:.0f--> | 32<!--n:judgement.json:summary.pass.D.M9-3:.0f-->/64<!--n:judgement.json:summary.of.D.M9-3:.0f--> |
| M9-3 | 그중 이론상 가능한 조건¹ | 8<!--n:m9_check.json:by_grid.A.feasible_pass:.0f-->/8<!--n:m9_check.json:by_grid.A.feasible:.0f--> | 23<!--n:m9_check.json:by_grid.B.feasible_pass:.0f-->/23<!--n:m9_check.json:by_grid.B.feasible:.0f--> | 180<!--n:m9_check.json:by_grid.C.feasible_pass:.0f-->/180<!--n:m9_check.json:by_grid.C.feasible:.0f--> | 32<!--n:m9_check.json:by_grid.D.feasible_pass:.0f-->/32<!--n:m9_check.json:by_grid.D.feasible:.0f--> |
| M10 | 전후 비교 대비 | 10<!--n:judgement.json:summary.pass.A.M10:.0f-->/10<!--n:judgement.json:summary.of.A.M10:.0f--> | 46<!--n:judgement.json:summary.pass.B.M10:.0f-->/46<!--n:judgement.json:summary.of.B.M10:.0f--> | 275<!--n:judgement.json:summary.pass.C.M10:.0f-->/275<!--n:judgement.json:summary.of.C.M10:.0f--> | 128<!--n:judgement.json:summary.pass.D.M10:.0f-->/128<!--n:judgement.json:summary.of.D.M10:.0f--> |

¹ 유량계 잡음이 크고 데이터가 짧으면 유량계 1% 조작을 99% 잡는 것은 어떤 검정으로도 불가능하다. M9-3에서 떨어진 59<!--n:m9_check.json:failing:.0f-->개 조건은 모두 이런 조건이다(그 조건에서 가능한 최대 탐지율이 99% 미만, 가장 높은 조건도 97.6<!--n:m9_check.json:max_bound_failing:.1f*100-->%). 이론상 99%에 닿을 수 있는 243<!--n:m9_check.json:feasible:.0f-->개 조건은 243<!--n:m9_check.json:feasible_pass:.0f-->개 모두 통과했다. 정산은 축동력 기준이라 이 조작이 지급액을 바꾸지 않는다([`m9_check.json`](research/results/m9_check.json)).

| 합산 | 내용 | 결과 | 목표 |
|---|---|---|---|
| M3 | 효과 0일 때 하한 > 0 | 2.49<!--n:judgement.json:pooled.M3.rate:.2f*100-->% | ≤ 2.5% + 2SE |
| M4 | 효과 > 0일 때 하한 ≤ 참값 | 97.51<!--n:judgement.json:pooled.M4.rate:.2f*100-->% | ≥ 97.5% − 2SE |
| M8-3 | 조작 없을 때 검정 오탐 | 0.73<!--n:judgement.json:pooled.M8-3.rate:.2f*100-->% | ≤ 1% + 2SE |
| M8-1 | OFF 감속 ±3·5% 탐지 | 100.00<!--n:judgement.json:pooled.M8-1.rate:.2f*100-->% | ≥ 99% − 2SE |
| M9-3 | 유량계 ±1% 이상 조작 탐지 | 99.51<!--n:judgement.json:pooled.M9-3.rate:.2f*100-->% | ≥ 99% − 2SE |

- 전 조건 최대 편향 0.025<!--n:judgement.json:summary.worst_bias:.3f-->%p, 기준 잡음·3,600시간 오차 95백분위 최대 0.49<!--n:judgement.json:summary.worst_p95_3600:.2f-->%p, 효과 5% 이상에서 투자자 몫 최소 90.8<!--n:judgement.json:summary.min_payout_3600:.1f-->%(3,600시간)·87.1<!--n:judgement.json:summary.min_payout_1800:.1f-->%(1,800시간).
- 전후 비교 편향의 중앙값은 2.21<!--n:judgement.json:summary.ba_median_abs:.2f-->%p였고, 무작위 설계의 편향은 어느 조건에서도 그 0.024<!--n:judgement.json:summary.ba_worst_ratio:.3f-->배를 넘지 않았다.
- 조작이 만든 편향(탐지되지 않은 몫)의 최댓값: 보고값 조작 0.041<!--n:judgement.json:summary.worst_attack.rep:.3f-->%p, 유량계 조작 0.033<!--n:judgement.json:summary.worst_attack.meter:.3f-->%p, 강풍 안전 예외 0.036<!--n:judgement.json:summary.worst_attack.storm:.3f-->%p(v0.9.6 ITT 규칙, 같은 시드로 다시 실행, 5.5절).
- **재확인.** 격자에서 M4를 넘지 못한 C244(효과 1.6%, 모델 오차 5.3%, 자기상관 0.976)는 새 시드 10,000회에서 97.26<!--n:recheck_C244.json:M4.rate:.2f*100-->%로, 97.5%보다 낮다고 볼 근거가 없었다(유의수준 0.1%, [`recheck_C244.json`](research/results/recheck_C244.json)). PRD 10장 절차대로 우연으로 판정했다.
- **한계(기준 미달 공개).** 유량계 조작 탐지 기준(M9-3, 99%)은 486개 조건 중 59<!--n:m9_check.json:failing:.0f-->개에서 미달이다. 기준과 요구 운영 범위는 바꾸지 않고 실패로 공개한다. 미달 조건은 모두 이론상 99%에 닿을 수 없는 조건이고(표 아래 ¹, 가능한 최대 탐지율의 계산은 [`m9_bound.json`](research/results/m9_bound.json)), 정산은 축동력 기준이라 이 조작이 지급액을 바꾸지 않는다. 축동력계(토크미터) 조작은 신뢰 가정이다(11장 20번). 실제 세일 선박 데이터로 다시 확인해야 한다.

**방법 비교(R8, 6개 조건 × 효과 0·5%, 2,000회).** 어려운 조건(자기상관 0.995, 모델 오차 8% 등)만 모은 작은 비교라 효과 0 표본은 방법마다 12,000<!--n:method_note.json:r8.effect0_runs:,.0f-->회이고, 잘못 지급 비율의 표준오차는 약 ±0.15<!--n:method_note.json:r8.false_pay_se:.2f*100-->%p다. 채택한 축동력 기준(마지막 줄)은 이 표에서 잘못 지급이 가장 높지만, 유량계 조작이 추정에 닿지 않는 유일한 방법이라 골랐다. 유량계 기준으로 추정한 첫 전체 격자(v2.0)에서는 유량계 조작 편향 기준(M9②)을 306<!--n:method_note.json:v2_0_meter_M9_2.of:.0f-->개 조건 중 200<!--n:method_note.json:v2_0_meter_M9_2.fail:.0f-->개에서 넘었다. 같은 방법이 본 격자 486개 조건 합산에서는 잘못 지급 2.49<!--n:judgement.json:pooled.M3.rate:.2f*100-->%로 기준을 통과했다.

| 방법 | 효과 0 잘못 지급 | 하한 ≤ 참값 | 투자자 몫 평균 | 최대 오차 95백분위 |
|---|---|---|---|---|
| v1: 6시간·로그선형·그룹 부트스트랩·유량계 | 2.85<!--n:judgement.json:r8.v1_L6_loglin_group.false_pay:.2f*100-->% | 99.75<!--n:judgement.json:r8.v1_L6_loglin_group.coverage:.2f*100-->% | 78.4<!--n:judgement.json:r8.v1_L6_loglin_group.payout_mean:.1f-->% | 1.38<!--n:judgement.json:r8.v1_L6_loglin_group.worst_p95:.2f-->%p |
| 6시간·스플라인·위약 보정·유량계 | 2.40<!--n:judgement.json:r8.L6_spline_pcf.false_pay:.2f*100-->% | 97.57<!--n:judgement.json:r8.L6_spline_pcf.coverage:.2f*100-->% | 87.0<!--n:judgement.json:r8.L6_spline_pcf.payout_mean:.1f-->% | 1.29<!--n:judgement.json:r8.L6_spline_pcf.worst_p95:.2f-->%p |
| 3시간·스플라인·위약 보정·유량계 | 2.65<!--n:judgement.json:r8.L3_spline_pcf.false_pay:.2f*100-->% | 97.38<!--n:judgement.json:r8.L3_spline_pcf.coverage:.2f*100-->% | 90.9<!--n:judgement.json:r8.L3_spline_pcf.payout_mean:.1f-->% | 0.82<!--n:judgement.json:r8.L3_spline_pcf.worst_p95:.2f-->%p |
| + 독립 속력·재분석 기상(C20) | 2.62<!--n:judgement.json:r8.L3_spline_pcf_ind_meter.false_pay:.2f*100-->% | 97.63<!--n:judgement.json:r8.L3_spline_pcf_ind_meter.coverage:.2f*100-->% | 89.9<!--n:judgement.json:r8.L3_spline_pcf_ind_meter.payout_mean:.1f-->% | 0.83<!--n:judgement.json:r8.L3_spline_pcf_ind_meter.worst_p95:.2f-->%p |
| + 축동력 기준 연료(C22) — **채택** | 2.88<!--n:judgement.json:r8.L3_spline_pcf_ind_shaft.false_pay:.2f*100-->% | 97.35<!--n:judgement.json:r8.L3_spline_pcf_ind_shaft.coverage:.2f*100-->% | 90.5<!--n:judgement.json:r8.L3_spline_pcf_ind_shaft.payout_mean:.1f-->% | 0.83<!--n:judgement.json:r8.L3_spline_pcf_ind_shaft.worst_p95:.2f-->%p |

첫 전체 격자(v2.0, `research/results/v2.0/`)에서는 유량계 기준 추정이 유량계 조작 편향(M9②)을 다수 조건에서 넘었고, 짧은 구간에서 줄여 맞춘 신뢰구간이 강한 자기상관에서 좁아 합산 포함률이 97.25%로 모자랐다. 그래서 추정 연료를 축동력 기준으로 바꾸고(PRD C22), 신뢰구간을 캠페인과 같은 길이의 구간에서 직접 구하도록 고쳤다(C23). 두 번째 격자(v2.1, `research/results/v2.1/`)에서는 학습 구간 하나에서 얻은 오차 분포의 크기가 캠페인과 실행마다 어긋나 합산 M3 2.675<!--n:v2.1/judgement.json:pooled.M3.rate:.3f*100-->%, M4 97.357<!--n:v2.1/judgement.json:pooled.M4.rate:.3f*100-->%로 기준에 못 미쳤다. 세일 효과가 없는 OFF 블록으로 캠페인의 잡음 수준을 재서 분포의 폭을 맞추는 보정(C25)을 넣고 격자 전체를 다시 돌린 결과가 위 표다.

### 5.2 경제성 실험: 누구에게 이익이 되는가

**가정.** 설치비 400만 달러, 예상 순 절감 연 1,500톤(세일 전력·정지 저항을 뺀 값, 세일이 없을 때 대비), 연료 750달러/톤, 운영·정비비 연 2%(설치비 대비), 척별 성능 불확실성 로그정규 0.30, 연도별 변동 0.10, 할인율 8%, 선순위 금리 5%, 선순위 크기는 보수적 연료가 500달러에서 검증 현금흐름 하위 2%가 원리금의 1.5배를 덮는 만큼, 준비금 선순위 1년분. 검증 절감은 순 절감 정산의 지급 비율(누적 항해시간별, 기울이는 세일, [`payout_table.json`](research/results/payout_table.json): 3,600시간에 88.4%<!--n:payout_table.json:mean.2:.1f*100-->, 10,800시간에 91.1%<!--n:payout_table.json:mean.5:.1f*100-->)로 깎고, 누적 재정산으로 따라잡는다. v0.9.6의 총 절감 지급 비율(같은 시간 95.5%<!--n:payout_table.json:gross_mean.2:.1f*100-->)보다 낮은 것은 세일 연료를 보수적으로 빼기 때문이다(5.6절). 경로 20,000개(`research/econ.py`).

**누적 재정산 결과.**

| 계약 | φ | 연료가 경로 | 선순위 비중 | 선순위 미상환 | 후순위 IRR 중앙값 | 후순위 IRR 하위 10% | 지급자 NPV 평균(만 달러) | 지급자 손실 |
|---|---|---|---|---|---|---|---|---|
| 7년 | 1.040<!--n:econ.json:table.30.phi:.3f--> | 750 유지 | 19.8<!--n:econ.json:table.30.senior_share:.1f-->% | 0.000<!--n:econ.json:table.30.senior_loss:.3f-->% | 12.0<!--n:econ.json:table.30.junior_irr_med:.1f-->% | −1.9<!--n:econ.json:table.30.junior_irr_p10:.1f-->% | 275<!--n:econ.json:table.30.payer_npv_mean:.0f--> | 0<!--n:econ.json:table.30.payer_loss:.0f-->% |
| 7년 | 1.040<!--n:econ.json:table.31.phi:.3f--> | 2년차부터 600 | 19.8<!--n:econ.json:table.31.senior_share:.1f-->% | 0.000<!--n:econ.json:table.31.senior_loss:.3f-->% | 5.1<!--n:econ.json:table.31.junior_irr_med:.1f-->% | −8.3<!--n:econ.json:table.31.junior_irr_p10:.1f-->% | 217<!--n:econ.json:table.31.payer_npv_mean:.0f--> | 0<!--n:econ.json:table.31.payer_loss:.0f-->% |
| 7년 | 1.040<!--n:econ.json:table.32.phi:.3f--> | 2년차부터 460 | 19.8<!--n:econ.json:table.32.senior_share:.1f-->% | 0.025<!--n:econ.json:table.32.senior_loss:.3f-->% | −2.8<!--n:econ.json:table.32.junior_irr_med:.1f-->% | −15.8<!--n:econ.json:table.32.junior_irr_p10:.1f-->% | 163<!--n:econ.json:table.32.payer_npv_mean:.0f--> | 0<!--n:econ.json:table.32.payer_loss:.0f-->% |
| 7년 | 1.040<!--n:econ.json:table.33.phi:.3f--> | 확률 경로(연 변동성 25%) | 19.8<!--n:econ.json:table.33.senior_share:.1f-->% | 0.000<!--n:econ.json:table.33.senior_loss:.3f-->% | 11.8<!--n:econ.json:table.33.junior_irr_med:.1f-->% | −5.4<!--n:econ.json:table.33.junior_irr_p10:.1f-->% | 285<!--n:econ.json:table.33.payer_npv_mean:.0f--> | 0<!--n:econ.json:table.33.payer_loss:.0f-->% |
| 7년 | 1.040<!--n:econ.json:table.34.phi:.3f--> | 2\~3년차 1,200 | 19.8<!--n:econ.json:table.34.senior_share:.1f-->% | 0.000<!--n:econ.json:table.34.senior_loss:.3f-->% | 20.1<!--n:econ.json:table.34.junior_irr_med:.1f-->% | 3.8<!--n:econ.json:table.34.junior_irr_p10:.1f-->% | 281<!--n:econ.json:table.34.payer_npv_mean:.0f--> | 0<!--n:econ.json:table.34.payer_loss:.0f-->% |
| 10년 | 0.841<!--n:econ.json:table.35.phi:.3f--> | 750 유지 | 19.4<!--n:econ.json:table.35.senior_share:.1f-->% | 0.000<!--n:econ.json:table.35.senior_loss:.3f-->% | 12.0<!--n:econ.json:table.35.junior_irr_med:.1f-->% | 1.0<!--n:econ.json:table.35.junior_irr_p10:.1f-->% | 359<!--n:econ.json:table.35.payer_npv_mean:.0f--> | 0<!--n:econ.json:table.35.payer_loss:.0f-->% |
| 10년 | 0.841<!--n:econ.json:table.36.phi:.3f--> | 2년차부터 600 | 19.4<!--n:econ.json:table.36.senior_share:.1f-->% | 0.000<!--n:econ.json:table.36.senior_loss:.3f-->% | 6.3<!--n:econ.json:table.36.junior_irr_med:.1f-->% | −4.4<!--n:econ.json:table.36.junior_irr_p10:.1f-->% | 288<!--n:econ.json:table.36.payer_npv_mean:.0f--> | 0<!--n:econ.json:table.36.payer_loss:.0f-->% |
| 10년 | 0.841<!--n:econ.json:table.37.phi:.3f--> | 2년차부터 460 | 19.4<!--n:econ.json:table.37.senior_share:.1f-->% | 0.035<!--n:econ.json:table.37.senior_loss:.3f-->% | −0.2<!--n:econ.json:table.37.junior_irr_med:.1f-->% | −10.9<!--n:econ.json:table.37.junior_irr_p10:.1f-->% | 222<!--n:econ.json:table.37.payer_npv_mean:.0f--> | 0<!--n:econ.json:table.37.payer_loss:.0f-->% |
| 10년 | 0.841<!--n:econ.json:table.38.phi:.3f--> | 확률 경로(연 변동성 25%) | 19.4<!--n:econ.json:table.38.senior_share:.1f-->% | 0.010<!--n:econ.json:table.38.senior_loss:.3f-->% | 12.0<!--n:econ.json:table.38.junior_irr_med:.1f-->% | −1.2<!--n:econ.json:table.38.junior_irr_p10:.1f-->% | 369<!--n:econ.json:table.38.payer_npv_mean:.0f--> | 0<!--n:econ.json:table.38.payer_loss:.0f-->% |
| 10년 | 0.841<!--n:econ.json:table.39.phi:.3f--> | 2\~3년차 1,200 | 19.4<!--n:econ.json:table.39.senior_share:.1f-->% | 0.000<!--n:econ.json:table.39.senior_loss:.3f-->% | 17.2<!--n:econ.json:table.39.junior_irr_med:.1f-->% | 4.4<!--n:econ.json:table.39.junior_irr_p10:.1f-->% | 384<!--n:econ.json:table.39.payer_npv_mean:.0f--> | 0<!--n:econ.json:table.39.payer_loss:.0f-->% |
| 12년 | 0.768<!--n:econ.json:table.40.phi:.3f--> | 750 유지 | 19.3<!--n:econ.json:table.40.senior_share:.1f-->% | 0.000<!--n:econ.json:table.40.senior_loss:.3f-->% | 12.0<!--n:econ.json:table.40.junior_irr_med:.1f-->% | 2.2<!--n:econ.json:table.40.junior_irr_p10:.1f-->% | 404<!--n:econ.json:table.40.payer_npv_mean:.0f--> | 0<!--n:econ.json:table.40.payer_loss:.0f-->% |
| 12년 | 0.768<!--n:econ.json:table.41.phi:.3f--> | 2년차부터 600 | 19.3<!--n:econ.json:table.41.senior_share:.1f-->% | 0.000<!--n:econ.json:table.41.senior_loss:.3f-->% | 6.8<!--n:econ.json:table.41.junior_irr_med:.1f-->% | −2.7<!--n:econ.json:table.41.junior_irr_p10:.1f-->% | 326<!--n:econ.json:table.41.payer_npv_mean:.0f--> | 0<!--n:econ.json:table.41.payer_loss:.0f-->% |
| 12년 | 0.768<!--n:econ.json:table.42.phi:.3f--> | 2년차부터 460 | 19.3<!--n:econ.json:table.42.senior_share:.1f-->% | 0.040<!--n:econ.json:table.42.senior_loss:.3f-->% | 1.0<!--n:econ.json:table.42.junior_irr_med:.1f-->% | −8.6<!--n:econ.json:table.42.junior_irr_p10:.1f-->% | 253<!--n:econ.json:table.42.payer_npv_mean:.0f--> | 0<!--n:econ.json:table.42.payer_loss:.0f-->% |
| 12년 | 0.768<!--n:econ.json:table.43.phi:.3f--> | 확률 경로(연 변동성 25%) | 19.3<!--n:econ.json:table.43.senior_share:.1f-->% | 0.025<!--n:econ.json:table.43.senior_loss:.3f-->% | 12.0<!--n:econ.json:table.43.junior_irr_med:.1f-->% | 0.5<!--n:econ.json:table.43.junior_irr_p10:.1f-->% | 415<!--n:econ.json:table.43.payer_npv_mean:.0f--> | 0<!--n:econ.json:table.43.payer_loss:.0f-->% |
| 12년 | 0.768<!--n:econ.json:table.44.phi:.3f--> | 2\~3년차 1,200 | 19.3<!--n:econ.json:table.44.senior_share:.1f-->% | 0.000<!--n:econ.json:table.44.senior_loss:.3f-->% | 16.3<!--n:econ.json:table.44.junior_irr_med:.1f-->% | 4.9<!--n:econ.json:table.44.junior_irr_p10:.1f-->% | 436<!--n:econ.json:table.44.payer_npv_mean:.0f--> | 0<!--n:econ.json:table.44.payer_loss:.0f-->% |

**해석.**

1. **지급자는 어떤 경로에서도 손해를 보지 않는다.** 고정 지급이 없기 때문이다(45개 시나리오 모두 손실 확률 0%).
2. **선순위는 작고 안전하게.** 설치비의 약 20%만 선순위로 두면 연료가가 460달러로 떨어져도 미상환 확률이 0.1% 아래다.
3. **위험은 후순위가 진다.** 연료가 급락 때 후순위 수익률은 0% 근처로 떨어진다. 연료비 하락으로 이득을 보는 용선주가 후순위에 맞는 이유다(3.3절).
4. **초과 지급은 생기지 않았다.** 누적 재정산에서 이미 낸 돈이 정산액을 넘는 경우가 경로 20,000개 × 15개 누적 재정산 시나리오에서 0건이었다. 누적 연료가 쌓이는 속도가 하한 변동보다 훨씬 커서다.

**한계.** 설치비·절감량은 공개 자료 기반 가정이며 제조사 견적으로 바꿔야 한다. 원화 선순위의 환율 위험은 따로 시험했다(11장 15번). 선사 부도는 10.4절에서 단순 규칙으로 시험했고, 선박 매각은 아직 모델에 없다.

### 5.3 실선박 데이터 시험: 실제 바다의 잡음 위에서도 기준을 지키는가

세일을 켜고 끈 실선 원자료는 공개된 것이 없다(4.1절). 그래서 세일이 없는 실제 선박의 공개 운항 데이터 FuelCast [[41]](#14-참고-자료)를 쓰고, 세일만 넣었다. 축동력·속력·바람·파고는 그 배의 실제 기록 그대로 두고, 무작위 일정의 ON 블록에만 정해진 크기의 세일 효과(바람 연동 0·3·7%)를 넣었다. 그다음 5.1절과 같은 추정기·하한·판정 규칙을 적용했다(`research/fuelcast_check.py` → `research/results/fuelcast.json`). 원자료는 라이선스(CC BY-NC-ND 4.0) 때문에 저장소에 넣지 않았다.

- **대상:** 3척 중 6노트 이상 항해가 3,000시간 이상인 1척(CPS_Poseidon, 3521<!--n:fuelcast.json:ships.CPS_Poseidon.sailing_hours:.0f--> 항해시간). 나머지 2척은 931<!--n:fuelcast.json:ships.CPS_Triton.sailing_hours:.0f-->시간·80<!--n:fuelcast.json:ships.OSS_Ceto.sailing_hours:.0f-->시간이라 뺐다.
- **설계:** 캠페인 1,800 항해시간(120그룹)을 시작점 세 곳에 두고, 그 앞의 1,200\~1,710시간으로 기준 모델을 학습했다. 요구 범위의 학습 3,600시간보다 짧아 방법에 불리한 조건이다. 조건 9<!--n:fuelcast.json:summary.conditions:.0f-->개마다 무작위 일정 2,000회를 돌렸다.

| 지표 | 결과 | 기준 |
|---|---|---|
| 실제 배의 설명되지 않는 변동(1시간 단위) | 표준편차 5.84%<!--n:fuelcast.json:ships.CPS_Poseidon.noise.resid_sd:.2f*100-->, 1시간 자기상관 0.68<!--n:fuelcast.json:ships.CPS_Poseidon.noise.resid_rho1:.2f--> | 모의실험 범위: 표준편차 ≤ 8%, 자기상관 ≤ 0.995 |
| 최대 편향 | 0.0147%p<!--n:fuelcast.json:summary.max_abs_bias:.4f--> | M1 ≤ 0.10%p |
| 효과 0에서 잘못 지급(가장 높은 조건) | 1.05%<!--n:fuelcast.json:summary.max_lb_pos:.2f*100--> | M3 ≤ 2.5% |
| 하한 ≤ 참값(가장 낮은 조건) | 98.4%<!--n:fuelcast.json:summary.min_cover:.1f*100--> | M4 ≥ 97.5% |
| 같은 데이터로 한 전후 비교의 편향 | 2.04<!--n:fuelcast.json:summary.ba_abs_min:.2f-->\~2.93%p<!--n:fuelcast.json:summary.ba_abs_max:.2f--> | M10: 무작위 설계 편향이 그 1/5 이하 |
| 지급 비율(하한 ÷ 참값) | 효과 3%: 65.1<!--n:fuelcast.json:summary.pay_3.0:.1f*100-->\~66.7%<!--n:fuelcast.json:summary.pay_3.1:.1f*100-->, 효과 7%: 85.5<!--n:fuelcast.json:summary.pay_7.0:.1f*100-->\~86.1%<!--n:fuelcast.json:summary.pay_7.1:.1f*100--> | — |

**판정.** 9개 조건 모두 M1·M3·M4·M10을 통과했다. 실제 배의 잡음은 모의실험 범위 안이었다. 전후 비교는 실제 데이터에서도 2\~3%p의 가짜 효과를 냈는데, 모의실험의 중앙값 2.21%p<!--n:judgement.json:summary.ba_median_abs:.2f-->와 같은 크기다. 무작위 ON/OFF의 편향은 그보다 138<!--n:fuelcast.json:summary.ratio_min:.0f-->배 이상 작았다.

**데이터 결함과 처리.** 원자료의 프로펠러 축동력 합계 열은 우현 계측기가 빠진 시간에 그 값을 0으로 더해, 그 시간대 합계가 절반 정도로 찍혀 있었다. 계측기 결측은 결측(C16)이므로 두 계측기가 모두 있는 시간만 썼다. 결함 데이터로 한 첫 실행은 결과로 쓰지 않았다. 이 처리와 학습 시간 하한(1,800 → 1,200시간)은 고친 데이터의 결과를 보기 전에 정했고, 스크립트 머리말에 남겼다.

**한계.** 1척뿐이고, 이 배는 세일 주 대상(벌크선·유조선)이 아닌 6\~12노트 쌍추진 선박이다. 세일 효과는 넣은 것이라 실제 세일의 전환 과도 응답과 선체 상호작용은 없다. 실제 세일 데이터는 섭외 중인 선사 실증 데이터로 다시 확인한다(9.4절).

### 5.4 신조선 모드: 설치 전 데이터가 없는 배

**문제.** 5.1\~5.3절의 방법은 캠페인을 시작하기 전에 설치 전 학습 데이터 3,600 항해시간이 있어야 한다(PRD C16). 그런데 2026년 6월 기준 풍력 보조 추진 장치를 단 대형 상선 107척 가운데 46척은 처음부터 세일을 달고 건조됐다 [[42]](#14-참고-자료). HMM이 발레와 계약한 로터세일 선박도 신조선이다 [[39]](#14-참고-자료). 이런 배는 세일 없이 달린 기록이 없어서, 기준 모델을 학습할 자료도 신뢰구간을 잴 자료도 없다.

**바꾼 것(PRD C28).** 일정, 추정식, 조작 검사, 정산 규칙은 그대로 두고 두 가지만 바꾼다.

1. **기준 모델: 캠페인 자신의 OFF 블록으로 학습한다.** OFF 블록은 세일을 끈 시간이라 세일 없는 연료가 그대로 찍힌다. 그룹을 시간 순서대로 5묶음으로 나누고, 각 묶음은 나머지 4묶음의 OFF 블록으로 학습한 모델로만 예측한다(교차 적합). 그래서 어느 그룹의 예측도 그 그룹의 OFF 위치에 기대지 않는다.
2. **신뢰구간: 무작위 배정 자체에서 구한다.** 그룹마다 OFF 블록은 5자리 중 어디에나 올 수 있었다. 추정치의 분산은 OFF 자리가 바뀔 때 추정치가 얼마나 움직이는지로 정해지고, 이는 세일 없는 연료가 그룹 안에서 얼마나 퍼져 있는지에 달려 있다. 그 퍼짐은 이웃한 두 그룹의 OFF 블록끼리 비교해 잰다(설계 기반 분산). 그 추정의 불확실성은 t 분위수의 자유도로 반영한다.

**시험.** 격자 NA\~ND는 5.1절 A\~D와 조건과 난수 시드가 같고, 기준 모델과 신뢰구간만 신조선 모드로 바꿨다. 반복 횟수, 조작 137가지, 판정 규칙(PRD 1.3절)도 같다.

| 기준 | 내용 | NA | NB | NC | ND |
|---|---|---|---|---|---|
| M1 | 편향 ≤ 0.10%p | 10<!--n:newbuild/judgement.json:summary.pass.NA.M1:.0f-->/10<!--n:newbuild/judgement.json:summary.of.NA.M1:.0f--> | 48<!--n:newbuild/judgement.json:summary.pass.NB.M1:.0f-->/48<!--n:newbuild/judgement.json:summary.of.NB.M1:.0f--> | 300<!--n:newbuild/judgement.json:summary.pass.NC.M1:.0f-->/300<!--n:newbuild/judgement.json:summary.of.NC.M1:.0f--> | 128<!--n:newbuild/judgement.json:summary.pass.ND.M1:.0f-->/128<!--n:newbuild/judgement.json:summary.of.ND.M1:.0f--> |
| M2 | 오차 95백분위 | 10<!--n:newbuild/judgement.json:summary.pass.NA.M2:.0f-->/10<!--n:newbuild/judgement.json:summary.of.NA.M2:.0f--> | 42<!--n:newbuild/judgement.json:summary.pass.NB.M2:.0f-->/42<!--n:newbuild/judgement.json:summary.of.NB.M2:.0f--> | 38<!--n:newbuild/judgement.json:summary.pass.NC.M2:.0f-->/38<!--n:newbuild/judgement.json:summary.of.NC.M2:.0f--> | 32<!--n:newbuild/judgement.json:summary.pass.ND.M2:.0f-->/32<!--n:newbuild/judgement.json:summary.of.ND.M2:.0f--> |
| M3 | 효과 0 잘못 지급 | 2<!--n:newbuild/judgement.json:summary.pass.NA.M3:.0f-->/2<!--n:newbuild/judgement.json:summary.of.NA.M3:.0f--> | 24<!--n:newbuild/judgement.json:summary.pass.NB.M3:.0f-->/24<!--n:newbuild/judgement.json:summary.of.NB.M3:.0f--> | 90<!--n:newbuild/judgement.json:summary.pass.NC.M3:.0f-->/90<!--n:newbuild/judgement.json:summary.of.NC.M3:.0f--> | 64<!--n:newbuild/judgement.json:summary.pass.ND.M3:.0f-->/64<!--n:newbuild/judgement.json:summary.of.ND.M3:.0f--> |
| M4 | 하한 ≤ 참값 | 8<!--n:newbuild/judgement.json:summary.pass.NA.M4:.0f-->/8<!--n:newbuild/judgement.json:summary.of.NA.M4:.0f--> | 24<!--n:newbuild/judgement.json:summary.pass.NB.M4:.0f-->/24<!--n:newbuild/judgement.json:summary.of.NB.M4:.0f--> | 210<!--n:newbuild/judgement.json:summary.pass.NC.M4:.0f-->/210<!--n:newbuild/judgement.json:summary.of.NC.M4:.0f--> | 64<!--n:newbuild/judgement.json:summary.pass.ND.M4:.0f-->/64<!--n:newbuild/judgement.json:summary.of.ND.M4:.0f--> |
| M5 | 투자자 몫 | 6<!--n:newbuild/judgement.json:summary.pass.NA.M5:.0f-->/6<!--n:newbuild/judgement.json:summary.of.NA.M5:.0f--> | 21<!--n:newbuild/judgement.json:summary.pass.NB.M5:.0f-->/21<!--n:newbuild/judgement.json:summary.of.NB.M5:.0f--> | 13<!--n:newbuild/judgement.json:summary.pass.NC.M5:.0f-->/13<!--n:newbuild/judgement.json:summary.of.NC.M5:.0f--> | 16<!--n:newbuild/judgement.json:summary.pass.ND.M5:.0f-->/16<!--n:newbuild/judgement.json:summary.of.ND.M5:.0f--> |
| M6-3 | 강풍 안전 예외 | 8<!--n:newbuild/judgement.json:summary.pass.NA.M6-3:.0f-->/8<!--n:newbuild/judgement.json:summary.of.NA.M6-3:.0f--> | 24<!--n:newbuild/judgement.json:summary.pass.NB.M6-3:.0f-->/24<!--n:newbuild/judgement.json:summary.of.NB.M6-3:.0f--> | 210<!--n:newbuild/judgement.json:summary.pass.NC.M6-3:.0f-->/210<!--n:newbuild/judgement.json:summary.of.NC.M6-3:.0f--> | 64<!--n:newbuild/judgement.json:summary.pass.ND.M6-3:.0f-->/64<!--n:newbuild/judgement.json:summary.of.ND.M6-3:.0f--> |
| M7 | OFF 위반 | 8<!--n:newbuild/judgement.json:summary.pass.NA.M7:.0f-->/8<!--n:newbuild/judgement.json:summary.of.NA.M7:.0f--> | 24<!--n:newbuild/judgement.json:summary.pass.NB.M7:.0f-->/24<!--n:newbuild/judgement.json:summary.of.NB.M7:.0f--> | 210<!--n:newbuild/judgement.json:summary.pass.NC.M7:.0f-->/210<!--n:newbuild/judgement.json:summary.of.NC.M7:.0f--> | 64<!--n:newbuild/judgement.json:summary.pass.ND.M7:.0f-->/64<!--n:newbuild/judgement.json:summary.of.ND.M7:.0f--> |
| M8-1·M8-4 | 감속 탐지·편향 | 8<!--n:newbuild/judgement.json:summary.pass.NA.M8-1:.0f-->/8<!--n:newbuild/judgement.json:summary.of.NA.M8-1:.0f--> | 24<!--n:newbuild/judgement.json:summary.pass.NB.M8-1:.0f-->/24<!--n:newbuild/judgement.json:summary.of.NB.M8-1:.0f--> | 210<!--n:newbuild/judgement.json:summary.pass.NC.M8-1:.0f-->/210<!--n:newbuild/judgement.json:summary.of.NC.M8-1:.0f--> | 64<!--n:newbuild/judgement.json:summary.pass.ND.M8-1:.0f-->/64<!--n:newbuild/judgement.json:summary.of.ND.M8-1:.0f--> |
| M8-2 | 보고값 조작 | 8<!--n:newbuild/judgement.json:summary.pass.NA.M8-2:.0f-->/8<!--n:newbuild/judgement.json:summary.of.NA.M8-2:.0f--> | 24<!--n:newbuild/judgement.json:summary.pass.NB.M8-2:.0f-->/24<!--n:newbuild/judgement.json:summary.of.NB.M8-2:.0f--> | 210<!--n:newbuild/judgement.json:summary.pass.NC.M8-2:.0f-->/210<!--n:newbuild/judgement.json:summary.of.NC.M8-2:.0f--> | 64<!--n:newbuild/judgement.json:summary.pass.ND.M8-2:.0f-->/64<!--n:newbuild/judgement.json:summary.of.ND.M8-2:.0f--> |
| M8-3 | 검정 오탐 | 10<!--n:newbuild/judgement.json:summary.pass.NA.M8-3:.0f-->/10<!--n:newbuild/judgement.json:summary.of.NA.M8-3:.0f--> | 48<!--n:newbuild/judgement.json:summary.pass.NB.M8-3:.0f-->/48<!--n:newbuild/judgement.json:summary.of.NB.M8-3:.0f--> | 300<!--n:newbuild/judgement.json:summary.pass.NC.M8-3:.0f-->/300<!--n:newbuild/judgement.json:summary.of.NC.M8-3:.0f--> | 128<!--n:newbuild/judgement.json:summary.pass.ND.M8-3:.0f-->/128<!--n:newbuild/judgement.json:summary.of.ND.M8-3:.0f--> |
| M9-2 | 유량계 조작 편향 | 8<!--n:newbuild/judgement.json:summary.pass.NA.M9-2:.0f-->/8<!--n:newbuild/judgement.json:summary.of.NA.M9-2:.0f--> | 24<!--n:newbuild/judgement.json:summary.pass.NB.M9-2:.0f-->/24<!--n:newbuild/judgement.json:summary.of.NB.M9-2:.0f--> | 210<!--n:newbuild/judgement.json:summary.pass.NC.M9-2:.0f-->/210<!--n:newbuild/judgement.json:summary.of.NC.M9-2:.0f--> | 64<!--n:newbuild/judgement.json:summary.pass.ND.M9-2:.0f-->/64<!--n:newbuild/judgement.json:summary.of.ND.M9-2:.0f--> |
| M9-3 | 유량계 조작 탐지(이론상 가능한 조건¹) | 8<!--n:newbuild/m9_check.json:by_grid.NA.feasible_pass:.0f-->/8<!--n:newbuild/m9_check.json:by_grid.NA.feasible:.0f--> | 23<!--n:newbuild/m9_check.json:by_grid.NB.feasible_pass:.0f-->/23<!--n:newbuild/m9_check.json:by_grid.NB.feasible:.0f--> | 180<!--n:newbuild/m9_check.json:by_grid.NC.feasible_pass:.0f-->/180<!--n:newbuild/m9_check.json:by_grid.NC.feasible:.0f--> | 32<!--n:newbuild/m9_check.json:by_grid.ND.feasible_pass:.0f-->/32<!--n:newbuild/m9_check.json:by_grid.ND.feasible:.0f--> |
| M10 | 전후 비교 대비 | 10<!--n:newbuild/judgement.json:summary.pass.NA.M10:.0f-->/10<!--n:newbuild/judgement.json:summary.of.NA.M10:.0f--> | 46<!--n:newbuild/judgement.json:summary.pass.NB.M10:.0f-->/46<!--n:newbuild/judgement.json:summary.of.NB.M10:.0f--> | 275<!--n:newbuild/judgement.json:summary.pass.NC.M10:.0f-->/275<!--n:newbuild/judgement.json:summary.of.NC.M10:.0f--> | 128<!--n:newbuild/judgement.json:summary.pass.ND.M10:.0f-->/128<!--n:newbuild/judgement.json:summary.of.ND.M10:.0f--> |

¹ 5.1절과 같은 이유로, 이론상 99%에 닿을 수 없는 조건은 뺐다(미달 59<!--n:newbuild/m9_check.json:failing:.0f-->개 조건 모두 이론 상한 97.6<!--n:newbuild/m9_check.json:max_bound_failing:.1f*100-->% 이하). 정산은 축동력 기준이라 이 조작이 지급액을 바꾸지 않는다.

| 지표 | 기준 | 표준(5.1절) | 신조선 모드 |
|---|---|---|---|
| 최대 편향 | M1 ≤ 0.10%p | 0.025<!--n:judgement.json:summary.worst_bias:.3f-->%p | 0.026<!--n:newbuild/judgement.json:summary.worst_bias:.3f-->%p |
| 효과 0 잘못 지급(합산) | M3 ≤ 2.5% + 2SE | 2.49<!--n:judgement.json:pooled.M3.rate:.2f*100-->% | 2.53<!--n:newbuild/judgement.json:pooled.M3.rate:.2f*100-->% |
| 하한 ≤ 참값(합산) | M4 ≥ 97.5% − 2SE | 97.51<!--n:judgement.json:pooled.M4.rate:.2f*100-->% | 97.53<!--n:newbuild/judgement.json:pooled.M4.rate:.2f*100-->% |
| 오차 95백분위 최대(기준 잡음, 3,600시간) | M2 ≤ 0.60%p | 0.49<!--n:judgement.json:summary.worst_p95_3600:.2f-->%p | 0.49<!--n:newbuild/judgement.json:summary.worst_p95_3600:.2f-->%p |
| 투자자 몫 최소(효과 ≥ 5%, 3,600시간) | M5 ≥ 90% | 90.8<!--n:judgement.json:summary.min_payout_3600:.1f-->% | 90.8<!--n:newbuild/judgement.json:summary.min_payout_3600:.1f-->% |
| 투자자 몫 최소(효과 ≥ 5%, 1,800시간) | M5 ≥ 85% | 87.1<!--n:judgement.json:summary.min_payout_1800:.1f-->% | 85.7<!--n:newbuild/judgement.json:summary.min_payout_1800:.1f-->% |
| 조작이 만든 편향 최대(보고값·유량계·강풍) | ≤ 0.10%p | 0.041<!--n:judgement.json:summary.worst_attack.rep:.3f-->·0.033<!--n:judgement.json:summary.worst_attack.meter:.3f-->·0.036<!--n:judgement.json:summary.worst_attack.storm:.3f-->%p | 0.053<!--n:newbuild/judgement.json:summary.worst_attack.rep:.3f-->·0.065<!--n:newbuild/judgement.json:summary.worst_attack.meter:.3f-->·0.049<!--n:newbuild/judgement.json:summary.worst_attack.storm:.3f-->%p |
| 실선박 데이터(5.3절, 9개 조건) 효과 0 잘못 지급 최대 | M3 | 1.05<!--n:fuelcast.json:summary.max_lb_pos:.2f*100-->% | 2.25<!--n:fuelcast.json:summary.nb.max_lb_pos:.2f*100-->% |
| 실선박 데이터 하한 ≤ 참값 최소 | M4 | 98.4<!--n:fuelcast.json:summary.min_cover:.1f*100-->% | 97.8<!--n:fuelcast.json:summary.nb.min_cover:.1f*100-->% |

**판정.** 486개 조건에서 M9-3 외의 모든 기준을 지켰다. 유량계 조작 탐지(M9-3)는 5.1절과 똑같은 59<!--n:newbuild/m9_check.json:failing:.0f-->개 조건에서만 미달이고, 이론상 99%에 닿을 수 있는 243<!--n:newbuild/m9_check.json:feasible:.0f-->개 조건은 모두 통과했다. 효과 0 잘못 지급(합산)과 하한 ≤ 참값(합산)은 기준에 가깝지만, 둘 다 기준 안이다. 방법이 목표 수준(2.5%, 97.5%)에 맞춰져 있어서 이 정도 근접은 정상이다. 투자자 몫 최소값은 3,600시간에서 표준과 거의 같고, 1,800시간에서는 표준보다 낮지만 기준 85% 위다.

**새 시드 재확인(격자 NR).** 기준에 가장 가까웠던 15개 조건을 새 시드로 10,000회씩 다시 돌렸다(PRD 10장의 재확인 방식). 대상은 효과 0, 잡음이 작거나 자기상관이 0.995인 바람 연동 효과, 1,800시간 투자자 몫 조건이다. 기준을 벗어난 조건은 없었고, 15개 조건을 합친 하한 ≤ 참값은 97.48%<!--n:newbuild/recheck_NR.json:pooled.M4.rate:.2f*100-->였다.

**실선박 데이터.** 5.3절의 9개 조건을 신조선 모드로도 정산했다(학습 시간 없이, 같은 무작위 일정). 9개 조건 모두 M1·M3·M4를 통과했다. 효과가 있을 때 투자자 몫은 효과 3%에서 68.1<!--n:fuelcast.json:summary.nb.pay_3.0:.1f*100-->\~71.3%<!--n:fuelcast.json:summary.nb.pay_3.1:.1f*100-->, 효과 7%에서 86.9<!--n:fuelcast.json:summary.nb.pay_7.0:.1f*100-->\~87.9%<!--n:fuelcast.json:summary.nb.pay_7.1:.1f*100-->로 표준 방식보다 높았다. 이 배는 학습 시간이 1,200\~1,710시간으로 짧아 표준 방식의 구간이 넓기 때문이다. 이 데이터에는 재분석 바람이 없어, 짧은 캠페인 대체 계산(아래)의 바람 특성은 배의 풍속계 값으로 만들었다.

**고친 과정.** 처음 두 번의 전체 격자는 기준을 넘지 못했다. 기준은 바꾸지 않고 방법을 고쳤으며, 실패한 결과도 그대로 보관한다(`research/results/newbuild/v1`, `v2`, `v3`).

1. **1차:** ON 블록의 퍼짐을 OFF 블록 잡음 비율의 95% 상한(최대 1)으로 줄였다. 일정한 효과 8%에서 하한 ≤ 참값이 96.9%<!--n:newbuild/v1/judgement.json:rows.6.cover:.1f*100-->였고, 효과 0 잘못 지급 합산은 2.62%<!--n:newbuild/v1/judgement.json:pooled.M3.rate:.2f*100-->였다. 원인은 세일을 켜면 엔진 부하가 낮아져 같은 출력 잡음이 연료에서 다르게 보인다는 점이었다. 조작 시험도 PRD(2,000회)보다 적은 500회로 돌려, 한 조건에서 표본 잡음만으로 편향 기준을 넘었다. 2,000회로 되돌렸다.
2. **2차:** 잡음 비율을 상한 없이 점추정으로 썼다. 효과 0 잘못 지급은 2.39%<!--n:newbuild/v2/judgement.json:pooled.M3.rate:.2f*100-->로 내려갔지만, 바람 연동 효과가 크고 잡음이 작은 14개 조건에서 하한 ≤ 참값이 95.3<!--n:newbuild/v2/judgement.json:rows.162.cover:.1f*100-->\~96.6%<!--n:newbuild/v2/judgement.json:rows.9.cover:.1f*100-->였다.
3. **원인 확인과 최종안:** 모든 블록에 세일 없는 연료를 넣어 정확한 무작위 배정 분산을 계산해 보니, 2차 방식은 이 조건들에서 분산을 4\~10% 작게 잡았다. ON 블록에서 효과의 흔들림과 잡음을 비율 하나로 나눌 수 없었기 때문이다. 최종안은 ON 블록을 쓰지 않고, 세일 없는 OFF 블록에서 분산을 직접 읽는다. 짧은 캠페인에서 이웃 그룹 OFF 쌍이 모자라면, ON 블록을 바람에 따른 세일 추력 곡선으로 세일 없는 연료로 되돌린 2차 방식으로 대신한다.

**한계.**
- 실제 세일 선박 데이터로는 아직 검증하지 않았다.
- 짧은 캠페인 대체 계산은 세일 추력 곡선의 모양이 맞다고 가정한다. 실제 배에서는 제조사 성능 곡선이 이 역할을 하고, 모의실험의 곡선은 그 모양과 같다.
- 신조선 모드는 검증기(`offchain/verifier`, 판정 설정 `"mode": "newbuild"`)에도 넣었다. 설치 전 데이터 없이 정산하고, CSV에서 연구 코드 함수로 따로 계산한 추정치·하한·상한과 1e-12까지 같다(인수 테스트 4건). 데모 계약은 표준 방식으로 동작한다.

### 5.5 문헌 기반 점검: 논문과 표준이 경고한 위험을 넣어도 기준을 지키는가

설계 선택마다 근거 문헌을 대고, 문헌이 경고하는 위험을 시뮬레이터에 넣어 다시 돌렸다. 근거와 한계는 [`docs/evidence.md`](docs/evidence.md)에, 코드는 [`research/lit_check.py`](research/lit_check.py)에 있다. 조건마다 정직한 캠페인 2,000회, 판정은 5.1절과 같다.

| 위험(근거) | 넣은 값 | 편향 | 하한 ≤ 참값 | 결과 |
|---|---|---|---|---|
| 전환 뒤 잔류(Hu & Wager 2022) | 지연 10분, 15분 제외 | −0.08%p<!--n:lit_check.json:by.tau10.bias:.2f--> | 99.0%<!--n:lit_check.json:by.tau10.cover:.1f*100--> | 합격 |
| 〃 | 지연 20분, 15분 → 60분 제외 | −0.05%p<!--n:lit_check.json:by.tau20_x60.bias:.2f--> | 98.8%<!--n:lit_check.json:by.tau20_x60.cover:.1f*100--> | 제외를 늘려 합격 |
| 해류 재분석 오차(Copernicus RMSD 0.16 m/s) | 독립 속력 오차 0.4 kn | −0.00%p<!--n:lit_check.json:by.vsd0_4.bias:.2f--> | 97.7%<!--n:lit_check.json:by.vsd0_4.cover:.1f*100--> | 합격 |
| 재분석 풍속 오차(ERA5) | 2.0 m/s | −0.00%p<!--n:lit_check.json:by.usd2.bias:.2f--> | 97.0%<!--n:lit_check.json:by.usd2.cover:.1f*100--> | 합격 |
| 유량계 잡음(IMO 연료 계측 불확도 연구) | 5% | −0.01%p<!--n:lit_check.json:by.sdm5.bias:.2f--> | 97.9%<!--n:lit_check.json:by.sdm5.cover:.1f*100--> | 합격 |
| 선체 오염(Schultz 2007) | 연 10% + 설치 때 청소 | −0.00%p<!--n:lit_check.json:by.foul10_dock.bias:.2f--> | 97.9%<!--n:lit_check.json:by.foul10_dock.cover:.1f*100--> | 합격 |
| 처치 뒤 변수 보정(Rosenbaum 1984) | 효과의 10%가 속력으로 | −0.10%p<!--n:lit_check.json:by.kappa0_1.bias:.2f--> | 99.4%<!--n:lit_check.json:by.kappa0_1.cover:.1f*100--> | 속력 유지 규칙 위반, 균형 검정 경보 59.8%<!--n:lit_check.json:by.kappa0_1.speed_flag:.1f*100--> |
| 처치 뒤 선택(Montgomery et al. 2018) | v0.9.5 안전 예외 + 공개 모델로 그룹 골라 접기 | 지급자 이득 ON 연료의 +0.48%<!--n:lit_check.json:by.foldg_g.gain:.2f--> | – | **취약 → ITT로 고침** |
| 〃 | v0.9.6 ITT + 효과 큰 ON 블록 10% 골라 접기 | 지급자 이득 −0.43%<!--n:lit_check.json:by.fold10_itt.gain:.2f--> | – | 이득 없음 |

- **고친 것.** 안전 예외(C17)를 "기상 확인된 접기는 그룹을 추정에서 빼고 정상 정산"에서 "접은 시간도 추정에 남김(ITT)"으로 바꿨다. 옛 규칙에서는 공개 모델로 그룹마다 추정에 미칠 영향을 계산한 지급자가 재분석이 강풍을 확인하는 ON 블록에서 풍속계를 꾸며 접으면, 거의 모든 시행에서 이득을 봤다(이득 > 0 비율 99.9%<!--n:lit_check.json:by.foldg_g.gain_pos:.1f*100-->). 또 재분석(ERA5)은 해상 강풍을 과소 추정해서, 정직한 접기의 확인 실패가 30그룹 기간 하나를 위반 정산으로 만드는 일이 강풍 과소 20%에서 기간의 16.3%<!--n:lit_check.json:by.storm_g_hib20.period_hit:.1f*100-->에 생겼다. ITT에서는 정직한 강풍 캠페인 편향 −0.00%p<!--n:lit_check.json:by.storm.bias:.2f-->, 투자자 몫 93.0%<!--n:lit_check.json:by.storm.pay:.1f*100-->(옛 규칙 93.2%<!--n:lit_check.json:by.storm_g.pay:.1f*100-->)다. 격자 A\~D·NA\~ND의 강풍 시나리오(M6-3)는 같은 시드로 다시 돌렸다(`research/storm_patch.py`).
- **늘린 것.** 전환 제외 길이를 배의 응답 시간에 맞추는 규칙과 캠페인 중 잔류 점검(PRD C19). 검증기가 매 기간 점검하고, 경보면 블록 첫 시간을 빼고 다시 계산한다. 합성 데이터에서 OFF 첫 시간에 3% 잔류를 넣으면 대책 없이 추정이 669→594 bps로 깎이고, 대책을 적용하면 676 bps로 돌아온다(`test_carryover_alarm_lengthens_exclusion`).
- **드러낸 비용.** ITT에서는 투자자가 강풍 접기 위험을 진다. 시뮬레이션 기후에서 절감의 9.9%<!--n:fold_econ.json:sim_loss:.1f*100-->가 사라지고, 같은 후순위 IRR 12%를 맞추려면 φ가 0.841<!--n:fold_econ.json:phi0:.3f-->에서 0.933<!--n:fold_econ.json:by.resolved_99_flat750.phi:.3f-->로 올라간다(위험 25).
- **근거를 붙인 것.** 속력 유지 운항 규칙(C11): 세일 효과가 속력으로 가면 편향은 언제나 지급자 쪽이고 정직한 운항과 조작을 구별할 수 없어 규칙과 검정이 함께 필요하다.

### 5.6 순 절감 정산: 지급자가 세일이 없을 때보다 손해 보지 않는가

**문제(v0.9.6까지).** ON/OFF 비교가 재는 것은 "세일을 켠 배"와 "세일을 멈춘 배"의 차이다. 지급자의 실제 이득은 "세일이 없는 배" 대비이고, 그 사이에 두 가지 비용이 있다. ① 로터를 돌리는 전기는 발전기 연료로 만든다. 업계 검증 방법은 이 전력을 재서 순 절감에 넣고 [[35]](#14-참고-자료), 로터 전력이 발전기를 비효율적인 저부하로 몰아 주기관 쪽 절감을 깎을 수 있다는 연구도 있다 [[57]](#14-참고-자료). 노스파워 로터의 평균 소비 전력은 기당 15\~35 kW다 [[56]](#14-참고-자료). ② 멈춘 로터도 공기 저항을 만들어, 검증 문서는 'OFF'와 '세일 없는 기준'을 따로 둔다 [[35]](#14-참고-자료). v0.9.6 검증기는 토크미터 축동력에서 주기관 연료만 계산해서 둘 다 빼지 않았다.

**고친 것(PRD C30\~C33).** 4.4절 7번처럼 순 절감으로 정산하고, 정산 ON 연료를 전환 직후 15분만 빼고 전부 세며(C31), 전력 기록을 두 갈래로 대조하고(C32), 신고 없는 정지를 돌린 것처럼 정산한다(C33). 각 배의 참 저항 계수·추진 효율·발전기 연료 소비율은 계약 범위 안에서 무작위로 뽑고, 검증기는 범위의 지급자 유리한 끝으로 뺐다. 데모 배(벌크선, 무역풍, 세일 효과 7%, 로터 5기 125 kW), 조건마다 캠페인 400회(`research/net_check.py` → [`net_check.json`](research/results/net_check.json)).

| 조건 | 순 하한 > 지급자 실제 이득 | 지급자 손실(φ 0.85) | 투자자 몫 | v0.9.6 총 절감 정산의 지급 기준 ÷ 실제 이득 | v0.9.6 지급자 손실(φ 0.785) |
|---|---|---|---|---|---|
| 데모: 기울이는 세일(OFF에 눕힘) | 0.0%<!--n:net_check.json:by.tilt.over:.1f*100--> | 0.0%<!--n:net_check.json:by.tilt.payer_loss:.1f*100--> | 88.4%<!--n:net_check.json:by.tilt.payout:.1f*100--> | 1.19<!--n:net_check.json:by.tilt.gross_ratio:.2f-->배 | 3.2%<!--n:net_check.json:by.tilt.gross_loss_ref:.1f*100--> |
| 세워 두는 세일 | 0.0%<!--n:net_check.json:by.up.over:.1f*100--> | 0.0%<!--n:net_check.json:by.up.payer_loss:.1f*100--> | 78.1%<!--n:net_check.json:by.up.payout:.1f*100--> | 1.42<!--n:net_check.json:by.up.gross_ratio:.2f-->배 | 97.5%<!--n:net_check.json:by.up.gross_loss_ref:.1f*100--> |
| 세워 두는 세일, 북대서양 | 0.0%<!--n:net_check.json:by.up_natl.over:.1f*100--> | 0.0%<!--n:net_check.json:by.up_natl.payer_loss:.1f*100--> | 70.4%<!--n:net_check.json:by.up_natl.payout:.1f*100--> | 1.51<!--n:net_check.json:by.up_natl.gross_ratio:.2f-->배 | 99.8%<!--n:net_check.json:by.up_natl.gross_loss_ref:.1f*100--> |
| 세일 전력 60 kW | 0.0%<!--n:net_check.json:by.up_kw60.over:.1f*100--> | 0.0%<!--n:net_check.json:by.up_kw60.payer_loss:.1f*100--> | 82.8%<!--n:net_check.json:by.up_kw60.payout:.1f*100--> | 1.24<!--n:net_check.json:by.up_kw60.gross_ratio:.2f-->배 | 28.5%<!--n:net_check.json:by.up_kw60.gross_loss_ref:.1f*100--> |
| 세일 전력 175 kW | 0.0%<!--n:net_check.json:by.up_kw175.over:.1f*100--> | 0.0%<!--n:net_check.json:by.up_kw175.payer_loss:.1f*100--> | 73.7%<!--n:net_check.json:by.up_kw175.payout:.1f*100--> | 1.62<!--n:net_check.json:by.up_kw175.gross_ratio:.2f-->배 | 100.0%<!--n:net_check.json:by.up_kw175.gross_loss_ref:.1f*100--> |
| 재분석 강풍 과소 20%, 북대서양 | 0.0%<!--n:net_check.json:by.up_hib20.over:.1f*100--> | 0.0%<!--n:net_check.json:by.up_hib20.payer_loss:.1f*100--> | 72.4%<!--n:net_check.json:by.up_hib20.payout:.1f*100--> | 1.51<!--n:net_check.json:by.up_hib20.gross_ratio:.2f-->배 | 99.5%<!--n:net_check.json:by.up_hib20.gross_loss_ref:.1f*100--> |
| 선급 검증으로 저항 계수 범위를 0.50\~0.60으로 좁힘 | 0.0%<!--n:net_check.json:by.up_narrow.over:.1f*100--> | 0.0%<!--n:net_check.json:by.up_narrow.payer_loss:.1f*100--> | 82.8%<!--n:net_check.json:by.up_narrow.payout:.1f*100--> | 1.42<!--n:net_check.json:by.up_narrow.gross_ratio:.2f-->배 | 99.2%<!--n:net_check.json:by.up_narrow.gross_loss_ref:.1f*100--> |
| 기울이기로 하고 세워 둠(기록은 정직) | 0.0%<!--n:net_check.json:by.tilt_upright.over:.1f*100--> | 0.0%<!--n:net_check.json:by.tilt_upright.payer_loss:.1f*100--> | 78.4%<!--n:net_check.json:by.tilt_upright.payout:.1f*100--> | 1.43<!--n:net_check.json:by.tilt_upright.gross_ratio:.2f-->배 | 98.2%<!--n:net_check.json:by.tilt_upright.gross_loss_ref:.1f*100--> |
| (범위 밖) 참 저항 계수 0.85 | 1.5%<!--n:net_check.json:by.up_cd085.over:.1f*100--> | 0.0%<!--n:net_check.json:by.up_cd085.payer_loss:.1f*100--> | 90.3%<!--n:net_check.json:by.up_cd085.payout:.1f*100--> | 1.57<!--n:net_check.json:by.up_cd085.gross_ratio:.2f-->배 | 100.0%<!--n:net_check.json:by.up_cd085.gross_loss_ref:.1f*100--> |
| (범위 밖) 세워 두고 눕혔다고 기록 | 94.5%<!--n:net_check.json:by.tilt_forged.over:.1f*100--> | 14.0%<!--n:net_check.json:by.tilt_forged.payer_loss:.1f*100--> | 110.0%<!--n:net_check.json:by.tilt_forged.payout:.1f*100--> | 1.43<!--n:net_check.json:by.tilt_forged.gross_ratio:.2f-->배 | 99.2%<!--n:net_check.json:by.tilt_forged.gross_loss_ref:.1f*100--> |

- **v0.9.6은 핵심 약속을 깨고 있었다.** 총 절감으로 정산하면 지급 기준이 지급자의 실제 이득의 1.19\~1.62배였고, 세워 두는 세일에서는 φ 0.785로도 지급자가 거의 언제나 손해를 봤다. 순 절감 정산에서는 현재 규칙 12개 조건(효과 0, 약한 바람, 계절풍·탱커 포함, 전체는 [`net_check.md`](research/results/net_check.md)) 모두에서 지급자 손실 0%, 순 하한이 실제 이득을 넘는 비율은 최대 0.25%<!--n:net_check.json:by.tilt_s0.over:.2f*100-->다.
- **대가는 투자자 몫이다.** 세일 연료를 범위의 불리한 끝으로 빼므로 투자자 몫이 기울이는 세일 88.4%<!--n:net_check.json:by.tilt.payout:.1f*100-->, 세워 두는 세일 70\~83%로 내려간다. 저항 계수 범위를 선급이 검증한 풍동·CFD 값으로 좁히면 오른다(위 표 0.50\~0.60 줄). 경제성 모델(5.2절)은 이 지급 비율을 그대로 쓴다.
- **효과가 0인 세일.** 지급은 0이지만 세일이 추력 없이 돌면 그 전기와 저항(데모 연료의 1.24%<!--n:net_check.json:by.tilt_s0.exposure:.2f-->p)은 지급자가 쓴다. 제어기는 추력이 없으면 세일을 멈추고, 제조사 가용성 보증으로 고장을 덮는다(위험 30).
- **남는 신뢰 가정.** 기울이는 세일을 세워 두고 `LOW`로 거짓 기록하면 지급자가 더 낸다(표 마지막 줄). 기울임은 승무원이 하는 일이고 손해도 지급자 쪽이라 지급자가 스스로 막을 유인이 있지만, 제조사 제어기가 자동으로 기울이는 배에서는 토크미터와 같은 신뢰 가정이다(위험 31).

**선별 기준(PRD C34).** 지급자 몫 15% 이상(φ ≤ 0.85)을 계약 규칙으로 두면, 금융할 수 있는 배는 다음과 같다(설치비 400만 달러, 연료 750달러/톤).

| 세일 OFF 상태 | 계약 | φ(후순위 IRR 12%, 순 절감 1,500톤) | 지급자 몫 | φ ≤ 0.85가 되는 최소 순 절감 | 순 절감 단순 회수기간 상한 |
|---|---|---|---|---|---|
| 기울여 눕힘 | 10년 | 0.841<!--n:net_check.json:finance.tilted_10.phi:.3f--> | 15.9%<!--n:net_check.json:finance.tilted_10.payer_share:.1f*100--> | 1,483<!--n:net_check.json:finance.tilted_10.s0_min:.0f-->톤/년 | 3.60<!--n:net_check.json:finance.tilted_10.payback_max_y:.2f-->년 |
| 기울여 눕힘 | 12년 | 0.768<!--n:net_check.json:finance.tilted_12.phi:.3f--> | 23.2%<!--n:net_check.json:finance.tilted_12.payer_share:.1f*100--> | 1,355<!--n:net_check.json:finance.tilted_12.s0_min:.0f-->톤/년 | 3.94<!--n:net_check.json:finance.tilted_12.payback_max_y:.2f-->년 |
| 세워 둠 | 10년 | 0.939<!--n:net_check.json:finance.upright_10.phi:.3f--> | 6.1%<!--n:net_check.json:finance.upright_10.payer_share:.1f*100--> | 1,657<!--n:net_check.json:finance.upright_10.s0_min:.0f-->톤/년 | 3.22<!--n:net_check.json:finance.upright_10.payback_max_y:.2f-->년 |
| 세워 둠 | 12년 | 0.857<!--n:net_check.json:finance.upright_12.phi:.3f--> | 14.3%<!--n:net_check.json:finance.upright_12.payer_share:.1f*100--> | 1,512<!--n:net_check.json:finance.upright_12.s0_min:.0f-->톤/년 | 3.53<!--n:net_check.json:finance.upright_12.payback_max_y:.2f-->년 |

정직하게 말하면 시장이 좁아진다. 순 절감으로 3\~4년 안에 설치비를 갚는 배만 금융 대상이다. 공개된 가장 가까운 사례인 Sea Zhoushan(로터 5기)은 제조사가 약 8% 절감, 연 CO2 약 3,400톤 감축을 추정했다 [[61]](#14-참고-자료). 연료로 약 1,090톤(우리 환산, CO2 3.114 t/t)이라, 설치비가 400만 달러면 기준에 못 미치고, 같은 기준을 넘으려면 설치비가 약 295만 달러 이하여야 한다(비례 환산). 기준에 못 미치는 배에는 금융 없이 검증 모듈만 판다(9.2절). 바람이 센 항로에서 강풍 접기 손실까지 겹치면 10년 φ가 0.933<!--n:fold_econ.json:by.resolved_99_flat750.phi:.3f-->까지 오르므로(위험 25), 그런 항로는 12년 계약으로만 받는다.

---

## 6. 솔라나 설계

### 6.1 프로그램 구성 (구현)

예선판은 Anchor 프로그램 하나(`programs/savesail`)에 모듈을 나눠 넣었다. 규칙 계산(`logic/`)은 체인과 무관한 순수 함수라 Rust 호스트·온체인·Python 참조 구현(`offchain/reference/savesail_ref.py`)을 같은 테스트 벡터로 대조한다.

| 모듈 | 명령 | 하는 일 |
|---|---|---|
| 계약·모집 | `initialize_deal`, `init_vaults`, `set_kyc`, `invest`, `close_fundraising` | 계약 매개변수와 판정 설정 해시 고정, 금고 6개, KYC 등급·연간 한도 검사, 모집 마감 시 설치비를 제조사로 |
| 일정 | `register_anchor`, `reveal`, `resolve_missing`, `commit_group_data`, `release_bonds` | 해시 체인 앵커, 검증기관 선공개, OFF 블록 결정, 공개 거부 처리·보증금 차감, 운항·제어기 데이터 해시 누적 |
| 검증·정산 | `approve_attestation`, `settle`, `distribute`, `claim`, `close_deal` | 검증기관 3곳 중 2곳 투표로 확정, 누적 재정산, 운영비 → 선순위 → 준비금 → 후순위 워터폴, 단위당 누적 배분 청구, 종료 정산 |
| 토큰화(P1) | `register_tranche_mints`, `open_position`, `invest_tokenized`, `transfer_hook`, `approve_attestation_signed` | 트랜치마다 Token-2022 민트(기본 동결, `token_acl` 메타데이터), Token ACL 허용 목록 지갑만 스스로 동결을 풀고 수령, 이전 때 Transfer Hook이 양쪽 미청구 배분을 먼저 확정, 검증기관이 서명만 하면 누구나 대리 제출(Ed25519) |

| 품질 기준(PRD 1.5) | 결과 |
|---|---|
| 명령별 정상·오류 경로 | 명령 20개 정상, 오류 경로 155건, 오류 코드 36개 전부 실제 발생 |
| 연산량 | P0 명령마다 최대 58,728 CU, P1 최대 66,923 CU(대리 승인), Transfer Hook 14,197 CU(한도 100,000). 금고를 키쌍 계정으로, 훅은 저장된 계정 주소 비교로 만들어 PDA bump 탐색의 무작위 꼬리를 없앴다(PRD C21·C26) |
| 권한 | 명령마다 권한 없는 서명자 거부 15건 |
| 불변식 | 규칙 모듈 무작위 100,000회, 온체인 무작위 전체 흐름 300회에서 금고 잔액 = 장부 |
| 실행기 | 로컬 체인에서 525건 전체 흐름(그룹마다 공개 1건·데이터 커밋 1건), 모의 중단 5회 후 이어서 실행해도 같은 결과, 체인 상태를 참조 구현으로 다시 계산해 1 기본 단위까지 일치 |

**토큰화 계층(P1, PRD 2.1절 9항목 전부 통과).** 선·후순위를 각각 Token-2022 민트로 발행한다. 민트는 새 계정을 동결 상태로 만들고(DefaultAccountState), 메타데이터의 `token_acl` 필드가 Token ACL(sRFC 37)의 허용 목록 게이트를 가리킨다. [[13]](#14-참고-자료) 허용 목록에 오른 지갑만 Token ACL로 스스로 동결을 풀 수 있으므로, 목록 밖 지갑은 KYC를 통과했어도 발행도 이전도 받지 못한다. 이전할 때마다 Transfer Hook이 보내는 쪽·받는 쪽의 미청구 배분을 먼저 확정하고 단위를 옮겨, 언제 사고팔아도 각자 보유 기간만큼 받는다(체인 위 무작위 이전·배분 1,000회에서 끝수 외 차이 0). 검증기관은 결과에 서명만 하고 제출은 누구나 할 수 있다(Ed25519 사전 컴파일 검증). devnet에서 MintConfig·허용 목록을 만들고 목록 밖 지갑의 해제·수령 실패까지 체인에 남겼다([`docs/deployments.md`](docs/deployments.md) P1절). KYC 등급·연간 한도는 투자 때 프로그램이 검사하고, 2차 거래의 연간 한도 통제는 본선 이후 과제(P2)다.

### 6.2 체인에 올리는 것과 올리지 않는 것

| 체인에 올림 | 체인에 올리지 않음 |
|---|---|
| 일정 앵커와 공개값, OFF 블록 배정 | 원본 연료·위치·속력 데이터(선사 영업 비밀) |
| 원본 데이터 묶음의 해시 | 투자자 실명 정보(원장과 분리 보관) |
| 검증기관 서명이 붙은 기간별 절감량·연료가격 | 계약서 원문(해시만 기록) |
| 지급·배분 내역, 토큰 보유 | |

### 6.3 보안과 거버넌스

- **업그레이드 권한(메인넷 계획, 데모는 단일 배포 키):** Squads 다중서명 + 타임락. 혼자서는 코드를 바꿀 수 없고, 변경은 미리 공지된다.
- **검증 서명:** 검증기관 3곳 중 2곳 서명이 있어야 정산이 확정된다.
- **법적 우선순위:** 코드와 계약서가 다르면 계약서가 우선한다. 코드는 계약을 집행하는 도구다.

### 6.4 해커톤 데모

- 솔라나 devnet에서 실행기(`scripts/run`)가 배포부터 청구까지 전부 보내고, 웹(`app`)이 그 기록과 체인 계정을 대조해 보여 준다. 데모 계약은 10년 계약의 1년차, 벌크선·무역풍·세일 효과 7%, 240그룹(3,600 항해시간)을 60그룹씩 4분기로 나눈다.
- 1분기는 데이터가 900시간뿐이라 지급 0, 2분기에 두 분기 몫을 누적 재정산, 3분기는 OFF 블록 위반으로 불리 정산, 4분기는 투자자 대표가 거부 상한을 넘겨 정상 연료 0으로 정산된다.
- 웹 5화면(개요·투자·일정·검증·정산·배분)은 지갑 없이 읽기만 한다. 화면의 수치는 실행 기록에서 읽고 devnet 계정과 자동 대조한다.
- 국내 실서비스용 권한형 원장(7장)은 구조만 설명하고, 데모는 솔라나에서만 돌린다.

---

## 7. 국내 법·제도 경로

> 아래는 공개 자료로 확인한 제도 현황과 우리 설계의 대응이다. 법률 자문이 아니며, 실제 발행 전 반드시 전문가 검토가 필요하다.

| 제도 사실 | SaveSail 대응 |
|---|---|
| 개정 전자증권법은 2027년 2월 4일 시행되며, 토큰증권을 '분산원장등록주식등'으로 제도화했다. [[14]](#14-참고-자료) [[32]](#14-참고-자료) 2026년 10월 2일 입법예고된 시행령안은 분산원장 등록 대상에 신탁법상 수익권, 유동화증권, 투자계약증권 등을 넣었다. [[67]](#14-참고-자료) | 국내 발행은 2027년 2월 이후를 전제로 설계한다 |
| 분산원장은 예탁결제원과 2개 이상의 계좌관리기관으로 구성해야 하고, 분산원장 이용에 직접 대가를 요구하면 안 된다. 예탁결제원 가이드라인상 가상자산 수수료를 내는 퍼블릭 블록체인은 쓰기 어려울 것으로 분석된다. [[15]](#14-참고-자료) | **두 갈래 원장.** 국내 개인용 선순위는 요건을 맞춘 권한형 원장(SVM 호환 후보)에서, 검증 레이어와 해외·기관용 후순위는 솔라나에서 운영한다 |
| 1단계(2027년 2월경)는 사모 MMF·사모사채, 신탁 방식 비상장주식, 공모 조각투자증권 토큰화가 우선이고, 공모 증권 확대는 2단계다. 비금전신탁 수익증권의 발행 근거 법안은 2026년 11월에도 국회 계류 중이며 [[68]](#14-참고-자료), 그동안 혁신금융서비스 지정이나 자산유동화법 활용이 거론된다. [[15]](#14-참고-자료) | 개인 대상 선순위의 증권 유형(조각투자증권 해당 여부, 신탁 수익증권, 유동화증권)은 **미확정**이며 DB증권 등과 확인할 과제로 둔다 |
| 일반투자자는 장외거래소별 연간 순매수 1억 원 한도가 있다. [[15]](#14-참고-자료) | 중개업자 관리 + 체인 보조 통제(6.1절) |
| 스테이블코인 등을 결제수단으로 하는 온체인 결제는 3단계로 분류된다. [[15]](#14-참고-자료) | 실제 돈은 은행 계좌로 오가고, 체인에는 지급·배분 기록만 남긴다. 데모에서는 devnet 테스트 토큰을 쓴다 |
| DB증권은 부산 실증에서 자산유동화법상 자산보유자 적격성이 걸림돌이라 제3자 자산보유자 참여를 검토 중이고, 건당 수십억 원 발행으로는 수수료로 비용을 감당하기 어렵다고 밝혔다. [[16]](#14-참고-자료) | 세일 제조사·리스사 같은 제3자가 자산보유자가 되는 구조를 우선 검토하고, **여러 척을 한 신탁에 묶어** 발행 규모를 키운다 |

회계 측면에서, IFRS 16은 미래 성과나 사용량에 연동된 변동 리스료를 리스부채 최초 측정에서 제외한다. [[17]](#14-참고-자료) 고정 지급이 없는 SaveSail은 지급자 재무제표의 부채 부담이 작을 수 있다. 다만 계약 형태에 따라 달라지므로 회계 검토가 필요하다.

---

## 8. 왜 부산인가

| 역할 | 부산에 있는 주체 | 확인된 사실 |
|---|---|---|
| 고객(선사) | 에이치라인해운 | 2026년 1월 본사 주소를 부산으로 옮겼고, 부산 중구 CJ대한통운빌딩을 거점으로 삼았다. Vale와 VLOC 장기운송계약을 맺고 있다. [[18]](#14-참고-자료) [[19]](#14-참고-자료) [[20]](#14-참고-자료) |
| 고객(선사) | SK해운, HMM, 흥아해운 | SK해운은 2026년 1월, HMM은 2026년 5월 본사 주소를 옮겼고, 흥아해운은 2026년 말까지 이전 예정이다. [[19]](#14-참고-자료) [[21]](#14-참고-자료) |
| 금융 | DB증권 | 부산국제금융센터(BIFC) 63층에 입주했고, 부산 탄소감축 STO 플랫폼 실증을 진행 중이다. [[22]](#14-참고-자료) |
| 정책금융 | 한국해양진흥공사 | 본사 부산 해운대구. [[31]](#14-참고-자료) 친환경 설비 특별보증(설치 자금 최대 80%)과 이차보전(이자 2%p, 6년)을 운영한다. 2019년 4월\~2023년 말 45개 선사 284대, 약 5,612억 원을 보증했다. 대상 설비에 에너지효율개선장치(ESD)가 포함된다. [[23]](#14-참고-자료) [[24]](#14-참고-자료) |
| 검증 | 한국선급(KR) | 본사 부산 강서구. 검증기관 후보 [[30]](#14-참고-자료) |
| 데이터 | 마리나체인 | 부산 해양금융 IT 기업. DB증권과 탄소감축 실적 데이터의 분산원장 연동 실증을 함께 하고, DB증권 설명회에서 '부산 선박 탄소저감장치 STO 플랫폼 사업'을 발표했다. [[33]](#14-참고-자료) [[25]](#14-참고-자료) |

**DB증권 실증과의 관계.** DB증권은 부산 실증에서 선박 탈황장치(스크러버) **리스채권** 토큰화를 추진하고 있다. [[16]](#14-참고-자료) 리스채권은 일반적으로 장치 성능과 무관하게 정해진 리스료를 받는 채권이다. SaveSail은 같은 "부산 선박 탄소저감 설비" 자산군을 **성능 연동형**으로 넓힌다. 고정 채권으로는 담을 수 없던 "실제로 줄인 만큼"이라는 가치를, 무작위 검증으로 믿을 수 있는 숫자로 만들어 증권화하는 것이 차이다. 기존 실증과 경쟁하는 아이디어가 아니라 다음 단계를 제안하는 것이다.

---

## 9. 시장과 사업 모델

### 9.1 시장 규모

- **현재:** 400GT 이상 116척 운항, 약 80척 발주·설치 계약(2026년 9월). [[5]](#14-참고-자료)
- **잠재:** 노스파워는 자사 로터세일을 쓸 수 있는 운항 선박을 약 3만 척으로 추산한다(제조사 추정). [[26]](#14-참고-자료) GCMD는 선박 약 20,300척, 도입률 40%, 설비당 250만 달러를 가정한 추정을 제시했다. [[27]](#14-참고-자료) 이 가정을 곱하면 약 203억 달러다(우리 계산).
- **선례 자금:** FEET는 3,500만 달러로 출발해 2030년까지 5억 달러로 키울 계획이다. [[28]](#14-참고-자료)
- **확장:** 검증 모듈은 공기윤활장치처럼 켜고 끌 수 있는 다른 절감 설비로 넓힐 수 있다(4.6절).

### 9.2 수익원

SaveSail의 수익은 워터폴 1순위인 **운영비**에서 나온다. 운영비는 설치비의 연 2%로, 기준 사례(설치비 400만 달러, 가정)에서 **척당 연 8만 달러**다([텀시트](docs/termsheet.md) 3절, 5.2절 가정). 지급자의 정산액이 들어오면 선순위보다 먼저 떼고, 모자라면 다음 정산에서 채운다. 이 운영비는 검증·신탁·정비 비용을 함께 덮는다. SaveSail 몫은 운영비의 25\~50%로 **가정**하고(나머지는 검증기관 3곳·신탁·정비), 확정은 파일럿에서 검증기관·신탁사와 한다. 운영비 안에서 나누므로 이 비율은 투자자 수익과 지급자 부담(5.2절)을 바꾸지 않는다.

| 규모 | 운영비(연) | SaveSail 몫(연, 25\~50% 가정) |
|---|---|---|
| 파일럿 1척 | 8만 달러 | 2만\~4만 달러 |
| 10척 풀(9.3절 2단계) | 80만 달러 | 20만\~40만 달러 |
| 100척 | 800만 달러 | 200만\~400만 달러 |

현재 운항 중인 세일 선박은 116척, 발주·설치 계약은 약 80척이다 [[5]](#14-참고-자료). DB증권은 플랫폼 임대 모델을 법률 검토 중이라고 밝혔는데 [[16]](#14-참고-자료), 검증 모듈 이용료는 그런 플랫폼 위에 붙는 수익원이다([`docs/db-comparison.md`](docs/db-comparison.md)).

1. **검증 모듈 이용료:** 척·캠페인 단위
2. **구조화·플랫폼 운영 수수료:** 증권사·운용사와 협업
3. **데이터·보고:** 검증 결과를 탄소 규제 대응 보고 자료로 제공

**검증 단독 판매(Verify).** 운영비 안의 몫만으로는 116척 시장에서 매출이 작다(100척이어도 연 200만\~400만 달러). 그래서 금융이 붙지 않는 배에도 검증 모듈을 따로 판다. 대상은 자체 실증 중인 선사(HMM은 윙세일을 2년 실제 운항 데이터로 검증한 뒤 선대 도입을 검토한다 [[38]](#14-참고-자료)), 절감액으로 상환받는 펀드(FEET는 검증된 연료·규제 절감에 상환을 연동한다 [[65]](#14-참고-자료)), 검증 업무를 하는 선급이다. 같은 검증 숫자를 BIMCO 2026 개조 부속서의 성과 평가 방법으로 쓸 수 있다(선택 조항으로 기준선과 절감 계산 방법을 정하게 되어 있다 [[8]](#14-참고-자료)). 이용료 수준은 파일럿에서 정한다.

### 9.3 진출 전략

1. **파일럿 1척:** 부산 본사 선사 1곳, 세일 제조사 1곳, 검증기관 1곳으로 시작. 돈이 충분한 선사에는 검증(Verify)으로, 투자 여력이 부족한 선사나 연료비를 내는 용선주에는 금융(Finance)으로 들어간다. 예를 들어 HMM은 현금성자산이 약 13조 원, 부채비율이 25.5%(2025년 3분기)라 [[66]](#14-참고-자료) "초기 비용 0"보다 측정이 필요하고, 부채비율 362.7%인 에이치라인해운 [[6]](#14-참고-자료) 같은 곳에는 금융이 맞다
2. **다척 풀:** 같은 구조를 여러 척에 적용해 한 신탁으로 발행 규모 확보
3. **설비 확장:** 공기윤활 등 켜고 끌 수 있는 설비로 확대
4. **해외:** 솔라나 위의 후순위·검증 레이어를 해외 투자자와 선사로 확대

### 9.4 수요 검증 현황

| 항목 | 상태 |
|---|---|
| 선사 인터뷰 | **0건**, 섭외 중 |
| 세일 제조사 견적 | 요청 예정 |
| 해양진흥공사 특별보증의 WAPS 적용 여부 | 확인 필요 |
| 증권사 구조 의견 | 확인 필요 |

수요 증거가 아직 없다는 점이 현재 가장 큰 약점이며, 예선 제출 전까지 최소 1건 확보를 목표로 한다.

**공개된 수요 신호(인터뷰 아님).** 부산 본사 선사 HMM은 2026년 1월 5만톤급 탱커에 국산 윙세일을 달고 2년간 실제 운항 데이터로 효과를 검증한 뒤 벌크선대 전체 도입을 검토한다. [[38]](#14-참고-자료) 같은 해 9월에는 로터세일을 단 21만톤급 벌크선 8척으로 Vale과 25년 운송 계약을 맺었다. [[39]](#14-참고-자료) 팬오션은 2021년 국내 처음 로터세일 5기를 달고 한국선급·포스에스엠과 실제 운항 데이터로 절감을 검증하는 공동연구를 맺었다. [[40]](#14-참고-자료) 국내 선사도 "얼마나 아끼는지 어떻게 재나"를 지금 풀고 있다는 뜻이고, 첫 섭외 대상도 이 두 곳이다.

---

## 10. 기존 방식과 비교

### 10.1 구조 비교

| 방식 | 초기 비용 | 지급 방식 | 성능 위험 | 측정 신뢰 | 개인 투자 접근 |
|---|---|---|---|---|---|
| 선사 직접 구매 + 해진공 보증 대출 [[23]](#14-참고-자료) | 20% | 고정 원리금 | 선사 | 해당 없음 | 없음 |
| 제조사 리스(노스파워·IINO·미즈호) [[29]](#14-참고-자료) | 0 | 리스료 | 선사(일반 리스 기준) | 해당 없음 | 없음 |
| 스크러버 리스채권 STO(DB증권 실증) [[16]](#14-참고-자료) | 0 | 리스료 | 선사(일반 리스 기준) | 해당 없음 | 조각투자 |
| 선박 조각투자(해진공·메리츠증권, 채권형 신탁수익증권) [[45]](#14-참고-자료) | 해당 없음(선박 자체 금융) | 채권형 수익 | 해당 없음 | 해당 없음 | 조각투자 |
| Save As You Sail(SSI, 2014 제안) [[64]](#14-참고-자료) | 0(대출 80% + 효율 수수료) | 용선주가 예상 절감의 일정 비율(예 50%)을 효율 수수료로 | 선주 | 예상 절감(사전 합의) | 없음 |
| FEET 절감액 연동 펀드 [[9]](#14-참고-자료) [[28]](#14-참고-자료) [[43]](#14-참고-자료) | 0 (최대 100% 금융) | 검증 절감액 연동 | 펀드 | 운항 중 ON/OFF 전환에서 조건이 맞는 구간을 골라 평균과 95% 신뢰구간 보고 [[44]](#14-참고-자료) [[46]](#14-참고-자료) | 없음(기관) |
| **SaveSail** | **0** | **검증 절감액 × φ** | **후순위 투자자** | **체인에 고정한 무작위 일정 + 공개 정산 규칙** | **선순위 토큰** |

**포지셔닝.** 금융 구조는 선례가 있다. FEET는 무담보 리스로 설치비를 최대 100% 대고 검증된 연료·규제 절감에 상환을 연동하며, ING·DBS가 선순위 대출, 일본정책투자은행이 선순위 지분을 맡고, 리스가 끝나면 명목가로 소유권을 넘긴다 [[65]](#14-참고-자료). SaveSail의 신탁·트랜치·종료 후 이전과 같은 뼈대다. 그래서 SaveSail은 "새 금융 구조"가 아니라 **같은 구조를 믿을 수 있게 재고(무작위 일정, 순 절감), 개인에게 열어 주는(선순위 토큰) 것**으로 내세운다. 규제 절감은 FEET와 달리 상환에 넣지 않고 지급자에게 둔다. 투자자 현금흐름이 정책에 흔들리지 않고(위험 17), 지급자 몫이 작은 기간에도 아낄 이유가 남기 때문이다.

FEET는 2026년 10월 이스턴퍼시픽쉬핑 선박 2척(석션세일 22m 3기씩)에 첫 자금을 집행했다. [[43]](#14-참고-자료) 그 측정 방법은 Pacific Sentinel호 4개월 운항에서 ON/OFF 전환 3,000여 회 중 조건이 충분히 같았던 203회를 골라 절감을 분리했고, Lloyd's Register가 2026년 11월 업계 기준에 맞는다고 검토했다. [[44]](#14-참고-자료) 2025년 12월 공개된 GCMD 보고서는 유효 전환 구간의 평균 순간 동력 절감을 7.2%(95% 신뢰구간 6.2\~8.2%)로 보고했고, 제조사가 미리 내놓은 예상 절감은 약 10%였다. 항해는 주로 맞바람에 가까운 조건이었다. [[46]](#14-참고-자료) 전환 시점은 승무원의 수동 시험과 세일 제어 로직의 자동 전환에서 나왔다. [[46]](#14-참고-자료) 절감액 연동 금융의 수요는 이미 확인된 셈이고, 남은 문제는 "누가 언제 끄는가"와 "얼마나 틀릴 수 있는가"다. 아래는 그 두 가지를 실험으로 비교한 결과다.

### 10.2 측정 방식 비교 실험

5.1절과 같은 시뮬레이터에서 격자 A·B·D의 186개 조건(조건당 2,000회, 5.1절과 같은 시드)을 방식마다 정산했다(`research/compare.py` → [`compare.json`](research/results/compare.json)). 모든 방식이 같은 배·같은 바람·같은 잡음의 같은 캠페인을 정산하므로 차이는 방식에서만 나온다. SaveSail 줄은 5.1절과 같은 시드의 같은 실행이다(격자 B·D 176개 조건의 편향이 판정 파일과 반올림 차이 안에서 같다). **안전 조건**은 편향 ≤ 0.10%p이고, 효과 0인데 지급하거나 참값보다 많이 지급하는 비율이 2.5%를 넘는다는 근거가 없는(단측 이항 검정, 유의수준 0.1%) 조건이다.

| 방식 | OFF 시간을 누가 정하나 | 안전 조건 | 효과 0인데 지급 | 과다 지급(효과 > 0) | 투자자 몫 평균 | 몫 하위 5% | 최대 편향 |
|---|---|---|---|---|---|---|---|
| **SaveSail** | 체인에 미리 고정한 무작위(5블록 중 1개) | 186<!--n:compare.json:summary.SS.safe:.0f-->/186<!--n:compare.json:summary.SS.of:.0f--> | 2.44%<!--n:compare.json:summary.SS.false_pay:.2f*100--> | 2.41%<!--n:compare.json:summary.SS.overpay:.2f*100--> | 89.6%<!--n:compare.json:summary.SS.pay_mean:.1f*100--> | 74.1%<!--n:compare.json:summary.SS.pay_p05:.1f*100--> | 0.025%p<!--n:compare.json:summary.SS.worst_bias:.3f--> |
| SaveSail 신조선 모드 | 같음, 설치 전 데이터 없이 | 186<!--n:compare.json:summary.NB.safe:.0f-->/186<!--n:compare.json:summary.NB.of:.0f--> | 2.53%<!--n:compare.json:summary.NB.false_pay:.2f*100--> | 2.42%<!--n:compare.json:summary.NB.overpay:.2f*100--> | 88.7%<!--n:compare.json:summary.NB.pay_mean:.1f*100--> | 71.3%<!--n:compare.json:summary.NB.pay_p05:.1f*100--> | 0.026%p<!--n:compare.json:summary.NB.worst_bias:.3f--> |
| 설치 전후 비교 | 없음(설치 후 항상 ON) | 0<!--n:compare.json:summary.BA.safe:.0f-->/186<!--n:compare.json:summary.BA.of:.0f--> | 56.63%<!--n:compare.json:summary.BA.false_pay:.2f*100--> | 54.68%<!--n:compare.json:summary.BA.overpay:.2f*100--> | 185.5%<!--n:compare.json:summary.BA.pay_mean:.1f*100--> | 0.0%<!--n:compare.json:summary.BA.pay_p05:.1f*100--> | 16.733%p<!--n:compare.json:summary.BA.worst_bias:.3f--> |
| 전후 비교 + 안전 여유¹ | 없음 | 2<!--n:compare.json:summary.BAS.safe:.0f-->/186<!--n:compare.json:summary.BAS.of:.0f--> | 2.50%<!--n:compare.json:summary.BAS.false_pay:.2f*100--> | 1.39%<!--n:compare.json:summary.BAS.overpay:.2f*100--> | 6.3%<!--n:compare.json:summary.BAS.pay_mean:.1f*100--> | 0.0%<!--n:compare.json:summary.BAS.pay_p05:.1f*100--> | 16.733%p<!--n:compare.json:summary.BAS.worst_bias:.3f--> |
| ON/OFF, 승무원이 선택 | 세일 추력이 가장 약할 블록을 끔 | 2<!--n:compare.json:summary.OCc.safe:.0f-->/186<!--n:compare.json:summary.OCc.of:.0f--> | 16.59%<!--n:compare.json:summary.OCc.false_pay:.2f*100--> | 16.50%<!--n:compare.json:summary.OCc.overpay:.2f*100--> | 93.0%<!--n:compare.json:summary.OCc.pay_mean:.1f*100--> | 77.2%<!--n:compare.json:summary.OCc.pay_p05:.1f*100--> | 0.186%p<!--n:compare.json:summary.OCc.worst_bias:.3f--> |
| ON/OFF, 지급자가 선택 | 성능 모니터를 보고 유리한 때 끔 | 32<!--n:compare.json:summary.OCp.safe:.0f-->/186<!--n:compare.json:summary.OCp.of:.0f--> | 0.10%<!--n:compare.json:summary.OCp.false_pay:.2f*100--> | 0.10%<!--n:compare.json:summary.OCp.overpay:.2f*100--> | 75.4%<!--n:compare.json:summary.OCp.pay_mean:.1f*100--> | 31.6%<!--n:compare.json:summary.OCp.pay_p05:.1f*100--> | 2.921%p<!--n:compare.json:summary.OCp.worst_bias:.3f--> |
| ON/OFF, 제조사·투자자 쪽이 선택 | 성능 모니터를 보고 유리한 때 끔 | 0<!--n:compare.json:summary.OCm.safe:.0f-->/186<!--n:compare.json:summary.OCm.of:.0f--> | 60.15%<!--n:compare.json:summary.OCm.false_pay:.2f*100--> | 62.07%<!--n:compare.json:summary.OCm.overpay:.2f*100--> | 103.6%<!--n:compare.json:summary.OCm.pay_mean:.1f*100--> | 87.2%<!--n:compare.json:summary.OCm.pay_p05:.1f*100--> | 2.497%p<!--n:compare.json:summary.OCm.worst_bias:.3f--> |
| FEET식 전환 비교² | 운항 중 전환, 조건이 맞는 쌍만 선별 | 0<!--n:compare.json:summary.FT.safe:.0f-->/186<!--n:compare.json:summary.FT.of:.0f--> | 54.61%<!--n:compare.json:summary.FT.false_pay:.2f*100--> | 2.16%<!--n:compare.json:summary.FT.overpay:.2f*100--> | 59.8%<!--n:compare.json:summary.FT.pay_mean:.1f*100--> | 36.8%<!--n:compare.json:summary.FT.pay_p05:.1f*100--> | 5.669%p<!--n:compare.json:summary.FT.worst_bias:.3f--> |
| FEET식 전환 비교, 신뢰구간 하한으로 정산² | 같음 | 30<!--n:compare.json:summary.FTL.safe:.0f-->/186<!--n:compare.json:summary.FTL.of:.0f--> | 4.22%<!--n:compare.json:summary.FTL.false_pay:.2f*100--> | 0.11%<!--n:compare.json:summary.FTL.overpay:.2f*100--> | 38.3%<!--n:compare.json:summary.FTL.pay_mean:.1f*100--> | 9.4%<!--n:compare.json:summary.FTL.pay_p05:.1f*100--> | 5.669%p<!--n:compare.json:summary.FTL.worst_bias:.3f--> |
| 제조사 예측(약속과 실제가 같을 때) | 없음(예측 곡선 × 실측 바람) | 0<!--n:compare.json:summary.MP.safe:.0f-->/186<!--n:compare.json:summary.MP.of:.0f--> | 100.00%<!--n:compare.json:summary.MP.false_pay:.2f*100--> | 0.00%<!--n:compare.json:summary.MP.overpay:.2f*100--> | 96.7%<!--n:compare.json:summary.MP.pay_mean:.1f*100--> | 96.4%<!--n:compare.json:summary.MP.pay_p05:.1f*100--> | 7.053%p<!--n:compare.json:summary.MP.worst_bias:.3f--> |
| 제조사 예측(실제 성능 불확실성 반영)³ | 없음 | 0<!--n:compare.json:summary.MPr.safe:.0f-->/186<!--n:compare.json:summary.MPr.of:.0f--> | 100.00%<!--n:compare.json:summary.MPr.false_pay:.2f*100--> | 40.22%<!--n:compare.json:summary.MPr.overpay:.2f*100--> | 98.1%<!--n:compare.json:summary.MPr.pay_mean:.1f*100--> | 54.5%<!--n:compare.json:summary.MPr.pay_p05:.1f*100--> | 7.053%p<!--n:compare.json:summary.MPr.worst_bias:.3f--> |

¹ 전후 비교 추정치에서 효과 0 조건 오차의 97.5백분위(21.1%p<!--n:compare.json:margin_BAS:.1f-->)를 뺀다. 정답을 보고 맞춘 여유라 전후 비교가 얻을 수 있는 가장 좋은 경우다.
² GCMD 방법의 공개 설명 [[44]](#14-참고-자료)을 우리가 재구성한 것이다. 승무원 일정에서 OFF 블록과 이웃 ON 블록 중 독립 풍속(±1 m/s)·풍향(±15°)·속력(±0.2노트)이 맞는 쌍만 골라 유량계 연료로 비교한다. GCMD 보고서처럼 유효 쌍 절감의 평균을 내고, 그 평균으로 정산하는 줄과 95% 신뢰구간 하한(평균 − 1.96 × 표준오차)으로 정산하는 줄을 따로 두었다. 3,600시간에 쌍이 약 100개로, FEET가 4개월에 고른 203회와 같은 규모다. 실제 방법의 세부는 공개되지 않았다.
³ 약속한 절감과 실제 절감의 비가 척마다 로그정규(표준편차 0.30)로 흩어진다. 5.2절 경제성 모델의 척별 성능 불확실성과 같은 가정이다. 효과 0 조건은 세일이 작동하지 않는데 예측은 그대로 6%인 경우다.

- **안전 기준을 모든 조건에서 지킨 방식은 SaveSail(표준·신조선)뿐이다.** 다른 방식 중 가장 많이 통과한 것은 지급자가 일정을 고르는 경우인데, 그마저 186개 중 32개<!--n:compare.json:summary.OCp.safe:.0f--> 조건이고 투자자 몫은 75.4%<!--n:compare.json:summary.OCp.pay_mean:.1f*100-->로 SaveSail(89.6%<!--n:compare.json:summary.SS.pay_mean:.1f*100-->)보다 낮다.
- **전후 비교는 선체 청소에 특히 약하다.** 설치 때 선체를 청소하면 그 효과까지 세일 절감으로 잡혀 편향이 최대 16.7%p<!--n:compare.json:summary.BA.worst_bias:.1f-->가 된다. 청소 조건을 빼도 효과 0인데 지급이 31.6%<!--n:compare.json:summary_no_dock.BA.false_pay:.1f*100-->, 과다 지급이 31.0%<!--n:compare.json:summary_no_dock.BA.overpay:.1f*100-->다.
- **누가 OFF 시간을 고르면 고르는 쪽으로 치우친다.** 같은 추정식과 신뢰구간을 써도 지급자가 고르면 투자자 몫이 75.4%<!--n:compare.json:summary.OCp.pay_mean:.1f*100-->로 깎이고, 제조사·투자자 쪽이 고르면 과다 지급이 62.1%<!--n:compare.json:summary.OCm.overpay:.1f*100-->가 된다(편향은 각각 최대 2.9%p<!--n:compare.json:summary.OCp.worst_bias:.1f-->·2.5%p<!--n:compare.json:summary.OCm.worst_bias:.1f-->). 악의가 없어도 승무원이 "세일이 덜 일할 때" 끄면 효과 0인데 지급하는 비율이 16.6%<!--n:compare.json:summary.OCc.false_pay:.1f*100-->가 된다. 일정을 미리 체인에 고정하는 이유다.
- **FEET식은 신뢰구간 하한으로 정산해도 치우침이 남는다.** 하한으로 정산하면 효과 0인데 지급이 4.22%<!--n:compare.json:summary.FTL.false_pay:.2f*100-->로 줄지만, 투자자 몫이 38.3%<!--n:compare.json:summary.FTL.pay_mean:.1f*100-->로 떨어지고 안전 조건은 186개 중 30개<!--n:compare.json:summary.FTL.safe:.0f-->다. 쌍마다 독립이라고 보고 구한 구간은 바람이 약할 때만 쌍이 생기는 선택 편향(최대 5.7%p<!--n:compare.json:summary.FTL.worst_bias:.1f-->)을 고치지 못한다.
- **제조사 예측은 세일이 고장 나도 지급한다.** 약속과 실제가 정확히 같으면 투자자 몫 96.7%<!--n:compare.json:summary.MP.pay_mean:.1f*100-->로 가장 높지만, 실제 성능이 약속에서 벗어나는 만큼(5.2절 가정) 40.2%<!--n:compare.json:summary.MPr.overpay:.1f*100-->의 경우 더 많이 지급한다.

### 10.3 실선박 데이터에서의 비교

5.3절의 실선박(FuelCast, 9개 조건, 일정 2,000개씩)에 같은 방식들을 적용했다(`research/fuelcast_compare.py` → [`fuelcast_compare.json`](research/results/fuelcast_compare.json)). 이 데이터에는 유량계가 없어 축동력을 연료 대신 쓴다.

| 방식 | 최대 편향 | 효과 0인데 지급(최대) | 과다 지급(최대) | 투자자 몫(효과 3·7%) |
|---|---|---|---|---|
| **SaveSail** | 0.02%p<!--n:fuelcast_compare.json:summary.SS.max_abs_bias:.2f--> | 1.3%<!--n:fuelcast_compare.json:summary.SS.max_false_pay:.1f*100--> | 1.5%<!--n:fuelcast_compare.json:summary.SS.max_overpay:.1f*100--> | 65.4<!--n:fuelcast_compare.json:summary.SS.min_pay:.1f*100-->\~86.6%<!--n:fuelcast_compare.json:summary.SS.max_pay:.1f*100--> |
| ON/OFF, 승무원 선택 | 0.63%p<!--n:fuelcast_compare.json:summary.OCc.max_abs_bias:.2f--> | 0.4%<!--n:fuelcast_compare.json:summary.OCc.max_false_pay:.1f*100--> | 0.3%<!--n:fuelcast_compare.json:summary.OCc.max_overpay:.1f*100--> | 86.1<!--n:fuelcast_compare.json:summary.OCc.min_pay:.1f*100-->\~95.6%<!--n:fuelcast_compare.json:summary.OCc.max_pay:.1f*100--> |
| ON/OFF, 지급자 선택 | 2.07%p<!--n:fuelcast_compare.json:summary.OCp.max_abs_bias:.2f--> | 0.0%<!--n:fuelcast_compare.json:summary.OCp.max_false_pay:.1f*100--> | 0.0%<!--n:fuelcast_compare.json:summary.OCp.max_overpay:.1f*100--> | 2.3<!--n:fuelcast_compare.json:summary.OCp.min_pay:.1f*100-->\~66.9%<!--n:fuelcast_compare.json:summary.OCp.max_pay:.1f*100--> |
| ON/OFF, 제조사·투자자 쪽 선택 | 1.86%p<!--n:fuelcast_compare.json:summary.OCm.max_abs_bias:.2f--> | 100.0%<!--n:fuelcast_compare.json:summary.OCm.max_false_pay:.1f*100--> | 100.0%<!--n:fuelcast_compare.json:summary.OCm.max_overpay:.1f*100--> | 105.6<!--n:fuelcast_compare.json:summary.OCm.min_pay:.1f*100-->\~125.1%<!--n:fuelcast_compare.json:summary.OCm.max_pay:.1f*100--> |
| FEET식 전환 비교 | 5.64%p<!--n:fuelcast_compare.json:summary.FT.max_abs_bias:.2f--> | 100.0%<!--n:fuelcast_compare.json:summary.FT.max_false_pay:.1f*100--> | 0.0%<!--n:fuelcast_compare.json:summary.FT.max_overpay:.1f*100--> | 34.2<!--n:fuelcast_compare.json:summary.FT.min_pay:.1f*100-->\~71.6%<!--n:fuelcast_compare.json:summary.FT.max_pay:.1f*100--> |
| FEET식 전환 비교(신뢰구간 하한) | 5.64%p<!--n:fuelcast_compare.json:summary.FTL.max_abs_bias:.2f--> | 0.4%<!--n:fuelcast_compare.json:summary.FTL.max_false_pay:.1f*100--> | 0.0%<!--n:fuelcast_compare.json:summary.FTL.max_overpay:.1f*100--> | 13.7<!--n:fuelcast_compare.json:summary.FTL.min_pay:.1f*100-->\~43.5%<!--n:fuelcast_compare.json:summary.FTL.max_pay:.1f*100--> |
| 제조사 예측(성능 불확실성 반영) | 7.69%p<!--n:fuelcast_compare.json:summary.MPr.max_abs_bias:.2f--> | 100.0%<!--n:fuelcast_compare.json:summary.MPr.max_false_pay:.1f*100--> | 47.1%<!--n:fuelcast_compare.json:summary.MPr.max_overpay:.1f*100--> | 100.3<!--n:fuelcast_compare.json:summary.MPr.min_pay:.1f*100-->\~109.9%<!--n:fuelcast_compare.json:summary.MPr.max_pay:.1f*100--> |

- SaveSail만 9개 조건 모두 편향 0.10%p 이하, 잘못 지급·과다 지급 2.5% 이하다.
- FEET식 전환 비교는 이 배에서 효과 7%를 최대 5.6%p<!--n:fuelcast_compare.json:summary.FT.max_abs_bias:.1f--> 낮게 잡았고, 효과 0에서는 거의 항상 지급했다. 승무원이 바람이 약할 때 끄면, 조건이 맞는 쌍도 바람이 약한 때에만 생기기 때문이다.
- 승무원 선택 ON/OFF는 이 배에서 투자자 몫이 SaveSail보다 높았다. 추정이 위로 0.63%p<!--n:fuelcast_compare.json:summary.OCc.max_abs_bias:.2f--> 치우쳐(기준 0.10%p의 6배) 몫이 부풀었기 때문이다. 이 배는 학습 시간이 짧아 신뢰구간이 넓어 과다 지급까지 가지는 않았지만, 모의실험에서 안전 조건은 186개 중 2개<!--n:compare.json:summary.OCc.safe:.0f-->뿐이었다.

### 10.4 금융 구조 비교

같은 세일(설치비 400만 달러, 연 1,500톤, 10년 계약)을 다섯 가지 방식으로 금융했다. 성능·연도 변동·연료가 경로는 5.2절과 같은 경로 2만 개를 쓰고, 다른 방식의 가격은 SaveSail과 **투자자 수익률 중앙값이 같게**(연 9.4%<!--n:econ_compare.json:target_irr:.1f*100-->) 맞췄다(`research/econ_compare.py` → [`econ_compare.json`](research/results/econ_compare.json)). 경쟁 방식에는 OFF 시간 손실이 없고, 전후 비교 정산은 10.2절에서 선체 청소 조건을 뺀 오차 분포를 썼다(그들에게 가장 유리한 경우).

연료가 750달러 유지(금액 단위: 만 달러, 할인율 연 8%):

| 구조 | 초기 부담 | 지급자 NPV 평균 | 하위 10% | 하위 1% | 지급자 손실 확률 | 연간 현금이 적자인 해가 생길 확률 |
|---|---|---|---|---|---|---|
| **SaveSail** | 0<!--n:econ_compare.json:prices.flat750.SS.upfront:.0f--> | 394<!--n:econ_compare.json:prices.flat750.SS.npv_mean:.0f--> | 250<!--n:econ_compare.json:prices.flat750.SS.npv_p10:.0f--> | 179<!--n:econ_compare.json:prices.flat750.SS.npv_p01:.0f--> | 0.00%<!--n:econ_compare.json:prices.flat750.SS.loss:.2f--> | 0.0%<!--n:econ_compare.json:prices.flat750.SS.neg_year:.1f--> |
| SaveSail(설계대로의 OFF 시간)⁴ | 0<!--n:econ_compare.json:prices.flat750.SS_d.upfront:.0f--> | 416<!--n:econ_compare.json:prices.flat750.SS_d.npv_mean:.0f--> | 264<!--n:econ_compare.json:prices.flat750.SS_d.npv_p10:.0f--> | 189<!--n:econ_compare.json:prices.flat750.SS_d.npv_p01:.0f--> | 0.00%<!--n:econ_compare.json:prices.flat750.SS_d.loss:.2f--> | 0.0%<!--n:econ_compare.json:prices.flat750.SS_d.neg_year:.1f--> |
| 고정 리스(제조사 리스, DB증권 스크러버 리스채권 STO 구조) | 0<!--n:econ_compare.json:prices.flat750.LEASE.upfront:.0f--> | 470<!--n:econ_compare.json:prices.flat750.LEASE.npv_mean:.0f--> | 132<!--n:econ_compare.json:prices.flat750.LEASE.npv_p10:.0f--> | −34<!--n:econ_compare.json:prices.flat750.LEASE.npv_p01:.0f--> | 1.94%<!--n:econ_compare.json:prices.flat750.LEASE.loss:.2f--> | 20.4%<!--n:econ_compare.json:prices.flat750.LEASE.neg_year:.1f--> |
| 제조사 예측 정산 | 0<!--n:econ_compare.json:prices.flat750.MP.upfront:.0f--> | 470<!--n:econ_compare.json:prices.flat750.MP.npv_mean:.0f--> | 132<!--n:econ_compare.json:prices.flat750.MP.npv_p10:.0f--> | −35<!--n:econ_compare.json:prices.flat750.MP.npv_p01:.0f--> | 1.91%<!--n:econ_compare.json:prices.flat750.MP.loss:.2f--> | 8.7%<!--n:econ_compare.json:prices.flat750.MP.neg_year:.1f--> |
| 전후 비교 정산(절감액 연동)⁵ | 0<!--n:econ_compare.json:prices.flat750.BA.upfront:.0f--> | 420<!--n:econ_compare.json:prices.flat750.BA.npv_mean:.0f--> | −11<!--n:econ_compare.json:prices.flat750.BA.npv_p10:.0f--> | −388<!--n:econ_compare.json:prices.flat750.BA.npv_p01:.0f--> | 10.62%<!--n:econ_compare.json:prices.flat750.BA.loss:.2f--> | 24.7%<!--n:econ_compare.json:prices.flat750.BA.neg_year:.1f--> |
| 직접 구매(해진공 보증 대출 80%) | 80<!--n:econ_compare.json:prices.flat750.OWN.upfront:.0f--> | 547<!--n:econ_compare.json:prices.flat750.OWN.npv_mean:.0f--> | 209<!--n:econ_compare.json:prices.flat750.OWN.npv_p10:.0f--> | 43<!--n:econ_compare.json:prices.flat750.OWN.npv_p01:.0f--> | 0.46%<!--n:econ_compare.json:prices.flat750.OWN.loss:.2f--> | 7.0%<!--n:econ_compare.json:prices.flat750.OWN.neg_year:.1f--> |

⁴ 5.2절 경제성 모델은 OFF로 잃는 절감을 1년차 20%, 이후 5%로 보수적으로 잡았다. 설계대로라면 1년차 3,600 캠페인 시간의 20%(연 6,000 항해시간의 12%), 이후 900시간의 20%(3%)다. 이 줄은 그 값으로 φ를 다시 맞춘 것이다(φ 0.761<!--n:econ_compare.json:phi_SS_d:.3f-->). 데모와 텀시트는 보수적인 φ = 0.841<!--n:econ.json:phi.trueup_10:.3f-->을 그대로 쓴다.
⁵ 지급액 = φ × 실제 절감 × 그 배의 전후 비교 지급 비율.

연료가 경로별 지급자 손실 확률(괄호는 지급자 NPV 평균):

| 연료가 경로 | SaveSail | 고정 리스 | 제조사 예측 정산 | 전후 비교 정산 | 직접 구매 |
|---|---|---|---|---|---|
| 750달러 유지 | 0.00%<!--n:econ_compare.json:prices.flat750.SS.loss:.2f--> (394<!--n:econ_compare.json:prices.flat750.SS.npv_mean:.0f-->만) | 1.94%<!--n:econ_compare.json:prices.flat750.LEASE.loss:.2f--> (470<!--n:econ_compare.json:prices.flat750.LEASE.npv_mean:.0f-->만) | 1.91%<!--n:econ_compare.json:prices.flat750.MP.loss:.2f--> (470<!--n:econ_compare.json:prices.flat750.MP.npv_mean:.0f-->만) | 10.62%<!--n:econ_compare.json:prices.flat750.BA.loss:.2f--> (420<!--n:econ_compare.json:prices.flat750.BA.npv_mean:.0f-->만) | 0.46%<!--n:econ_compare.json:prices.flat750.OWN.loss:.2f--> (547<!--n:econ_compare.json:prices.flat750.OWN.npv_mean:.0f-->만) |
| 2년차부터 600 | 0.00%<!--n:econ_compare.json:prices.drop600.SS.loss:.2f--> (317<!--n:econ_compare.json:prices.drop600.SS.npv_mean:.0f-->만) | 7.88%<!--n:econ_compare.json:prices.drop600.LEASE.loss:.2f--> (298<!--n:econ_compare.json:prices.drop600.LEASE.npv_mean:.0f-->만) | 2.08%<!--n:econ_compare.json:prices.drop600.MP.loss:.2f--> (380<!--n:econ_compare.json:prices.drop600.MP.npv_mean:.0f-->만) | 11.16%<!--n:econ_compare.json:prices.drop600.BA.loss:.2f--> (339<!--n:econ_compare.json:prices.drop600.BA.npv_mean:.0f-->만) | 2.38%<!--n:econ_compare.json:prices.drop600.OWN.loss:.2f--> (375<!--n:econ_compare.json:prices.drop600.OWN.npv_mean:.0f-->만) |
| 2년차부터 460 | 0.00%<!--n:econ_compare.json:prices.drop460.SS.loss:.2f--> (245<!--n:econ_compare.json:prices.drop460.SS.npv_mean:.0f-->만) | 25.07%<!--n:econ_compare.json:prices.drop460.LEASE.loss:.2f--> (138<!--n:econ_compare.json:prices.drop460.LEASE.npv_mean:.0f-->만) | 2.38%<!--n:econ_compare.json:prices.drop460.MP.loss:.2f--> (297<!--n:econ_compare.json:prices.drop460.MP.npv_mean:.0f-->만) | 11.98%<!--n:econ_compare.json:prices.drop460.BA.loss:.2f--> (264<!--n:econ_compare.json:prices.drop460.BA.npv_mean:.0f-->만) | 11.11%<!--n:econ_compare.json:prices.drop460.OWN.loss:.2f--> (215<!--n:econ_compare.json:prices.drop460.OWN.npv_mean:.0f-->만) |
| 확률 경로(연 변동성 25%) | 0.00%<!--n:econ_compare.json:prices.ou.SS.loss:.2f--> (406<!--n:econ_compare.json:prices.ou.SS.npv_mean:.0f-->만) | 3.59%<!--n:econ_compare.json:prices.ou.LEASE.loss:.2f--> (494<!--n:econ_compare.json:prices.ou.LEASE.npv_mean:.0f-->만) | 1.90%<!--n:econ_compare.json:prices.ou.MP.loss:.2f--> (482<!--n:econ_compare.json:prices.ou.MP.npv_mean:.0f-->만) | 10.80%<!--n:econ_compare.json:prices.ou.BA.loss:.2f--> (432<!--n:econ_compare.json:prices.ou.BA.npv_mean:.0f-->만) | 1.17%<!--n:econ_compare.json:prices.ou.OWN.loss:.2f--> (571<!--n:econ_compare.json:prices.ou.OWN.npv_mean:.0f-->만) |
| 2\~3년차 1,200 | 0.00%<!--n:econ_compare.json:prices.spike.SS.loss:.2f--> (425<!--n:econ_compare.json:prices.spike.SS.npv_mean:.0f-->만) | 0.78%<!--n:econ_compare.json:prices.spike.LEASE.loss:.2f--> (581<!--n:econ_compare.json:prices.spike.LEASE.npv_mean:.0f-->만) | 2.21%<!--n:econ_compare.json:prices.spike.MP.loss:.2f--> (510<!--n:econ_compare.json:prices.spike.MP.npv_mean:.0f-->만) | 12.01%<!--n:econ_compare.json:prices.spike.BA.loss:.2f--> (453<!--n:econ_compare.json:prices.spike.BA.npv_mean:.0f-->만) | 0.13%<!--n:econ_compare.json:prices.spike.OWN.loss:.2f--> (658<!--n:econ_compare.json:prices.spike.OWN.npv_mean:.0f-->만) |

- **지급자가 손해 보는 경우는 SaveSail에서만 0%다.** 다섯 경로 모두 손실 확률 0%이고, 현금이 적자인 해도 없다. 고정 리스는 연료가가 460달러로 떨어지면 지급자의 25.1%<!--n:econ_compare.json:prices.drop460.LEASE.loss:.1f-->가 손해를 본다.
- **연료가가 떨어지면 SaveSail이 평균으로도 앞선다.** 2년차부터 460달러일 때 지급자 NPV 평균은 SaveSail 245만<!--n:econ_compare.json:prices.drop460.SS.npv_mean:.0f--> 달러, 고정 리스 138만<!--n:econ_compare.json:prices.drop460.LEASE.npv_mean:.0f--> 달러, 직접 구매 215만<!--n:econ_compare.json:prices.drop460.OWN.npv_mean:.0f--> 달러다.
- 투자자 쪽: 이 표의 투자자는 트랜치 하나로 계산했다. SaveSail 실제 구조에서는 선순위가 2년차부터 460달러에서도 미상환 확률 0.035%<!--n:econ.json:checks.F2.senior_loss.drop460:.3f-->이고(5.2절), 위험은 후순위가 진다. 고정 리스 투자자의 손실 0%는 선사 부도가 없다고 둔 값이라, 선사 부도를 따로 넣어 다시 계산했다. 규칙: 계약 기간 중 선사 현금(절감액 − 지급액)이 2년 연속 적자면 선사가 계약을 포기하고, 지급이 멈추고, 세일을 회수하며(이후 절감 없음), 투자자는 남은 장부가의 R만 회수한다. R은 근거 없는 가정이라 0·30·60%로 보였다.

| 연료가 | 구조 | 선사 부도 확률 | 투자자 손실 확률(회수율 0 / 30 / 60%) | 지급자 NPV 평균 |
|---|---|---|---|---|
| 750달러 유지 | SaveSail | 0.0%<!--n:econ_compare.json:default.flat750.SS.default:.1f--> | 9.2%<!--n:econ_compare.json:default.flat750.SS.inv_loss_R0:.1f--> / 9.2%<!--n:econ_compare.json:default.flat750.SS.inv_loss_R30:.1f--> / 9.2%<!--n:econ_compare.json:default.flat750.SS.inv_loss_R60:.1f--> | 394<!--n:econ_compare.json:default.flat750.SS.payer_npv_mean:.0f--> |
| 750달러 유지 | 고정 리스 | 12.3%<!--n:econ_compare.json:default.flat750.LEASE.default:.1f--> | 10.8%<!--n:econ_compare.json:default.flat750.LEASE.inv_loss_R0:.1f--> / 10.2%<!--n:econ_compare.json:default.flat750.LEASE.inv_loss_R30:.1f--> / 9.5%<!--n:econ_compare.json:default.flat750.LEASE.inv_loss_R60:.1f--> | 460<!--n:econ_compare.json:default.flat750.LEASE.payer_npv_mean:.0f--> |
| 750달러 유지 | 제조사 예측 정산 | 8.7%<!--n:econ_compare.json:default.flat750.MP.default:.1f--> | 8.7%<!--n:econ_compare.json:default.flat750.MP.inv_loss_R0:.1f--> / 8.7%<!--n:econ_compare.json:default.flat750.MP.inv_loss_R30:.1f--> / 8.7%<!--n:econ_compare.json:default.flat750.MP.inv_loss_R60:.1f--> | 464<!--n:econ_compare.json:default.flat750.MP.payer_npv_mean:.0f--> |
| 750달러 유지 | 전후 비교 정산 | 24.7%<!--n:econ_compare.json:default.flat750.BA.default:.1f--> | 54.2%<!--n:econ_compare.json:default.flat750.BA.inv_loss_R0:.1f--> / 49.3%<!--n:econ_compare.json:default.flat750.BA.inv_loss_R30:.1f--> / 39.5%<!--n:econ_compare.json:default.flat750.BA.inv_loss_R60:.1f--> | 409<!--n:econ_compare.json:default.flat750.BA.payer_npv_mean:.0f--> |
| 750달러 유지 | 직접 구매(대출 기관) | 3.6%<!--n:econ_compare.json:default.flat750.OWN.default:.1f--> | 3.3%<!--n:econ_compare.json:default.flat750.OWN.inv_loss_R0:.1f--> / 3.1%<!--n:econ_compare.json:default.flat750.OWN.inv_loss_R30:.1f--> / 2.0%<!--n:econ_compare.json:default.flat750.OWN.inv_loss_R60:.1f--> | 541<!--n:econ_compare.json:default.flat750.OWN.payer_npv_mean:.0f--> |
| 2년차부터 460 | SaveSail | 0.0%<!--n:econ_compare.json:default.drop460.SS.default:.1f--> | 54.0%<!--n:econ_compare.json:default.drop460.SS.inv_loss_R0:.1f--> / 54.0%<!--n:econ_compare.json:default.drop460.SS.inv_loss_R30:.1f--> / 54.0%<!--n:econ_compare.json:default.drop460.SS.inv_loss_R60:.1f--> | 245<!--n:econ_compare.json:default.drop460.SS.payer_npv_mean:.0f--> |
| 2년차부터 460 | 고정 리스 | 66.6%<!--n:econ_compare.json:default.drop460.LEASE.default:.1f--> | 62.6%<!--n:econ_compare.json:default.drop460.LEASE.inv_loss_R0:.1f--> / 60.8%<!--n:econ_compare.json:default.drop460.LEASE.inv_loss_R30:.1f--> / 57.2%<!--n:econ_compare.json:default.drop460.LEASE.inv_loss_R60:.1f--> | 118<!--n:econ_compare.json:default.drop460.LEASE.payer_npv_mean:.0f--> |
| 2년차부터 460 | 제조사 예측 정산 | 8.7%<!--n:econ_compare.json:default.drop460.MP.default:.1f--> | 85.4%<!--n:econ_compare.json:default.drop460.MP.inv_loss_R0:.1f--> / 85.4%<!--n:econ_compare.json:default.drop460.MP.inv_loss_R30:.1f--> / 85.4%<!--n:econ_compare.json:default.drop460.MP.inv_loss_R60:.1f--> | 294<!--n:econ_compare.json:default.drop460.MP.payer_npv_mean:.0f--> |
| 2년차부터 460 | 전후 비교 정산 | 24.7%<!--n:econ_compare.json:default.drop460.BA.default:.1f--> | 74.7%<!--n:econ_compare.json:default.drop460.BA.inv_loss_R0:.1f--> / 72.2%<!--n:econ_compare.json:default.drop460.BA.inv_loss_R30:.1f--> / 64.0%<!--n:econ_compare.json:default.drop460.BA.inv_loss_R60:.1f--> | 259<!--n:econ_compare.json:default.drop460.BA.payer_npv_mean:.0f--> |
| 2년차부터 460 | 직접 구매(대출 기관) | 40.5%<!--n:econ_compare.json:default.drop460.OWN.default:.1f--> | 38.9%<!--n:econ_compare.json:default.drop460.OWN.inv_loss_R0:.1f--> / 37.0%<!--n:econ_compare.json:default.drop460.OWN.inv_loss_R30:.1f--> / 3.2%<!--n:econ_compare.json:default.drop460.OWN.inv_loss_R60:.1f--> | 167<!--n:econ_compare.json:default.drop460.OWN.payer_npv_mean:.0f--> |

- SaveSail에서는 선사 현금이 적자가 되는 해가 없어 이 규칙으로는 부도가 생기지 않는다. 지급액이 검증된 절감의 일부이기 때문이다.
- 같은 한 트랜치로 보면 투자자 손실 확률은 연료가 750달러에서 SaveSail 9.2%<!--n:econ_compare.json:default.flat750.SS.inv_loss_R30:.1f-->, 고정 리스 10.2%<!--n:econ_compare.json:default.flat750.LEASE.inv_loss_R30:.1f-->(회수율 30%)이고, 460달러에서 54.0%<!--n:econ_compare.json:default.drop460.SS.inv_loss_R30:.1f-->와 60.8%<!--n:econ_compare.json:default.drop460.LEASE.inv_loss_R30:.1f-->다. SaveSail의 실제 구조에서는 이 손실을 후순위가 지고 선순위 미상환은 0.035%<!--n:econ.json:checks.F2.senior_loss.drop460:.3f-->다.
- 이 비교의 경쟁 방식은 세일 전력·정지 저항을 빼지 않는다. 실제로 그 방식들이 총 절감으로 정산하면 지급자 부담이 더 커지지만(5.6절), 여기서는 반영하지 않아 그들에게 유리하게 계산했다.
- 부도를 넣어도 연료가가 그대로면 고정 리스의 지급자 NPV 평균(460만<!--n:econ_compare.json:default.flat750.LEASE.payer_npv_mean:.0f--> 달러)이 SaveSail(394만<!--n:econ_compare.json:default.flat750.SS.payer_npv_mean:.0f--> 달러)보다 높다. 10.5절 2번의 차이는 그대로 남는다.

### 10.5 SaveSail이 지는 곳과 이유

1. **투자자 몫 평균.** SaveSail은 89.6%<!--n:compare.json:summary.SS.pay_mean:.1f*100-->로, 과다 지급하는 방식들(승무원 선택 ON/OFF 93.0%<!--n:compare.json:summary.OCc.pay_mean:.1f*100-->, 제조사 예측 96.7%<!--n:compare.json:summary.MP.pay_mean:.1f*100-->·98.1%<!--n:compare.json:summary.MPr.pay_mean:.1f*100-->)보다 낮다. 차이는 하한 정산에서 나온다. 참값보다 많이 지급할 확률을 2.5%로 묶는 대가다. 같은 안전을 지키며 몫을 올릴 수 있는지, 신조선 모드의 설계 기반 신뢰구간을 표준 추정에 붙여 12개 조건 × 2,000회로 시험했다(`research/interval_alt.py`). 두 구간 모두 기준을 지켰지만 투자자 몫은 92.54%<!--n:interval_alt.json:pay.design:.2f*100-->로 채택 구간의 92.74%<!--n:interval_alt.json:pay.placebo:.2f*100-->보다 낮았다. 구간 폭이 이미 무작위 배정이 허락하는 한계에 가깝다는 뜻이라 채택 구간을 유지했다. 몫을 더 올리는 길은 정밀도가 아니라 누적 재정산이다(10년 계약에서 깎인 몫은 나중에 돌려받는다, 아래 2번). 이 비교는 측정 방식끼리의 총 절감 기준이다. 세일 연료까지 뺀 순 절감 정산의 투자자 몫(기울이는 세일 88.4%<!--n:net_check.json:by.tilt.payout:.1f*100-->, 세워 두는 세일 78.1%<!--n:net_check.json:by.up.payout:.1f*100-->)은 5.6절에 있다.
2. **연료가가 그대로일 때 지급자 NPV 평균.** SaveSail 394만<!--n:econ_compare.json:decomposition.econ_off:.0f--> 달러는 고정 리스 470만<!--n:econ_compare.json:prices.flat750.LEASE.npv_mean:.0f-->·제조사 예측 정산 470만<!--n:econ_compare.json:prices.flat750.MP.npv_mean:.0f-->, 직접 구매 547만<!--n:econ_compare.json:prices.flat750.OWN.npv_mean:.0f--> 달러보다 낮다. 차이를 나눠 보면 다음과 같다.
   - OFF 시간: 5.2절의 보수적 가정을 설계값으로 바꾸면 416만<!--n:econ_compare.json:decomposition.design_off:.0f-->, OFF 시간이 아예 없으면 448만<!--n:econ_compare.json:decomposition.no_off:.0f--> 달러다.
   - 하한 정산: 하한 대신 참값으로 정산해도 449만<!--n:econ_compare.json:decomposition.no_off_ideal:.0f--> 달러로 거의 같다. 누적 재정산이 깎인 몫을 나중에 돌려주기 때문이다.
   - 남는 약 21만 달러는 성능 위험을 투자자가 떠안는 값이다. 고정 리스와 직접 구매에서는 이 위험을 지급자가 진다.
   - 직접 구매가 가장 높은 것은 투자자 몫이 없기 때문이다. 대신 설치비의 20%(80만 달러)를 먼저 내야 하고, 연료가가 떨어지면 손실 확률이 11.1%<!--n:econ_compare.json:prices.drop460.OWN.loss:.1f-->까지 오른다.
3. **OFF 시간.** 캠페인 시간의 20%는 세일을 끈다. 전후 비교와 제조사 예측에는 이 손실이 없다. 대신 그 방식들은 10.2절처럼 틀린 금액을 정산한다.

## 11. 위험과 대응

| # | 위험 | 대응 | 상태 |
|---|---|---|---|
| 1 | 선사 수요가 없을 수 있음 | 부산 선사 인터뷰, 지급자 무손실 구조, 금융(Finance)과 검증 단독(Verify) 두 갈래로 고객 넓힘(9.2·9.3절) | 외부 확인 필요 |
| 2 | 실제 설치비·절감량이 가정과 다름 | 제조사 견적 반영, 선별 기준(지급자 몫 15% 이상이 되는 순 절감, 5.6절) 적용. 가장 가까운 공개 사례(Sea Zhoushan, 제조사 추정 연 CO2 약 3,400톤 감축 [[61]](#14-참고-자료))는 설치비가 약 295만 달러 이하여야 기준을 넘는다(비례 환산) | 외부 확인 필요 |
| 3 | 연료가 급락 | 보수적 가격으로 선순위 크기 결정, 하락 위험은 후순위가 부담 | 모의실험 완료 |
| 4 | 측정 편향 | 사전 고정 무작위 블록, 하한 정산, 누적 재정산 | 격자 A\~D 모의실험(5.1절) |
| 5 | OFF로 잃는 절감액 | 1년차 캠페인의 20%, 2년차부터 매년 900시간 캠페인의 20%로 최소화, 경제성에 반영 | 모의실험 완료 |
| 6 | 승무원 부담·안전 | 대양 항해 구간만 적용, 제어기 자동 전환, 선장 안전 예외 | 운항 현장 확인 필요 |
| 7 | OFF 블록에 몰래 켜기 | 제조사 키 제어기 로그, 위반 그룹 제외, 준수율 95% 미만 분기는 불리 정산 | 프로그램 구현·모의실험 완료, 계약 조항 필요 |
| 8 | 유량계 조작 | 추정을 봉인 토크미터 축동력 기준으로(조작이 추정에 닿지 않음), 연료/축동력 균형 검정, BDN·ROB 대조, 계측기 서명 | 모의실험 완료 |
| 9 | 선사 데이터 기밀 | 해시만 체인, 원본은 검증기관 | 설계 완료 |
| 10 | 난수 조작 | 다자 해시 체인, 미래 배정 비공개 | 설계 완료 |
| 11 | 검증기관 담합·키 유출 | 2-of-3 서명, 원본 감사권 | 설계 완료 |
| 12 | 프로그램 업그레이드 악용 | 다중서명 + 타임락 | 설계 완료 |
| 13 | 국내 증권 유형·발행 시점 | 토큰증권은 2027.2 이후(개정 전자증권법). 유형 후보는 투자계약증권(증권사 유통 2026-02-03 시행)과 신탁 수익증권, 확정은 증권사·법률 검토([`docs/db-comparison.md`](docs/db-comparison.md)) | 외부 확인 필요 |
| 14 | 퍼블릭 체인 국내 사용 제약 | 두 갈래 원장 | 설계 완료 |
| 15 | 원화 선순위의 환율 위험 | DSCR 1.5 여유분, 필요 시 환헤지. 선순위를 원화로 갚는데 현금은 달러로 들어오는 경우를 환헤지 없이 시험했다(`research/fx_check.py`): 원화가 2년차부터 30% 강해지고 연료가가 460달러로 함께 떨어져도 선순위 미상환 0.38%<!--n:fx_check.json:rows.krw_up30.drop460.senior_loss:.2f-->(F2 기준 0.5% 안), 원/달러가 연 10% 변동성으로 움직이면 최악 경로에서 0.170%<!--n:fx_check.json:worst.rw10:.3f--> | 모의실험 완료 |
| 16 | 선사 부도·선박 매각 | 매각 시 계약 승계 조항, 세일 소유권은 신탁 보유. 선사 현금이 2년 연속 적자면 계약을 포기하는 규칙으로 시험했다(10.4절): SaveSail은 지급액이 검증 절감의 일부라 그런 해가 없어 부도 0.0%<!--n:econ_compare.json:default.drop460.SS.default:.1f-->, 고정 리스는 연료가 460달러에서 66.6%<!--n:econ_compare.json:default.drop460.LEASE.default:.1f--> | 부도 시험 완료, 선박 매각은 계약 설계 필요 |
| 17 | 정책 변화(IMO·EU 규제) | 연료비 절감만으로 경제성 계산. 규제 비용 절감(EU ETS 배출권, IMO 부담금)은 전부 지급자 몫으로 계약에 명시(투자자 현금흐름은 정책과 무관). IMO 넷제로 프레임워크 채택 표결은 업계 보도 기준 2026년 12월 4일로 다시 잡혔고 3분의 2 찬성이 필요하다 [[69]](#14-참고-자료). 채택되면 지급자 몫이 커지고, 부결돼도 투자자 수익은 그대로다 | 반영 완료 |
| 18 | 실험 데이터가 1척, 가상 절감 | 실제 세일 선박 데이터로 재검증. 후보: ① 선사 인터뷰에서 ON/OFF 상태가 기록된 실증 데이터 요청(현장 검증 키트 8절) ② Shifts 화물선 동력 데이터(분 단위 실측 축동력·속력·바람, Zenodo 공개) [[47]](#14-참고-자료) ③ 공기윤활장치 ON/OFF 기록이 있는 대형선 데이터(Southampton 연구진 공개 데이터셋) [[48]](#14-참고-자료). ②·③은 이 작업 환경에서 내려받을 수 없어 팀이 받아 넣으면 같은 시험을 돌린다 | 데이터 확보 중 |
| 19 | 팀의 해운업 경력 부족 | 부산 현지 팀, 실데이터 실험, 현장 자문 확보 | 진행 중 |
| 20 | 토크미터(축동력계) 조작 | 추정의 기준 계측기. EEXI 출력 제한(ShaPoLi)용 봉인·검증 장비이고 큰 조작은 유량계와의 균형 검정에 걸리지만, 검정 문턱 아래의 작은 조작은 추정에 들어간다. 토크미터와 유량계를 함께 조작하는 경우도 같다 | **신뢰 가정**(봉인 점검·검교정 기록 공시) |
| 21 | 유량계 조작 탐지율의 통계적 한계 | 유량계 잡음이 크고 데이터가 짧으면 1% 조작을 99% 잡는 것은 어떤 검정으로도 불가능하다(`research/results/m9_bound.json`). 추정은 축동력 기준이라 이 조작이 지급액을 바꾸지 않는다 | 공시 |
| 22 | 신조선(설치 전 데이터 없음) | 세일을 달고 건조된 배는 세일 없이 달린 기록이 없어 표준 방식의 학습 전제(3,600시간)를 채울 수 없다 | 신조선 모드(5.4절): 모의실험 486개 조건·실선박 9개 조건 통과, 검증기 구현·인수 테스트 4건 통과 |
| 23 | 전환 뒤 잔류 효과가 15분보다 김 | 배마다 시운전 계단 시험으로 응답 시간 상수 τ를 재 제외를 `max(15분, 3τ)`로 정한다. 검증기가 매 기간 OFF 첫 시간 잔류를 점검하고(보고서 `tests.carryover`), 경보면 블록 첫 시간을 통째로 빼 누적 재정산한다. 지연 20분을 15분 제외로 두면 편향 −0.32%p<!--n:lit_check.json:by.tau20.bias:.2f-->지만 점검이 99.8%<!--n:lit_check.json:by.tau20.carry_flag:.1f*100--> 경보 | 모의실험·검증기 구현 완료(5.5절), 시운전 측정 필요 |
| 24 | 세일 효과가 속력으로 나타나는 운항(출력·회전수 일정) | 속력은 처치 뒤 변수라 기준 모델 보정이 편향을 만든다(지급자 유리). 계획 속력 유지를 운항 규칙으로 두고 속력 균형 검정으로 잡는다. 효과의 25%가 속력으로 가면 경보 100.0%<!--n:lit_check.json:by.kappa0_25.speed_flag:.1f*100--> | 모의실험 완료(5.5절), 자동 속력 유지 장비 확인 필요 |
| 25 | 강풍 접기의 절감 손실 | ITT에서는 접은 시간의 절감이 0으로 정산되어 투자자가 접기 위험을 진다. 시뮬레이션 기후에서 ON 블록의 4.4%<!--n:lit_check.json:by.storm.fold_share:.1f*100-->가 접히고 절감의 9.9%<!--n:fold_econ.json:sim_loss:.1f*100-->가 사라진다. 같은 φ면 후순위 IRR 중앙값 8.86%<!--n:fold_econ.json:by.same_phi_99_flat750.junior_irr_med:.2f-->, IRR 12%를 맞추는 φ는 0.933<!--n:fold_econ.json:by.resolved_99_flat750.phi:.3f-->(지급자 NPV 평균 268.9<!--n:fold_econ.json:by.resolved_99_flat750.payer_npv_mean:.1f-->만 달러, 손실 확률 0%) | 항로별 접기 빈도로 φ를 정함(`research/fold_econ.py`) |
| 26 | 세일 자체 연료를 빼지 않은 정산(v0.9.6까지) | 순 절감 정산(PRD C30): 봉인 급전 계량기 전력의 발전기 연료와 세워 둔 세일의 공기 저항을 범위의 불리한 끝으로 뺀다. v0.9.6 방식이면 세워 두는 세일에서 지급자가 거의 언제나 손해였다 | 고침, 모의실험·검증기 구현 완료(5.6절) |
| 27 | 정지 세일 저항 계수의 불확실성 | 계약에 범위(데모 0.40\~0.70)를 고정하고 지급자 유리한 끝으로 뺀다. 범위가 넓을수록 투자자 몫이 준다. 선급이 검증한 풍동·CFD 값으로 좁히는 것이 과제. 참값이 범위를 넘는 0.85에서도 지급자 손실 0% | 범위 확정 필요 |
| 28 | 정산 ON 연료가 8.3% 빠짐(v0.9.6까지) | 전환 직후 15분만 빼고 전부 센다(PRD C31) | 고침 |
| 29 | 정기용선에서 용선주가 바뀜 | 신탁의 계약 상대는 등록 선주로 고정한다. 선주는 같은 검증 숫자로 각 용선주에게서 효율 수수료를 받는다(BIMCO 2026 부속서의 비용·절감 배분과 성과 평가 조항 [[8]](#14-참고-자료)). 넘기는 조항 없이 용선을 주면 그 부담은 선주가 진다. 그래서 금융 대상은 선주가 직접 운항하거나 장기 운송계약·용선으로 연료비 부담자가 정해진 배를 우선한다 | 계약 설계 필요 |
| 30 | 효과 없는 세일이 전기를 씀 | 지급은 0이지만 세일이 추력 없이 돌면 지급자가 그 연료를 쓴다(데모 연료의 1.24%<!--n:net_check.json:by.tilt_s0.exposure:.2f-->p). 제어기는 추력이 없으면 멈추고, 제조사 가용성 보증으로 고장을 덮는다 | 계약 조항 필요 |
| 31 | 제어기 상태 기록 위조(LOW로 거짓 기록) | 기울이는 세일을 세워 두고 눕혔다고 기록하면 지급자가 더 낸다(5.6절). 기울임은 승무원 몫이라 지급자가 스스로 확인할 수 있지만, 자동 기울임 배에서는 신뢰 가정 | **신뢰 가정**(승무원 확인·검교정 기록 공시) |
| 32 | 지급자 몫이 작으면 세일을 덜 씀 | 계약 규칙으로 지급자 몫 15% 이상(C34), 신고 없는 정지는 돌린 것처럼 정산(C33), 규제 비용 절감은 지급자 몫(위험 17) | 구현·문서화 완료 |
| 33 | 선별 기준으로 시장이 좁아짐 | 순 절감 회수기간 3\~4년 이하인 배만 금융. 나머지는 검증 단독 판매(9.2절) | 공시 |

---

## 12. 진행 현황과 로드맵

### 12.1 진행 현황 (2026-11-29)

| 영역 | 진행 | 비고 |
|---|---|---|
| 금융 구조·검증 방법 설계 | 완료 | 3·4장, [PRD](docs/PRD.md) |
| 솔라나 프로그램 | 명령 20/20(P0 15 + 토큰화 P1 5), 테스트 통과 | 6.1절 |
| 오프체인(합성 데이터·검증기·실행기) | 완료, 인수 테스트 36건 통과(신조선 모드 4건, 안전 예외 ITT 3건, 전환 잔류 점검 2건, 순 절감 정산 11건 포함) | `offchain/`, `scripts/run` |
| 순 절감 정산(v0.9.7) | 세일 전력·정지 저항 공제, 정산 ON 연료 바로잡기, 전력 이중 기록 대조, 신고 없는 정지 조항. 15개 조건 × 400회, 현재 규칙 12개 조건 지급자 손실 0% | 5.6절 |
| 웹 | 5화면, Lighthouse 데스크톱 성능·접근성·권장 사항 기준 통과 | `app/` |
| 측정 모의실험 | 격자 A\~D 486개 조건 + 방법 비교 R8 | 5.1절 |
| 경제성 모의실험 | 정산 3 × 기간 3 × 연료가 5, 경로 20,000개씩, 순 절감 지급 비율로 다시 계산(10년 φ 0.841<!--n:econ.json:phi.trueup_10:.3f-->) | 5.2절 |
| 실선박 데이터 시험 | 공개 운항 데이터(FuelCast) 1척, 9개 조건 M1·M3·M4·M10 통과 | 5.3절 |
| 신조선 모드(설치 전 데이터 없음) | 격자 NA\~ND 486개 조건 M9-3 외 전부 통과, 새 시드 재확인 15/15, 실선박 9/9, 검증기 구현 | 5.4절 |
| 경쟁 방식 비교 | 측정 10가지 방식 × 186개 조건 × 2,000회(안전 조건 SaveSail 186/186<!--n:compare.json:summary.SS.safe:.0f-->), 실선박 7가지 방식, 금융 6가지 구조 × 연료가 5경로 | 10장 |
| devnet 3회 연속 실행 | 3/3 성공(v0.9.7 순 절감 정산, 바이너리는 P1 포함 현재 것 그대로), 회당 525건·1,483\~1,494초(기준 1,800초), 서명 확인 525/525, 화면 값 체인 대조 333/333 | [`docs/deployments.md`](docs/deployments.md) |
| devnet 토큰화(P1) | Token ACL MintConfig·ABL 허용 목록 생성, 목록 지갑 해제·수령 성공, 목록 밖 지갑 실패 4건 체인 기록, 점검 11/11 | [`docs/deployments.md`](docs/deployments.md) P1절 |
| 문헌 근거 점검 | 설계 선택마다 논문·표준 48건과 대조([`docs/evidence.md`](docs/evidence.md)), 문헌이 경고한 위험 46개 조건 × 2,000회 시험, 안전 예외 규칙 수정(ITT) | 5.5절 |
| 외부 확인 | 0 / 4 | 9.4절 |

### 12.2 일정

| 기간 | 할 일 |
|---|---|
| 11/25 \~ 12/9 | 온라인 예선: 솔라나 프로그램, devnet 데모, 피치·데모 영상, 선사 인터뷰 |
| 12/10 \~ 12/14 | 예선 심사 |
| 12/15 | 데모데이(BIFC TWO 22층) |
| 2027년 이후 | 파일럿 1척 협의, 실제 세일 데이터로 검증 재확인, 제도 시행에 맞춘 구조 확정 |

### 12.3 실험 코드

측정·경제성 모의실험 코드와 결과는 [`research/`](research/README.md)에 있다. `python3 research/run_all.py` 한 줄로 다시 돌릴 수 있다. v1 실험의 실선박 운항 기록은 라이선스가 명시되지 않아 저장소에 넣지 않았다.

---

## 13. 팀

**Team PJ** (부산)

라이선스: 오픈소스 라이선스 없음, 모든 권리 보유([`LICENSE`](LICENSE)). 심사를 위한 열람만 허용한다.

| 이름 | 역할 |
|---|---|
| 정우진 | CEO · 발표 · 사업 개발 |
| 박부건 | CTO · 제품 개발 · 솔라나 프로그램 · 검증 모델 |

---

## 14. 참고 자료

1. The Maritime Executive, "Study: Wind Propulsion is Key to Shipping's Decarbonization" (2026-04-16) — https://maritime-executive.com/index.php/article/study-wind-propulsion-is-key-to-shipping-s-decarbonization
2. Mining.com, "Vale to more than double sail-equipped iron ore carrier fleet" — https://www.mining.com/web/vale-to-more-than-double-sail-equipped-iron-ore-carrier-fleet/
3. Mining Magazine, "Vale sails towards lower emissions" — https://www.miningmagazine.com/management/news/1410188/vale-sails-lower-emissions
4. Engine Online, "Wind-assisted propulsion fleet crosses 100-vessel mark – IWSA" (2026-06-02) — https://engine.online/news/wind-assisted-propulsion-fleet-crosses-100-vessel-mark-iwsa-7c37
5. Kuehne+Nagel, "Wind propulsion reaches shipping's scaling moment" (2026-09-04) — https://mykn.kuehne-nagel.com/news/article/wind-propulsion-reaches-shippings-04-09-2026
6. IB토마토, "에이치라인, 신규 투자 줄여 재무부담 낮춘다" (2026-09-16) — https://www.ibtomato.com/View.aspx?no=19563&type=1
7. Seatrade Maritime, "Bimco moves to unlock energy-saving retrofit investment" — https://www.seatrade-maritime.com/regulations/bimco-moves-to-unlock-energy-saving-retrofit-investment
8. Ship & Bunker, "BIMCO Sets Out Contractual Framework for Energy-Saving Retrofits" (2026-10-22) — https://shipandbunker.com/news/world/188936-bimco-sets-out-contractual-framework-for-energy-saving-retrofits
9. Riviera, "Retrofit fund ties lease payments to performance" — https://www.rivieramm.com/news-content-hub/retrofit-fund-ties-lease-payments-to-performance-87675
10. DNV, "DNV releases new Recommended Practice for testing WAPS performance" — https://www.dnv.com/news/2025/singapore-maritime-week-dnv-releases-recommended-practice-for-testing-performance-of-waps/
11. ORAO Network, Solana VRF SDK — https://github.com/orao-network
12. Solana Compass, "Switchboard Oracle Protocol Shuts Down" — https://solanacompass.com/news/switchboard-oracle-protocol-shuts-down-giving-solana-defi-six-days-to-migrate
13. Solana Docs, "Permissioned Tokens with Token ACL (sRFC37)" — https://solana.com/ko/docs/tokenization/token-acl
14. 법률신문, 개정 전자증권법·자본시장법 공포 및 시행 예정 — https://www.lawtimes.co.kr/news/articleViewAmp.html?idxno=218741
15. 법률신문, 토큰증권 하위법규 입법예고 분석 — https://www.lawtimes.co.kr/news/articleView.html?idxno=227967
16. CEO스코어데일리, "부산서 STO 실증 나선 DB증권…" (2026-10-21) — https://www.ceoscoredaily.com/page/view/2026102117281917957
17. IFRS Interpretations Committee, Agenda Paper 2A "Initial accounting for variable payments" (2015-11) — https://www.ifrs.org/content/dam/ifrs/meetings/2015/november/ifrs-ic/ias-16-ias-38-ifric-12-property-plant-and-equipment-intangible-assets/ap2a-initial-accounting-for-variable-payments.pdf
18. 에이치라인해운 국문 브로슈어 — https://www.h-lineshipping.com/wp-content/themes/hline/assets/images/에이치라인해운_브로슈어(국문).pdf
19. 딜사이트, "발 빠른 SK해운·에이치라인…주소지 이전" — https://dealsite.co.kr/articles/157403
20. 파이낸셜뉴스, "흥아해운도 부산 이전 동참" (2026-07-07) — https://www.fnnews.com/news/202607071434234739
21. 뉴시스, "흥아해운, 부산 이전 '4호' 달성" (2026-07-08) — https://www.newsis.com/view/NISX20260707_0003699617
22. 스마트투데이, "DB증권, 부산시 블록체인 특화사업 'STO 플랫폼' 우선협상대상자 선정" (2026-05-11) — https://www.smarttoday.co.kr/ko-kr/articles/107358
23. 문화일보, 한국해양진흥공사 친환경 설비 개량 이차보전·특별보증 — https://www.munhwa.com/article/11403524
24. 공공기관 경영정보 공개시스템(알리오플러스), 한국해양진흥공사 사업 — https://www.alioplus.go.kr/business/bsnBySctList.do?schApbaId=C1119
25. 더밸류뉴스, "DB증권, 부산형 탄소감축 STO 생태계 구축" (2026-08-24) — https://thevaluenews.co.kr/news/200997
26. Hellenic Shipping News, "Norsepower, IINO Lines, and Mizuho Leasing combine to launch groundbreaking rotor sail leasing initiative" — https://www.hellenicshippingnews.com/norsepower-iino-lines-and-mizuho-leasing-combine-to-launch-groundbreaking-rotor-sail-leasing-initiative/
27. GCMD 발표자료, "Unlocking the potential of energy efficiency technologies with FEET" (HKUST, 2026-05-20) — https://ienv.hkust.edu.hk/sites/default/files/Shane%20Balani%20-v2%20-%20HKUST%20Shipping%20Decarbonisation%20Forum%2020%20May%202026.pdf
28. The Loadstar, "GCMD and banks launch financial help to end ship retrofit inertia" — https://theloadstar.com/gcmd-and-banks-launch-financial-help-to-end-ship-retrofit-inertia/
29. Norsepower, 리스 이니셔티브 발표 — https://www.norsepower.com/post/norsepower-iino-lines-and-mizuho-leasing-combine-to-launch-groundbreaking-rotor-sail-leasing-initiative/
30. 해양수산부 소관 재난관리책임기관 지정 고시 별표(한국선급 소재지) — https://www.law.go.kr/LSW/flDownload.do?flSeq=160501275
31. 알리오플러스, 한국해양진흥공사 기관 정보 — https://www.alioplus.go.kr/organization/organByTypeList.do?schApbaId=C1119
32. 법률신문, 토큰증권 제도 개요('분산원장등록주식등') — https://www.lawtimes.co.kr/news/articleView.html?idxno=226152
33. 아시아경제, "DB증권, 부산 블록체인 특화사업 우선협상대상자 선정…탄소감축 STO 플랫폼 추진" (2026-05-11) — https://view.asiae.co.kr/article/2026051110152154942
34. Baird Maritime, "Maersk tanker completes rotor sail propulsion tests" (2019-10-28) — https://www.bairdmaritime.com/amp/story/shipping/tankers/maersk-tanker-completes-rotor-sail-propulsion-tests
35. PortNews, Anemoi·Lloyd's Register Advisory TR Lady 검증 결과 — https://en.portnews.ru/news/379427 · 백서 "Performance Verification of Wind-Assisted Ship Propulsion Systems by On-Off Testing" — https://anemoimarine.com/wp-content/uploads/2025/07/Anemoi-LR-Performance-Verification-Paper.pdf
36. Carjova, Hilmola, Tapaninen, "Economic Feasibility and Operational Performance of Rotor Sails in Maritime Transport", Sustainability 17(13) 5909 (2025-06-26) — https://www.mdpi.com/2071-1050/17/13/5909
37. "AI-based SADA prediction of propulsion performance and energy savings for wind-assisted propulsion vessels", Ships and Offshore Structures (2026) — https://www.tandfonline.com/doi/full/10.1080/17445302.2026.2679696
38. 한국경제, HMM·HD한국조선해양 윙세일 실증 (2026-01-12) — https://www.hankyung.com/article/2026011259741
39. Seatrade Maritime, "HMM inks mega $3.5bn iron ore shipping deal with Vale" (2026-09-08) — https://seatrade-maritime.com/dry-bulk/hmm-inks-mega-3-5bn-iron-ore-shipping-deal-with-vale
40. Cyprus Shipping News, Pan Ocean rotor sail and KR·POS SM joint research (2021-05-28) — https://cyprusshippingnews.com/?p=35058
41. Krohne Digital, FuelCast 데이터셋(선박 3척 운항·환경 데이터, CC BY-NC-ND 4.0) — https://huggingface.co/datasets/krohnedigital/FuelCast · 논문 "FuelCast: Benchmarking Tabular and Temporal Models for Ship Fuel Consumption" — https://arxiv.org/abs/2510.08217
42. Hellenic Shipping News, "Korean shipbuilders push wind-assisted propulsion to decarbonize LNG and container fleets" (2026-10-14) — https://www.hellenicshippingnews.com/korean-shipbuilders-push-wind-assisted-propulsion-to-decarbonize-lng-and-container-fleets/
43. Ship & Bunker, "GCMD-Backed Fund Finances Wind-Assisted Propulsion on Two EPS Ships" (2026-10-20) — https://shipandbunker.com/news/world/406492-gcmd-backed-fund-finances-wind-assisted-propulsion-on-two-eps-ships · Riviera, "New fund backs 'pay-as-you-save' WAP refits on two Eastern Pacific Shipping tankers" (2026-10-20) — https://www.rivieramm.com/news-content-hub/new-fund-backs-pay-as-you-save-wap-refits-on-two-eastern-pacific-shipping-tankers-90310
44. Lloyd's Register, "LR reviews methodology to verify wind-assisted fuel savings" (2026-11-13) — https://www.lr.org/en/knowledge/insights-articles/lr-reviews-methodology-to-verify-wind-assisted-fuel-savings/ · Cyprus Shipping News, FEET 첫 집행과 GCMD 방법(유효 ON/OFF 전환 203회) (2026-10-21) — https://cyprusshippingnews.com/2026/10/21/fund-for-energy-efficiency-technologies-feet-finances-first-two-wind-assisted-projects-with-eastern-pacific-shipping/
45. 블루밍비트, "메리츠證, 11월 선박 조각투자 추진…'내년 토큰증권으로 확대'" (2026-09-29) — https://bloomingbit.io/feed/news/121303
46. Hellenic Shipping News, "Quantifying energy savings from wind-assisted propulsion systems (WAPS): A case study on the Pacific Sentinel" (2025-12) — https://www.hellenicshippingnews.com/quantifying-energy-savings-from-wind-assisted-propulsion-systems-waps-a-case-study-on-the-pacific-sentinel/ · Maritime Executive, "EPS Tanker Studied to Determine Results of Wind-Assisted Propulsion" (2025-12-08) — https://maritime-executive.com/article/eps-tanker-studied-to-determine-results-of-wind-assisted-propulsion · SAFETY4SEA, "GCMD: Wind-assisted propulsion yields 7.2% average energy savings" — https://safety4sea.com/gcmd-wind-assisted-propulsion-yields-7-2-average-energy-savings/
47. Malinin et al., "Shifts 2.0: Extending The Dataset of Real Distributional Shifts" (2022), 화물선 동력 데이터 — https://arxiv.org/abs/2206.15407 · Zenodo — https://zenodo.org/records/7057666
48. Parkes, Camilleri, Hudson, Sobey, "Ship Power Prediction Dataset" (Silverstream 공기윤활장치 장착 대형선, system on/off) — https://service.tib.eu/ldmservice/dataset/ship-power-prediction-dataset · 사용 논문 — https://arxiv.org/pdf/2106.03428
49. SaveSail 근거 문서 — 측정·데이터 처리 설계 선택별 문헌 48건과 시험 결과 — [docs/evidence.md](docs/evidence.md)
50. Hu, Wager, "Switchback Experiments under Geometric Mixing" (2022, 2025 개정) — https://arxiv.org/abs/2209.00197
51. Bojinov, Simchi-Levi, Zhao, "Design and Analysis of Switchback Experiments", *Management Science* 69(7) (2023) — https://arxiv.org/abs/2009.00148
52. Montgomery, Nyhan, Torres, "How Conditioning on Posttreatment Variables Can Ruin Your Experiment and What to Do about It", *AJPS* 62(3) (2018) — https://doi.org/10.1111/ajps.12357
53. Hollis, Campbell, "What is meant by intention to treat analysis?", *BMJ* 319 (1999) — https://doi.org/10.1136/bmj.319.7211.670
54. Gandoin, Garza, "Underestimation of strong wind speeds offshore in ERA5", *Wind Energy Science* 9 (2024) — https://doi.org/10.5194/wes-9-1727-2024
55. Copernicus Marine, MULTIOBS_GLO_PHY_015_003 품질 문서(표층 해류 RMSD 0.16 m/s) — https://catalogue.marine.copernicus.eu/documents/SQO/CMEMS-MOB-SQO-015-003.pdf
56. Interreg North Sea WASP, 노스파워 로터세일 사양(높이 18\~30 m, 평균 소비 전력 15\~35 kW) — https://northsearegion.eu/wasp/our-technologies/flettner-rotor-norsepower/ship-profile-page-copenhagen
57. "A method of intentional derating operation for rotor sails to enhance overall energy efficiency of ships"(로터 전력이 발전기를 저부하로 몰아 주기관 절감을 깎음, TRID 초록) — https://trid.trb.org/View/2743866
58. Roshko, A. (1961), "Experiments on the flow past a circular cylinder at very high Reynolds number", Journal of Fluid Mechanics 10(3) 345–356(레이놀즈수 3.5×10⁶ 이상에서 항력 계수 0.7) — https://resolve.cambridge.org/core/journals/journal-of-fluid-mechanics/article/experiments-on-the-flow-past-a-circular-cylinder-at-very-high-reynolds-number/7859A6C46BF4B0F43F11F52AE1C60150
59. Norsepower 브로슈어(로터 추력을 효율 0.7로 추진 동력 환산, 기울임 기초) — https://www.norsepower.com/app/uploads/2023/08/brochure_ENG_print.pdf
60. Sustainable Ships, 선박 엔진 연료 소비율(최적 부하 155\~225 g/kWh, 저부하에서 크게 증가) — https://sustainable-ships.org/tools/sfc
61. Maritime Executive, Sea Zhoushan 로터 5기, 약 8% 절감·연 CO2 약 3,400톤 감축(노스파워 추정) — https://www.maritime-executive.com/article/vale-tests-flettner-rotor-wind-power-on-giant-ore-carrier · gCaptain, 24 m × 4 m 기울이는 로터 5기 — https://gcaptain.com/newbuild-vale-vloc-revealed-as-bulk-carrier-getting-five-tilting-rotor-sails
62. Adland et al. (2017), "Does fuel efficiency pay? Empirical evidence from the drybulk timecharter market revisited", Transportation Research Part A 95 1–12(선주가 되찾는 몫 보통 14\~27%) — https://ideas.repec.org/a/eee/transa/v95y2017icp1-12.html
63. Carbon War Room · UCL Energy Institute 연구 보고서(Stulgis, Smith, Rehmatulla 외, 2014-06, 용선주가 연료비를 내는 비율 약 70%) — https://core.ac.uk/download/79496017.pdf
64. Sustainable Shipping Initiative, Save As You Sail 금융 모델(효율 수수료, 연속 용선 대응) — https://fr.slideshare.net/forum4thfuture/ssi-workstream-financefinalreport-26544002 · BusinessGreen 보도 — https://www.businessgreen.com/news/2448148/sustainable-shipping-initiative-urges-industry-to-embrace-green-policies-and-clean-technologies
65. Lloyd's List, FEET 구조(ING·DBS 선순위 대출, 일본정책투자은행 선순위 지분, 명목가 소유권 이전) — https://www.lloydslist.com/LL1155580/GCMD-and-lenders-unveil-worlds-first-pay-as-you-save-retrofit-fund · Riviera(최대 100% 선지급, 검증된 연료·규제 절감 연동) — https://www.rivieramm.com/news-content-hub/retrofit-fund-links-repayments-to-fuel-savings-87015
66. CEO스코어데일리, HMM 현금성자산·부채비율(2026-01-07) — https://ceoscoredaily.com/page/view/2026010711004389580
67. 법률신문, 자본시장법·전자증권법 시행령 개정안 입법예고(2026-10-02) — https://www.lawtimes.co.kr/news/articleView.html?idxno=227967
68. 비즈한국, 비금전 신탁수익증권 발행 근거 법안 국회 계류(2026-11-18 세미나) — https://bizhankook.com/articles/sto-security-token-evasion-issuance.html
69. IMO 넷제로 프레임워크 표결 12월 4일 재개, MEPC 85 확인·3분의 2 필요(업계 보도) — https://www.aifiltech.com/en/imo-net-zero-framework-vote-december-2026/ · https://www.esenyeldenizcilik.com/en/blog/imo-mepc-85-net-zero-vote-december-2026

---

> 이 문서는 해커톤 출품을 위한 설계 문서이며 투자 권유가 아니다. 수익률·손실 확률은 명시된 가정에 따른 모의실험 결과이고, 실제 결과와 다를 수 있다.
