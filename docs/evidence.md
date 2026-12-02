# SaveSail 측정·데이터 처리의 근거 (v0.9.7)

SaveSail이 측정과 정산에서 내리는 설계 선택 하나하나를 논문·표준·공개 자료에 대 보고, 문헌이 경고하는 위험을 시뮬레이터에 넣어 다시 시험한 기록이다. 각 항목은 같은 순서로 적는다.

- **하는 것**: 코드와 PRD에 정한 처리
- **근거**: 그 처리를 뒷받침하는 문헌([번호]는 끝의 참고문헌)
- **다른 점·한계**: 문헌과 다르게 하거나 문헌이 아직 답하지 않는 부분
- **시험**: 그 위험을 넣어 돌린 결과. 수치는 `research/lit_check.py`(정직한 캠페인 조건마다 2,000회, PRD 1.3절과 같은 판정)의 출력 `research/results/lit_check.json`에서 읽고, `scripts/check_numbers.py`가 대조한다

v0.9.7에서 제품 아이디어 자체를 다시 점검해 순 절감 정산을 고쳤다(10장). 그 전 점검으로 고친 것은 세 가지다. ① 강풍 안전 예외(C17)가 공개 모델로 추정을 따라 계산하는 지급자에게 뚫렸다. 접은 시간을 추정에 남기는 처리(ITT)로 바꿨다(6장) ② 전환 뒤 제외 구간을 선박의 응답 시간에 맞춰 정하고, 캠페인 중에 잔류 효과를 점검하는 절차를 넣었다(2.3절) ③ 속력 유지 운항 규칙(C11)의 근거와 위반 때 편향 크기를 수치로 남겼다(5.1절).

## 1. 한눈에 보기

| 설계 선택 | 근거 문헌 | 문헌이 경고하는 위험 | 시험 결과 |
|---|---|---|---|
| 무작위 ON/OFF 교대(스위치백) | [1][2][3][4], 업계 ON/OFF 시험 [21][22][23] | 전환 뒤 잔류 효과 | 지연 10분까지 편향 −0.081%p<!--n:lit_check.json:by.tau10.bias:.3f--> 이내, 그 이상은 제외 구간을 늘려 해결 |
| 5블록 중 OFF 1블록 층화 | [5][6] | 세밀 층화의 분산 추정이 보수적이거나 불안정 | 분산 공식 대신 학습 데이터 위약 분포 사용 |
| 기준 모델 입력은 독립 자료 | [24][26][27][28] | 재분석 오차, 강풍 과소 추정 [25] | 속력 오차 0.4 kn, 풍속 오차 2.0 m/s에서도 합격 |
| 속력 유지 운항 규칙 | [12][13][14][19] | 처치 뒤 변수(속력) 보정, 측정 오차로 기울기 희석 | 세일 효과의 10%가 속력으로 가면 편향 −0.099%p<!--n:lit_check.json:by.kappa0_1.bias:.3f-->, 균형 검정이 59.8%<!--n:lit_check.json:by.kappa0_1.speed_flag:.1f*100--> 잡음 |
| 강풍 안전 예외(ITT) | [12][16][5] | 지급자 선택에 따른 제외 | v0.9.5 규칙은 공격 이득 +0.48%<!--n:lit_check.json:by.foldg_g.gain:.2f-->, ITT는 골라 접기 2·5·10% 모두 이득 > 0 비율 0.0%<!--n:lit_check.json:by.fold10_itt.gain_pos:.1f*100--> |
| 축동력 × 엔진 시험 곡선 연료 | [17][29][30][31][32] | 유량계 잡음·조작 | 유량계 잡음 5%에서 합격 |
| 순 절감 정산(세일 전력·정지 저항 공제) | [22][49][50][51][52][53] | ON/OFF가 재는 것은 '멈춘 세일' 대비, 지급자의 이득은 '세일 없는 배' 대비 | v0.9.6 방식이면 세워 두는 세일에서 지급자 손실 97.5%<!--n:net_check.json:by.up.gross_loss_ref:.1f*100-->, 순 절감 정산은 현재 규칙 12개 조건 0%(10장) |
| 하한 정산(97.5%) | [37][38][39] | 절감 불확실성을 무시한 정산 | 효과 0에서 잘못 지급 1.80%<!--n:lit_check.json:by.base_s0.false_pay:.2f*100--> |

## 2. 실험 설계

### 2.1 무작위 ON/OFF 교대

- **하는 것**: 한 척의 배에서 세일을 블록 단위로 켜고 끈다. 일정은 체인에 미리 커밋한 무작위 값으로 정하고, 측정 기간 동안 승무원도 지급자도 바꿀 수 없다(PRD 6.4절).
- **근거**: 같은 단위를 시간에 따라 무작위로 처치하는 설계를 스위치백(time-series experiment)이라 부른다. Bojinov·Simchi-Levi·Zhao는 잔류 효과의 길이를 가정할 때의 최적 설계와 무작위화 기반 추론을 정리했다 [1]. Bojinov·Shephard는 단일 시계열에서 무작위화만으로 정확한 검정을 할 수 있음을 보였다 [3]. Lin·Ding은 시계열 실험에서 처치 효과를 최소제곱 회귀로 일관되게 추정할 수 있음을 보이고 회귀 기반 추론과 설계 기반 추론을 잇는 틀을 냈다 [4]. 업계에서도 DNV 권고 지침이 같은 조건에서 세일을 켜고 끄는 방법을 제안하고 [21], Lloyd's Register가 검증한 Anemoi 방법이 정상 운항 중 ON/OFF 자료를 쓴다 [22]. Werner 등은 풍력 보조선의 실선 검증 절차가 아직 표준으로 모이지 않았다고 지적하고 속력 시운전 검증 방법을 다뤘다 [23].
- **다른 점·한계**: 업계 방법은 ON/OFF 시점을 운항자가 고르거나(조건이 비슷할 때 켜고 끄기) 예측 모델 보정에 쓴다. SaveSail은 시점을 무작위로 고정해, 시점을 고르는 쪽이 결과를 고를 수 없게 한다. 이 차이가 경쟁 방식 비교(README 10장)에서 승무원이 고른 ON/OFF의 효과 0 잘못 지급 16.6%<!--n:compare.json:summary.OCc.false_pay:.1f*100-->와 SaveSail 2.44%<!--n:compare.json:summary.SS.false_pay:.2f*100-->를 가른다.

### 2.2 그룹 층화: 5블록 중 OFF 1블록

- **하는 것**: 3시간 블록 5개(15시간)를 한 그룹으로 묶고, 그룹마다 OFF 블록 하나를 무작위로 고른다. 추정은 그룹마다 ON과 OFF의 실측/예측 비를 맞대는 비의 비 추정량이다.
- **근거**: 층화 무작위 실험은 층 안에서 처치를 배정해 층 사이 변동을 없앤다 [5, 9·10장]. 바다 상태처럼 몇 시간 단위로 변하는 조건을 그룹으로 묶으면 ON과 OFF가 같은 바다를 만난다.
- **다른 점·한계**: 층마다 대조군이 하나뿐인 세밀 층화에서는 표준 분산 추정이 효과의 층간 이질성 때문에 보수적이 된다 [6]. SaveSail은 이 공식을 쓰지 않고, 설치 전 학습 데이터에 같은 무작위 일정을 가상으로 적용한 오차 분포(위약 보정)로 구간을 만든다(4.1절).

### 2.3 전환 뒤 제외 구간과 잔류 효과 점검

- **하는 것**: 블록이 시작된 뒤 첫 15분을 추정과 정산 연료에서 모두 뺀다(C19). v0.9.6부터 제외 길이는 계약 변수다. 시운전 때 세일을 켜고 끄는 계단 시험으로 축동력 응답의 시간 상수 τ를 재서 `max(15분, 3τ)`로 정하고, 3τ가 1시간을 넘으면 6시간 블록을 쓴다. 캠페인 중에는 OFF 블록의 첫 측정 시간과 나머지 시간의 실측/예측 비를 비교하는 점검(t < −3이면 경보)을 돌린다.
- **근거**: Hu·Wager는 잔류 효과가 기하급수로 줄어드는 계에서 표준 스위치백의 오차가 T^(−1/3)로만 줄고, 블록 앞부분을 버리면(burn-in) 거의 T^(−1/2)로 회복됨을 보였다 [2]. Bojinov 등은 잔류 차수를 자료로 추정하는 절차를 제안했다 [1]. 선체의 속력 응답은 전진 방향 운동 방정식 (m + m_a)·dV/dt = T − R(V)로 쓸 수 있다 [44]. R ∝ V²로 선형화하면 시간 상수는 τ = (m + m_a)·V/(2R)이다.
- **우리 계산(가정값)**: 부가 질량 5%, 축동력의 70%가 유효 동력이라 두면 174k m³ LNG선(배수량 11.5만 t, 19.5 kn, 25 MW)은 τ ≈ 5.8분, VLCC(34만 t, 15 kn, 25 MW)는 τ ≈ 10.1분, 캄사르막스(9.5만 t, 13 kn, 8 MW)는 τ ≈ 6.6분이다. 프로펠러 추력이 속력에 따라 줄어드는 효과는 감쇠를 더해 τ를 더 짧게 한다. 실제 값은 배마다 시운전에서 잰다.
- **시험**(세일 효과가 매 전환 뒤 τ분의 1차 지연으로 따라온다고 두고, 분 단위로 계산해 측정 구간 평균을 씀):

| 조건 | 편향 %p | 하한 ≤ 참값 | 투자자 몫 | 점검 경보 |
|---|---|---|---|---|
| 지연 없음 | −0.002<!--n:lit_check.json:by.tau0d.bias:.3f--> | 97.2%<!--n:lit_check.json:by.tau0d.cover:.1f*100--> | 93.7%<!--n:lit_check.json:by.tau0d.pay:.1f*100--> | 0.1%<!--n:lit_check.json:by.tau0d.carry_flag:.1f*100--> |
| 지연 5분, 15분 제외 | −0.014<!--n:lit_check.json:by.tau5.bias:.3f--> | 97.9%<!--n:lit_check.json:by.tau5.cover:.1f*100--> | 93.5%<!--n:lit_check.json:by.tau5.pay:.1f*100--> | 0.1%<!--n:lit_check.json:by.tau5.carry_flag:.1f*100--> |
| 지연 10분, 15분 제외 | −0.081<!--n:lit_check.json:by.tau10.bias:.3f--> | 99.0%<!--n:lit_check.json:by.tau10.cover:.1f*100--> | 92.4%<!--n:lit_check.json:by.tau10.pay:.1f*100--> | 9.3%<!--n:lit_check.json:by.tau10.carry_flag:.1f*100--> |
| 지연 20분, 15분 제외 | −0.321<!--n:lit_check.json:by.tau20.bias:.3f--> | 100.0%<!--n:lit_check.json:by.tau20.cover:.1f*100--> | 88.4%<!--n:lit_check.json:by.tau20.pay:.1f*100--> | 99.8%<!--n:lit_check.json:by.tau20.carry_flag:.1f*100--> |
| 지연 30분, 15분 제외 | −0.618<!--n:lit_check.json:by.tau30.bias:.3f--> | 100.0%<!--n:lit_check.json:by.tau30.cover:.1f*100--> | 83.2%<!--n:lit_check.json:by.tau30.pay:.1f*100--> | 100.0%<!--n:lit_check.json:by.tau30.carry_flag:.1f*100--> |
| 지연 10분, 30분 제외 | −0.027<!--n:lit_check.json:by.tau10_x30.bias:.3f--> | 98.4%<!--n:lit_check.json:by.tau10_x30.cover:.1f*100--> | 93.2%<!--n:lit_check.json:by.tau10_x30.pay:.1f*100--> | 0.7%<!--n:lit_check.json:by.tau10_x30.carry_flag:.1f*100--> |
| 지연 20분, 60분 제외 | −0.048<!--n:lit_check.json:by.tau20_x60.bias:.3f--> | 98.8%<!--n:lit_check.json:by.tau20_x60.cover:.1f*100--> | 92.6%<!--n:lit_check.json:by.tau20_x60.pay:.1f*100--> | 0.4%<!--n:lit_check.json:by.tau20_x60.carry_flag:.1f*100--> |
| 지연 30분, 6시간 블록·90분 제외 | −0.035<!--n:lit_check.json:by.tau30_L6x90.bias:.3f--> | 98.2%<!--n:lit_check.json:by.tau30_L6x90.cover:.1f*100--> | 88.7%<!--n:lit_check.json:by.tau30_L6x90.pay:.1f*100--> | 1.1%<!--n:lit_check.json:by.tau30_L6x90.carry_flag:.1f*100--> |

  해석: 15분 제외는 τ가 10분 이하일 때 편향 기준(±0.10%p) 안에 든다. τ가 20분이면 편향이 기준의 3배가 넘지만, 그때는 캠페인 점검이 거의 언제나 경보를 낸다. 제외를 3τ로 늘리면 기준 안으로 돌아온다. 지연이 없을 때 60분 제외의 투자자 몫은 93.3%<!--n:lit_check.json:by.x60.pay:.1f*100-->로 15분 제외(93.6%<!--n:lit_check.json:by.base.pay:.1f*100-->)와 거의 같다. 6시간 블록·90분 제외는 89.3%<!--n:lit_check.json:by.L6x90.pay:.1f*100-->로 4%p 남짓 줄어서, τ가 20분을 넘는 배에만 쓴다.
- **검증기 구현**: 검증기는 매 기간 같은 통계를 계산해 보고서 `tests.carryover`에 남긴다. 경보면 그 기간의 누적 추정과 위약 보정에서 블록 첫 시간을 통째로 빼고, 누적 재정산이 지난 기간을 다시 매긴다. 합성 데이터에서 OFF 첫 시간에 3% 잔류를 넣으면 대책 없이 추정이 669→594 bps로 깎이고, 대책을 적용하면 676 bps(정직한 자료 669 bps)로 돌아온다(`offchain/tests/test_offchain.py::test_carryover_alarm_lengthens_exclusion`). 정직한 자료에서는 통계가 표준정규를 따른다(세 가지 선박·기후 설정 각 300회, 평균 −0.04\~0.01, 경보 0회).
- **다른 점·한계**: 시뮬레이터는 1시간 단위라 분 단위 응답을 평균으로 넣었다. 승무원이 속력을 손으로 맞추면 엔진 부하의 응답이 선체보다 훨씬 늦을 수 있다. 그래서 C11 운항 규칙(5.1절)은 자동 속력 유지를 요구하고, 늦은 응답은 위 점검이 잡는다.

### 2.4 블록 길이

- **하는 것**: 3시간 블록(C19, R8 실험).
- **근거**: 블록이 잔류 길이보다 충분히 길어야 하고 [1][2], 짧을수록 같은 기간에 그룹이 많아져 분산이 준다. R8 실험에서 3시간 블록의 오차가 6시간보다 작았다(PRD C19). τ가 길면 2.3절 규칙대로 6시간으로 늘린다.

## 3. 추정

### 3.1 비의 비 추정량

- **하는 것**: 절감률 = 1 − (ON 실측/ON 예측) ÷ (OFF 실측/OFF 예측), 그룹 합으로 계산한다.
- **근거**: 비 추정량은 표본조사의 표준 도구다(Cochran, *Sampling Techniques*, 3판, 1977, 6장). 예측으로 나눈 뒤의 비는 날씨·흘수 차이를 줄이고, ON과 OFF의 비를 맞대면 모델의 수준 오차(오염, 계측 눈금)가 지워진다.
- **다른 점·한계**: 비 추정량의 작은 표본 편향은 그룹 수(캠페인 240그룹)에서 무시할 수준이며, 이는 정직한 캠페인 편향(기준 조건 −0.002%p<!--n:lit_check.json:by.tau0d.bias:.3f-->)으로 확인된다.

### 3.2 기준 모델

- **하는 것**: 로그 연료를 로그 속력·흘수와 맞바람 성분·파고의 자연 3차 스플라인으로 맞춘다(매듭은 학습 자료 분위수) [46].
- **근거**: ISO 19030-2는 같은 배를 시간에 따라 비교하는 표준 방법으로, 속력-출력 기준 곡선과 필터링·기준 조건을 쓴다 [17]. 운항 자료 기반 출력 예측은 신경망이 표준 회귀와 비슷하게 오차 10% 미만이라는 보고가 있다 [33]. 축 회전수·토크 계측은 비교적 믿을 만하고, 성능 변화는 출력 요구 변화로 나타내는 것이 권장된다 [34].
- **다른 점·한계**: 모델 오차는 크지만, 무작위 배정에서는 ON과 OFF가 같은 오차를 나눠 가지므로 오차가 편향이 아니라 분산이 된다. 그래서 모델 정확도보다 무작위 배정이 결과를 좌우한다. 오차가 배정과 함께 움직이는 경우(속력이 세일에 반응할 때)는 5.1절.

### 3.3 교차 적합

- **하는 것**: 학습 자료를 연속한 그룹 묶음 5개로 나눠, 각 묶음의 예측은 나머지 묶음으로 맞춘 모델로 만든다(C9, C28).
- **근거**: 표본 분할과 교차 적합은 같은 자료로 모델을 맞추고 평가할 때 생기는 과적합 편향을 없앤다 [7]. 연속 묶음으로 나누는 것은 시계열 자기상관이 묶음 경계를 넘어 새지 않게 하려는 것이다.

### 3.4 독립 입력: AIS 속력 + 해류 재분석, 기상 재분석

- **하는 것**: 기준 모델의 속력은 검증기관이 받은 AIS 대지속력에 해류 재분석을 보정한 값, 바람·파고는 공개 재분석을 쓴다(C20). 선박이 보고하는 값은 교차 대조에만 쓴다.
- **근거**: ERA5는 1시간 간격, 31 km 해상도의 전 지구 재분석이다 [24]. 위성 산란계·부이와 비교한 검증을 인용한 연구에서 ERA5 풍속은 평균 편향을 뺀 RMSE 약 1 m/s, 유의파고는 부이 대비 RMSE 0.325 m다 [45]. Copernicus 해양 다중관측 해류는 표층 RMSD 0.16 m/s(성분별)다 [26]. 대수속력의 작은 오차가 출력의 세제곱 관계로 커진다는 점이 성능 분석의 핵심 위험으로 꼽힌다 [27][28].
- **다른 점·한계**: ERA5는 해상 강풍(약 10 m/s 이상)을 과소 추정한다 [25]. 해류 0.16 m/s는 약 0.31 kn로, 기존 시뮬레이터 가정(0.2 kn)보다 크다.
- **시험**:

| 조건 | 편향 %p | 하한 ≤ 참값 | 투자자 몫 | 효과 0 지급 |
|---|---|---|---|---|
| 독립 속력 오차 0.31 kn(해류 RMSD 반영) | 0.004<!--n:lit_check.json:by.vsd0_31.bias:.3f--> | 97.1%<!--n:lit_check.json:by.vsd0_31.cover:.1f*100--> | 93.5%<!--n:lit_check.json:by.vsd0_31.pay:.1f*100--> | 2.95%<!--n:lit_check.json:by.vsd0_31_s0.false_pay:.2f*100--> |
| 독립 속력 오차 0.4 kn | −0.004<!--n:lit_check.json:by.vsd0_4.bias:.3f--> | 97.7%<!--n:lit_check.json:by.vsd0_4.cover:.1f*100--> | 93.2%<!--n:lit_check.json:by.vsd0_4.pay:.1f*100--> | 2.70%<!--n:lit_check.json:by.vsd0_4_s0.false_pay:.2f*100--> |
| 재분석 풍속 오차 2.0 m/s | −0.004<!--n:lit_check.json:by.usd2.bias:.3f--> | 97.0%<!--n:lit_check.json:by.usd2.cover:.1f*100--> | 93.6%<!--n:lit_check.json:by.usd2.pay:.1f*100--> | 2.35%<!--n:lit_check.json:by.usd2_s0.false_pay:.2f*100--> |

  해석: 입력 오차가 커져도 편향이 생기지 않는다. 무작위 배정에서 입력 오차는 ON과 OFF에 똑같이 들어가기 때문이다. 강풍 과소 추정은 v0.9.5의 안전 예외 판정을 흔들었고, 6장에서 다룬다.

### 3.5 연료: 축동력 × 엔진 시험 곡선

- **하는 것**: 추정의 연료는 봉인 토크미터 축동력에 엔진 시험 곡선 연료 소비율을 곱해 유량계 눈금에 맞춘 값이다(C22). 유량계는 연료/축동력 균형과 항차 수급 대조에 쓴다.
- **근거**: ISO 19030-2는 전달 동력을 축 토크·회전수로 구하고, 토크 계측이 없으면 엔진별 연료 소비율 기준 곡선으로 제동 동력을 구한다 [17]. 시운전 출력 성능의 확장 불확도는 95%에서 약 ±1.4%이고 대부분이 축동력 계측에서 온다는 분석이 있다 [29]. IMO가 의뢰한 연료 계측 불확도 연구는 급유 확인서·탱크 측정·유량계 방법을 비교했고 [30], IMarEST 제출 문서는 탱크 측정과 유량계 방법의 차이가 ±5%를 넘지 않았다고 보고했다 [31]. EU MRV 규정은 이 방법들을 허용 계측 방법으로 나열한다 [32].
- **시험**: 토크미터 잡음 1%에서 편향 −0.020%p<!--n:lit_check.json:by.sdq1.bias:.3f-->·투자자 몫 93.4%<!--n:lit_check.json:by.sdq1.pay:.1f*100-->, 유량계 잡음 5%에서 편향 −0.009%p<!--n:lit_check.json:by.sdm5.bias:.3f-->·조작 경보 0.80%<!--n:lit_check.json:by.sdm5.det:.2f*100-->(효과 0 지급 2.95%<!--n:lit_check.json:by.sdm5_s0.false_pay:.2f*100-->).

### 3.6 선체 오염

- **하는 것**: 오염은 OFF 블록과 같은 그룹 안에서 지워진다. 15시간 동안 오염은 거의 변하지 않는다.
- **근거**: 점액질만으로도 축동력이 21%, 단단한 부착물은 86%까지 늘 수 있고(Schultz 2007, [35]에서 인용), 청소 뒤 300일에 해당하는 합성 자료에서 평균 20.5% 출력 증가를 보인 분석도 있다 [36].
- **시험**: 오염 연 10%(기준 가정의 3배 이상)에서 편향 0.001%p<!--n:lit_check.json:by.foul10.bias:.3f-->, 설치 때 선체 청소까지 겹쳐도 −0.003%p<!--n:lit_check.json:by.foul10_dock.bias:.3f-->. 전후 비교는 같은 오염에서 크게 흔들린다(README 10장).

## 4. 불확실성과 정산

### 4.1 위약 보정 구간

- **하는 것**: 설치 전 학습 데이터에 캠페인과 같은 무작위 일정을 1,000번 가상 적용해 추정 오차 분포를 얻고, 그 97.5% 분위로 하한을 만든다(C9, C23).
- **근거**: 무작위화 추론은 처치 배정 분포 자체에서 오차 분포를 얻는다 [3][5, 5·6장]. 위약 보정은 처치가 없는 자료에서 같은 배정을 되풀이해 그 분포를 직접 재는 방식이다.
- **다른 점·한계**: 학습 기간과 캠페인의 잡음 수준이 다를 수 있어, 캠페인 OFF 블록에서 잡음 수준을 재 분포를 늘이거나 줄인다(C25). 수준의 표본 오차는 Newey–West 표준오차 [8]로 반영한다.

### 4.2 신조선 모드의 설계 기반 분산

- **하는 것**: 학습 자료가 없는 배는 캠페인 OFF 블록으로 모델을 맞추고, OFF 자리를 바꿀 때의 분산(세미베리오그램)과 Satterthwaite 자유도로 구간을 만든다(C28).
- **근거**: 분산 성분의 선형 결합을 카이제곱으로 근사하는 Satterthwaite 방법 [10], 세밀 층화의 분산 추정 [6].

### 4.3 블록 부트스트랩(비교 방식)

- **하는 것**: 경쟁 방식 재구성과 옛 판(v1)의 구간에 연속 그룹 블록 부트스트랩을 썼다.
- **근거**: Künsch의 이동 블록 부트스트랩은 정상 시계열에서 블록을 다시 뽑아 의존성을 보존한다 [9].

### 4.4 하한 정산과 판정 검정

- **하는 것**: 지급은 절감 추정치가 아니라 97.5% 하한으로 한다. 시뮬레이션 판정은 조건마다 단측 이항 검정(α = 0.1%)이다.
- **근거**: 성과 연동 에너지 계약의 측정·검증 지침은 절감의 불확실성을 정량화하도록 요구한다. ASHRAE Guideline 14는 68% 신뢰수준에서 ±50% 이내를 요구하고 [37], LBNL 지침은 모델 적합 기준(CV(RMSE) 25% 미만, NMBE 0.5% 미만)을 제안한다 [38]. 미국 연방 FEMP 지침은 IPMVP 옵션 A\~D로 절감 결정 방식을 나눈다 [39]. 1980년대 공유 절감 계약은 기대 절감이 나오지 않아 사업자 신용까지 흔들렸다 [40]. 판정의 이항 검정은 Clopper–Pearson 정확 구간 [11]과 같은 이항 분포를 쓴다.
- **다른 점·한계**: SaveSail의 기준은 이 지침보다 훨씬 엄격하다(97.5% 하한, 효과 0에서 잘못 지급 2.5% 이하). 비용은 투자자 몫(하한/참값)이다: 기준 조건 93.7%<!--n:lit_check.json:by.tau0d.pay:.1f*100-->.

## 5. 품질 검사와 조작 탐지

### 5.1 공변량 균형 검정과 속력 유지 운항 규칙

- **하는 것**: 기준 모델 입력(속력·흘수·맞바람·파고)과 보고값−독립값 차이의 ON/OFF 균형을 Newey–West 표준오차로 검정한다(C11). 운항 규칙: 캠페인 중에는 세일 상태와 상관없이 계획 속력을 유지하고, 세일 효과는 엔진 부하 감소로 나타나게 한다.
- **근거**: 깨끗한 무작위 실험에서 균형 검정은 해롭다는 비판이 있다 [15]. 같은 문헌은 배정이 구현 실수나 이탈로 망가졌을 때는 균형 검정이 중요한 도구라고 본다. SaveSail의 검정은 바로 그 경우, 한 당사자가 배정을 거스르는 행동(OFF에서 속력 낮추기, 보고값 바꾸기)을 잡는 데 쓴다. 표준 균형 검정은 과잉 기각하기 쉬워 [48], 정직한 운항의 경보율을 따로 1% 이하로 시험한다(M8-3).
  속력 유지 규칙의 근거는 세 가지다. ① 처치가 영향을 준 변수(세일 때문에 빨라진 속력)로 보정하면 효과 추정이 왜곡된다 [12][13]. ② 측정 오차가 있는 공변량은 회귀 기울기를 0 쪽으로 희석한다 [14]. 기준 모델의 속력 탄성이 희석되면, ON이 빠를 때 예측이 실제 무세일 연료보다 낮아 절감이 작게 나온다. ③ IMO의 혁신 기술 효과 산정은 EEDI·EEXI의 기준 속력(Vref)에서 기술의 유효 동력으로 계산하고 [19], 세일 제조사는 남는 추력을 엔진 출력을 줄이는 데(연료 절감) 쓰거나 속력을 올리는 데 쓴다고 설명한다 [43]. SaveSail이 사고파는 것은 앞쪽이다.
- **시험**(세일 효과 중 κ만큼이 연료 대신 속력으로 나타남; κ = 1은 출력 일정 운항):

| κ | 편향 %p | 속력 균형 경보 | 투자자 몫 |
|---|---|---|---|
| 0.05 | −0.042<!--n:lit_check.json:by.kappa0_05.bias:.3f--> | 5.9%<!--n:lit_check.json:by.kappa0_05.speed_flag:.1f*100--> | 93.1%<!--n:lit_check.json:by.kappa0_05.pay:.1f*100--> |
| 0.1 | −0.099<!--n:lit_check.json:by.kappa0_1.bias:.3f--> | 59.8%<!--n:lit_check.json:by.kappa0_1.speed_flag:.1f*100--> | 92.3%<!--n:lit_check.json:by.kappa0_1.pay:.1f*100--> |
| 0.25 | −0.222<!--n:lit_check.json:by.kappa0_25.bias:.3f--> | 100.0%<!--n:lit_check.json:by.kappa0_25.speed_flag:.1f*100--> | 90.5%<!--n:lit_check.json:by.kappa0_25.pay:.1f*100--> |
| 0.5 | −0.439<!--n:lit_check.json:by.kappa0_5.bias:.3f--> | 100.0%<!--n:lit_check.json:by.kappa0_5.speed_flag:.1f*100--> | 87.6%<!--n:lit_check.json:by.kappa0_5.pay:.1f*100--> |
| 1(출력 일정) | −1.077<!--n:lit_check.json:by.kappa1.bias:.3f--> | 100.0%<!--n:lit_check.json:by.kappa1.speed_flag:.1f*100--> | 79.6%<!--n:lit_check.json:by.kappa1.pay:.1f*100--> |

  해석: 속력 반응이 있으면 편향은 언제나 음수(지급자에게 유리)이고 크기는 속력 차이에 비례한다. 지급자가 ON 블록에서 일부러 빨리 달려도 같은 방향으로 이득을 보므로, 정직한 출력 일정 운항과 조작을 구별할 수 없다. 그래서 규칙(속력 유지)과 검정(위반이면 위반 정산)이 필요하다. κ ≥ 0.25면 검정이 사실상 언제나 잡고, κ = 0.05의 편향은 기준 안이다.
- **다른 점·한계**: 정직하지만 속력을 손으로 맞추는 배는 작은 κ로 경보를 받을 수 있다. 운항 요건으로 자동 속력 유지(엔진 부하 조정)를 요구한다. 검증기관이 기간 중간에 균형 통계를 공개해 승무원이 미리 고치게 하는 절차는 제안 단계이고 아직 구현하지 않았다.

### 5.2 연료/축동력 균형과 항차 수급

- **하는 것**: 유량계 연료 ÷ 축동력 환산 연료의 ON/OFF 균형, 항차 총 연료와 급유 확인서 대조(C13).
- **근거**: 급유 확인서와 탱크 측정, 유량계는 MRV의 허용 방법이고 [32], 방법 간 차이의 크기는 [30][31]이 보고했다.

## 6. 강풍 안전 예외(C17) — v0.9.6에서 고침

- **문제**: v0.9.5 규칙은 선박 풍속계 ≥ 17.2 m/s와 재분석 ≥ 13.9 m/s가 함께 확인된 접기를 정상 정산하고, 그 그룹을 추정에서 뺐다. 추정에서 무엇을 뺄지를 지급자의 행동(접기)이 정하므로, 처치 뒤 기준으로 표본을 고르는 구조다 [12]. 기준 모델과 입력은 공개되므로 지급자는 그룹마다 추정에 미칠 영향을 계산할 수 있다. 재분석이 강풍을 확인하는 ON 블록에서 풍속계를 꾸며 접으면 원하는 그룹을 뺄 수 있다.
- **시험**(이득 = 하한 하락으로 덜 내는 몫 − 세일을 접어 더 태운 연료, ON 연료 대비 %):

| 규칙·공격 | 추정 변화 %p | 더 태운 연료 % | 지급자 평균 이득 % | 이득 > 0 비율 |
|---|---|---|---|---|
| v0.9.5, 예보로 그룹 5% 고름 | −0.327<!--n:lit_check.json:by.fold5_g.dr:.3f--> | 0.402<!--n:lit_check.json:by.fold5_g.fold_fuel:.3f--> | −0.155<!--n:lit_check.json:by.fold5_g.gain:.3f--> | 2.8%<!--n:lit_check.json:by.fold5_g.gain_pos:.1f*100--> |
| v0.9.5, OFF 잔차로 그룹 5% 고름 | −0.272<!--n:lit_check.json:by.fold5o_g.dr:.3f--> | 0.321<!--n:lit_check.json:by.fold5o_g.fold_fuel:.3f--> | −0.123<!--n:lit_check.json:by.fold5o_g.gain:.3f--> | 6.7%<!--n:lit_check.json:by.fold5o_g.gain_pos:.1f*100--> |
| v0.9.5, 공개 모델로 이득 나는 그룹 모두 | −1.244<!--n:lit_check.json:by.foldg_g.dr:.3f--> | 0.492<!--n:lit_check.json:by.foldg_g.fold_fuel:.3f--> | 0.483<!--n:lit_check.json:by.foldg_g.gain:.3f--> | 99.9%<!--n:lit_check.json:by.foldg_g.gain_pos:.1f*100--> |
| v0.9.6 ITT, 효과 큰 ON 블록 5% 접기 | −0.990<!--n:lit_check.json:by.fold5_itt.dr:.3f--> | 0.990<!--n:lit_check.json:by.fold5_itt.fold_fuel:.3f--> | −0.243<!--n:lit_check.json:by.fold5_itt.gain:.3f--> | 0.0%<!--n:lit_check.json:by.fold5_itt.gain_pos:.1f*100--> |
| v0.9.6 ITT, 효과 큰 ON 블록 10% 접기 | −1.801<!--n:lit_check.json:by.fold10_itt.dr:.3f--> | 1.802<!--n:lit_check.json:by.fold10_itt.fold_fuel:.3f--> | −0.431<!--n:lit_check.json:by.fold10_itt.gain:.3f--> | 0.0%<!--n:lit_check.json:by.fold10_itt.gain_pos:.1f*100--> |

  v0.9.5 규칙에는 두 번째 문제도 있었다. 재분석 확인이 안 된 접기는 거부와 같게 세는데, 거부 상한이 기간당 사실상 0회라 한 번이면 그 기간 전체가 위반 정산이 된다. 정직한 선장이 풍속계로 접어도 재분석이 확인하지 못해 상한을 넘는 30그룹 기간이 2.7%<!--n:lit_check.json:by.storm_g.period_hit:.1f*100-->였고, ERA5의 강풍 과소 추정 [25]을 10%·20%로 넣으면 7.3%<!--n:lit_check.json:by.storm_g_hib10.period_hit:.1f*100-->·16.3%<!--n:lit_check.json:by.storm_g_hib20.period_hit:.1f*100-->로 늘었다. 안전 판단에 돈이 걸리지 않게 하려던 규칙이 오히려 압력을 만든 것이다.
- **고친 규칙(v0.9.6, ITT)**: 선장은 언제든 접는다. 접은 시간도 지시상 ON 시간으로 추정에 그대로 남긴다(intention to treat). 무작위로 배정된 대로 비교하는 임상시험의 분석 원칙으로, 계획대로 처치받은 경우의 효과가 아니라 처치 정책을 바꿨을 때의 실제 효과를 준다 [16]. 비순응이 있어도 배정의 효과는 무작위화만으로 식별된다 [5, 6부]. 이렇게 하면 ① 지급자의 선택으로 빠지는 시간이 없어 고르는 이득이 사라지고 ② 접기는 실제 절감만 없앤다. 지급자는 잃은 절감의 φ = 0.785만큼만 덜 내므로 접어서 이득을 볼 수 없다 ③ 재분석 확인이 필요 없어 강풍 과소 추정이 정산을 건드리지 않는다. 검증기는 접기를 보고서(`safety_folds`)에 기록만 한다.
- **시험**: ITT 정직한 강풍 캠페인 편향 −0.003%p<!--n:lit_check.json:by.storm.bias:.3f-->, 하한 ≤ 참값 97.8%<!--n:lit_check.json:by.storm.cover:.1f*100-->, 투자자 몫 93.0%<!--n:lit_check.json:by.storm.pay:.1f*100-->(v0.9.5 규칙 93.2%<!--n:lit_check.json:by.storm_g.pay:.1f*100-->), 효과 0 지급 3.25%<!--n:lit_check.json:by.storm_s0.false_pay:.2f*100-->, 신조선 모드 편향 −0.009%p<!--n:lit_check.json:by.storm_newbuild.bias:.3f-->. 격자 A\~D·NA\~ND의 강풍 시나리오(M6-3)도 같은 시드로 다시 돌렸다(README 5장).
- **기각한 대안**: 재분석 풍속이 기준을 넘는 블록을 ON·OFF 가리지 않고 빼는 규칙도 시험했다. 제외는 지급자가 건드릴 수 없지만, OFF 블록이 빠진 그룹의 바람 센 ON 시간이 추정에서 빠져 편향이 −0.263%p<!--n:lit_check.json:by.storm_b.bias:.3f-->(13.9 m/s 기준)·−0.315%p<!--n:lit_check.json:by.storm_b11.bias:.3f-->(11.0 m/s)로 기준을 넘었다.
- **한계와 비용**: ITT에서는 강풍으로 접은 시간의 절감이 0으로 정산되므로 투자자가 접기 위험을 진다. 시뮬레이션 기후(풍속계 17.2 m/s에서 접음)에서 ON 블록의 4.4%<!--n:lit_check.json:by.storm.fold_share:.1f*100-->가 접히는데, 접히는 블록이 바람이 가장 센 블록이라 절감은 9.9%<!--n:fold_econ.json:sim_loss:.1f*100-->가 사라진다(`research/fold_econ.py`, 같은 시드 400회). 이 손실을 금융 모형에 넣으면 같은 φ 0.785에서 후순위 IRR 중앙값이 12.02%<!--n:fold_econ.json:by.same_phi_0_flat750.junior_irr_med:.2f-->→8.86%<!--n:fold_econ.json:by.same_phi_99_flat750.junior_irr_med:.2f-->로 내려가고, IRR 12%를 맞추는 φ는 0.933<!--n:fold_econ.json:by.resolved_99_flat750.phi:.3f-->이다(F1 기준 0.95 이하). 그때 지급자 NPV 평균은 358.7<!--n:fold_econ.json:by.same_phi_0_flat750.payer_npv_mean:.1f-->→268.9<!--n:fold_econ.json:by.resolved_99_flat750.payer_npv_mean:.1f-->만 달러이고 손실 확률은 0%다. 접기 손실 3%·5%에서는 φ 0.867<!--n:fold_econ.json:by.resolved_30_flat750.phi:.3f-->·0.885<!--n:fold_econ.json:by.resolved_50_flat750.phi:.3f-->다. 계약마다 항로의 접기 빈도로 φ를 정한다. v0.9.5 규칙은 이 손실을 지급자에게 지웠지만, 그 대가로 골라 접기에 뚫렸다.

## 7. ISO 19030과의 차이

| 항목 | ISO 19030 [17][18] | SaveSail |
|---|---|---|
| 비교 대상 | 같은 배의 과거(기준 기간)와 현재 | 같은 배의 같은 시기, 무작위 ON/OFF |
| 필터링 | 자료 준비·필터링·이상치 제거와 기준 조건 [17]. 성능 분석 연구는 가속·감속·항로 이탈·얕은 물 구간을 거른다 [28] | 거르지 않음(결측과 항차 경계만). 처치 뒤 기준으로 고르는 처리 자체가 편향 경로가 되기 때문 [12] |
| 정확도 | 표준이 지표별 기대 정확도를 안내 | 조건마다 2,000회 시뮬레이션으로 편향·포함률 판정 |
| 풍력 보조 | 고정 피치 프로펠러 선박의 선체·프로펠러 성능용. 풍력 보조 평가에는 쓰기 어렵다는 지적 [22] | 세일 자체가 처치 |

## 8. 금융 가정의 근거

- 연료 가격 경로는 평균 회귀 과정으로 만든다. 원자재 가격의 평균 회귀와 단기·장기 2요인 모형이 표준적 근거다 [41][42].
- 성과 연동 정산의 역사적 실패(기대 절감 미달로 사업자 신용 훼손)는 [40]에 정리돼 있고, SaveSail이 하한 정산과 누적 재정산을 쓰는 이유다.

## 10. 순 절감 정산(C30\~C33) — v0.9.7에서 고침

- **하는 것**: 정산은 ON/OFF로 잰 절감의 하한에서 ① 봉인 급전 계량기가 잰 세일 전력의 발전기 연료 ② 세워 둔 세일의 공기 저항 연료를 뺀 순 절감으로 한다. 저항은 멈춘 원기둥의 항력이 겉보기 바람 방향으로 작용한다고 보고, 배 진행 방향 성분 `0.5 ρ C_d A V_a (U cos θ + V)`에 배 속력을 곱해 추진 효율로 나눈 축동력을 엔진 시험 곡선으로 연료로 바꾼다. 바람은 재분석, 속력은 AIS 값이다. 저항 계수·추진 효율·발전기 연료 소비율은 계약에 범위로 고정하고 하한에는 지급자에게 유리한 끝을 쓴다. 기울일 수 있는 세일은 OFF 블록에서 눕혀(제어기 `LOW`) 저항 공제가 없다.
- **근거**: Anemoi와 Lloyd's Register의 검증 문서는 로터를 돌리는 전력을 측정해 순 절감 계산에 넣고, 멈춘 로터의 항력도 계산에 넣어야 하며, 로터를 끈 'OFF'와 장치가 없는 '기준'을 구분한다 [22]. 노스파워 로터의 평균 소비 전력은 기당 15\~35 kW다 [49]. 로터 전력이 발전기를 비효율적인 저부하로 몰아 주기관 쪽 절감을 깎을 수 있다는 연구가 있다 [50]. 고레이놀즈수(3.5×10⁶ 이상) 원기둥의 항력 계수는 0.7에서 일정해진다 [51]. 노스파워는 로터 추력을 효율 0.7로 추진 동력에 환산하고, 기울임 기초를 선택 사양으로 둔다 [52]. 선박 엔진 연료 소비율은 최적 부하에서 155\~225 g/kWh이고 저부하에서 크게 오른다 [53].
- **다른 점·한계**: 끝이 막힌 유한 길이 로터의 항력 계수는 2차원 원기둥보다 작을 수 있어 0.7을 상한으로 둔다. 데모 범위 0.40\~0.70의 하한, 추진 효율 범위 0.65\~0.75, 발전기 연료 소비율 범위 0.195\~0.235 kg/kWh는 가정이다. 실제 계약은 제조사 풍동·CFD 값을 선급이 검토해 범위를 좁혀야 투자자 몫이 오른다. 저항 계수를 OFF 블록 잔차에서 직접 추정하는 방법은 3,600시간에 표준오차가 범위보다 커서 쓰지 않았다.
- **시험**(`research/net_check.py`, 조건마다 캠페인 400회, 각 배의 참값은 범위 안에서 무작위): 현재 규칙 12개 조건 모두 지급자 손실 0%, 순 하한이 지급자 실제 이득을 넘는 비율 최대 0.25%<!--n:net_check.json:by.tilt_s0.over:.2f*100-->. 같은 캠페인을 v0.9.6처럼 총 절감으로 정산하면 지급 기준이 실제 이득의 1.19<!--n:net_check.json:by.tilt.gross_ratio:.2f-->\~1.62<!--n:net_check.json:by.up_kw175.gross_ratio:.2f-->배였다. 참 저항 계수가 범위를 넘는 0.85여도 순 하한 초과 1.5%<!--n:net_check.json:by.up_cd085.over:.1f*100-->, 지급자 손실 0%다. 기울이는 세일을 세워 두고 눕혔다고 거짓 기록하는 경우만 지급자 손실 14.0%<!--n:net_check.json:by.tilt_forged.payer_loss:.1f*100-->로 남아 신뢰 가정으로 공시한다.
- **함께 고친 것**: 정산 ON 연료가 전환 없는 블록의 첫 15분까지 빼서 8.3%가 빠지던 것을 전환 직후만 빼도록(C31). 세일 상태 증거를 제조사 제어기 하나에서 봉인 계량기와의 대조로(C32). 신고 없는 ON 블록 정지는 하한 절감률로 돌린 것처럼 정산(C33).

## 9. 남은 한계

1. 실선박 ON/OFF 무작위 자료가 아직 없다. 공개 실선박 자료(FuelCast)는 세일이 없는 배에 효과를 넣어 시험했다(README 10장). 선사 협조로 실제 무작위 캠페인이 필요하다.
2. 전환 시간 상수 τ는 가정값 계산이다. 시운전 계단 시험으로 배마다 재야 한다.
3. 기상 재분석 오차는 해역·계절마다 다르다. 0.4 kn·2.0 m/s까지는 시험했지만 극단 해역(적도 해류, 열대 저기압)은 시험하지 않았다.
4. 속력 반응이 있는 배(출력·회전수 일정 운항)는 규칙 위반으로 다룬다. 운항 관행상 자동 속력 유지가 없는 배는 계약 전에 장비를 갖춰야 한다.
5. ITT는 접기 위험을 투자자에게 넘긴다. 시뮬레이션 기후의 9.9% 손실은 북대서양 겨울에 가까운 바람 조건 기준이라 항로마다 다르다. 항로별 접기 빈도 자료가 쌓이면 φ에 반영한다.
6. 문헌 위험은 하나씩만 넣어 시험했다. 여러 위험이 겹칠 때의 상호작용은 시험하지 않았다.
7. 순 절감 공제의 범위(정지 세일 저항 계수·추진 효율·발전기 연료 소비율)는 데모 가정이다. 실제 값은 제조사 시험과 선급 검토로 정해야 한다(10장).

## 참고문헌

1. Bojinov, I., Simchi-Levi, D., Zhao, J. (2023). Design and Analysis of Switchback Experiments. *Management Science* 69(7), 3759–3777. https://arxiv.org/abs/2009.00148
2. Hu, Y., Wager, S. (2022, 2025 개정). Switchback Experiments under Geometric Mixing. https://arxiv.org/abs/2209.00197
3. Bojinov, I., Shephard, N. (2019). Time Series Experiments and Causal Estimands: Exact Randomization Tests and Trading. *JASA* 114, 1665–1682. https://arxiv.org/abs/1706.07840
4. Lin, Z., Ding, P. (2025). Unifying regression-based and design-based causal inference in time-series experiments. https://arxiv.org/abs/2510.22864
5. Imbens, G. W., Rubin, D. B. (2015). *Causal Inference for Statistics, Social, and Biomedical Sciences*. Cambridge University Press. https://doi.org/10.1017/CBO9781139025751
6. Fogarty, C. B. (2018). On mitigating the analytical limitations of finely stratified experiments. *JRSS B* 80(5), 1035–1056. https://doi.org/10.1111/rssb.12290
7. Chernozhukov, V. et al. (2018). Double/debiased machine learning for treatment and structural parameters. *Econometrics Journal* 21(1), C1–C68. https://doi.org/10.1111/ectj.12097
8. Newey, W. K., West, K. D. (1987). A Simple, Positive Semi-Definite, Heteroskedasticity and Autocorrelation Consistent Covariance Matrix. *Econometrica* 55(3), 703–708. https://www.jstor.org/stable/1913610
9. Künsch, H. R. (1989). The Jackknife and the Bootstrap for General Stationary Observations. *Annals of Statistics* 17(3), 1217–1241. https://doi.org/10.1214/aos/1176347265
10. Satterthwaite, F. E. (1946). An Approximate Distribution of Estimates of Variance Components. *Biometrics Bulletin* 2(6), 110–114. https://doi.org/10.2307/3002019
11. Clopper, C. J., Pearson, E. S. (1934). The use of confidence or fiducial limits illustrated in the case of the binomial. *Biometrika* 26(4), 404–413. https://doi.org/10.1093/biomet/26.4.404
12. Montgomery, J. M., Nyhan, B., Torres, M. (2018). How Conditioning on Posttreatment Variables Can Ruin Your Experiment and What to Do about It. *AJPS* 62(3), 760–775. https://doi.org/10.1111/ajps.12357
13. Rosenbaum, P. R. (1984). The Consequences of Adjustment for a Concomitant Variable That Has Been Affected by the Treatment. *JRSS A* 147(5), 656–666. https://doi.org/10.2307/2981697
14. Carroll, R. J., Ruppert, D., Stefanski, L. A., Crainiceanu, C. M. (2006). *Measurement Error in Nonlinear Models*, 2판. CRC. 강의 자료: https://www.stata.com/merror/call.pdf
15. Mutz, D. C., Pemantle, R., Pham, P. (2019). The Perils of Balance Testing in Experimental Design. *The American Statistician* 73(1), 32–42. https://doi.org/10.1080/00031305.2017.1322143
16. Hollis, S., Campbell, F. (1999). What is meant by intention to treat analysis? *BMJ* 319, 670–674. https://doi.org/10.1136/bmj.319.7211.670
17. ISO 19030-2:2016. Measurement of changes in hull and propeller performance — Part 2: Default method. https://www.iso.org/standard/63775.html (요약: https://standards.iteh.ai/catalog/standards/iso/d8e5c51f-5ea9-4631-8131-ac694f4fd5d4/iso-19030-2-2016)
18. ISO 19030-3:2016. Part 3: Alternative methods. https://www.iso.org/standard/63776.html
19. IMO MEPC.1/Circ.896 (2021). Guidance on treatment of innovative energy efficiency technologies for calculation and verification of the attained EEDI and EEXI. https://wwwcdn.imo.org/localresources/en/OurWork/Environment/Documents/Air%20pollution/MEPC.1-Circ.896.pdf
20. IMO MEPC.1/Circ.901. In-service performance sea trial preparations and sensors. https://wwwcdn.imo.org/localresources/en/OurWork/Environment/Documents/Air%20pollution/MEPC.1-Circ.901.pdf
21. DNV (2025). Recommended Practice for testing WAPS performance (on/off methodology). https://www.dnv.com/news/singapore-maritime-week-dnv-releases-recommended-practice-for-testing-performance-of-waps/
22. Lloyd's Register, Anemoi (2025). In-service performance verification of wind-assisted propulsion. https://www.lr.org/en/knowledge/press-room/press-listing/press-release/2025/lr-and-anemoi-publish-new-report-to-advance-standardisation-of-wind-propulsion-performance-methodology/ ; ISO 19030 적용의 어려움: https://www.ship-technology.com/?p=108710 · 백서 "Performance Verification of Wind-Assisted Ship Propulsion Systems by On-Off Testing": https://anemoimarine.com/wp-content/uploads/2025/07/Anemoi-LR-Performance-Verification-Paper.pdf
23. Werner, S., Nisbet, J., Hörteborn, A., Nielsen, R. (2021). Speed trial verification for a wind assisted ship. https://vb.northsearegion.eu/public/files/repository/20211208153521_Werner2021SPEEDTRIALVERIFICATION.pdf
24. Hersbach, H. et al. (2020). The ERA5 global reanalysis. *QJRMS* 146, 1999–2049. https://doi.org/10.1002/qj.3803
25. Gandoin, R., Garza, J. (2024). Underestimation of strong wind speeds offshore in ERA5. *Wind Energy Science* 9, 1727–1745. https://doi.org/10.5194/wes-9-1727-2024
26. Copernicus Marine Service. MULTIOBS_GLO_PHY_MYNRT_015_003 품질 문서(표층 해류 RMSD). https://catalogue.marine.copernicus.eu/documents/SQO/CMEMS-MOB-SQO-015-003.pdf
27. NTNU (2021). Uncertainty in the real-time estimation of ship speed through water. https://ntnuopen.ntnu.no/ntnu-xmlui/handle/11250/2979607
28. Hasselaar, T. W. F. An investigation into the development of an advanced ship performance monitoring and analysis system. Newcastle University 박사논문. https://theses.ncl.ac.uk/jspui/bitstream/10443/2367/1/Hasselaar%20rest%2012.08.14.pdf
29. 해상 시운전 속력·출력 성능 불확도 분석(대한조선학회 IJNAOE, 2021). https://koreascience.or.kr/article/JAKO202104639794434.pdf
30. IMO. Uncertainty Analysis of Methods Used to Measure Ship Fuel Oil Consumption. https://wwwcdn.imo.org/localresources/en/OurWork/Environment/Documents/Uncertainty_Analysis_in_Ship_Fuel_Oil_Consumption.pdf
31. IMarEST, MEPC 68/INF.3. Goal-based approach to fuel and CO2 emissions monitoring — uncertainty considerations. https://discovery.ucl.ac.uk/1472839/3/Smith_MEPC%2068%20Inf.%203.pdf
32. Regulation (EU) 2015/757 Annex I (MRV monitoring methods). https://legislation.gov.uk/eur/2015/757/annex/I
33. Parkes, A. I., Sobey, A. J., Hudson, D. A. (2018). Physics-based shaft power prediction for large merchant ships using neural networks. *Ocean Engineering*. https://eprints.soton.ac.uk/423024
34. Data Processing Framework for Ship Performance Analysis (2022). https://arxiv.org/abs/2202.01000
35. Uzun, D. et al. (2019). Time-dependent biofouling growth model for predicting the effects of biofouling on ship resistance and powering. *Ocean Engineering*. https://strathprints.strath.ac.uk/70041/
36. *Applied Sciences* 14(20), 9363 (2024). Ship hull and propeller degradation assessment with data-driven power prediction. https://www.mdpi.com/2076-3417/14/20/9363
37. Franconi, E. (2017). ASHRAE Guideline 14 savings uncertainty (RMI). https://rmi.org/wp-content/uploads/2017/09/Franconi_September-2017.pdf
38. LBNL (2019). Guidance on M&V 2.0 savings claims. https://buildings.lbl.gov/sites/default/files/LBNL%20Guidance%20on%20M%26V%202.0%20savings%20claims%202019-06-30.pdf
39. U.S. DOE FEMP (2024). M&V Guidelines 5.0. https://www.energy.gov/sites/default/files/2024-10/mv_guide_5_0.pdf
40. Energy savings performance contracting history (shared savings). https://escholarship.org/content/qt6mk068nw/qt6mk068nw.pdf
41. Schwartz, E. S. (1997). The Stochastic Behavior of Commodity Prices. *Journal of Finance* 52(3), 923–973. https://econpapers.repec.org/RePEc:bla:jfinan:v:52:y:1997:i:3:p:923-73
42. Schwartz, E. S., Smith, J. E. (2000). Short-Term Variations and Long-Term Dynamics in Commodity Prices. *Management Science* 46(7), 893–911. https://jimsmith.host.dartmouth.edu/wp-content/uploads/2022/04/Short-term_Long-term_Model.pdf
43. Norsepower. How does it work. https://norsepower.com/product/ ; MarineLink. https://www.marinelink.com/news/harnessing-propulsion373430
44. Fossen, T. I. (2021). *Handbook of Marine Craft Hydrodynamics and Motion Control*, 2판. Wiley. https://www.wiley-vch.de/en/areas-interest/engineering/handbook-of-marine-craft-hydrodynamics-and-motion-control-978-1-119-57505-4
45. IASI 해면 기울기 연구의 ERA5 검증 인용(풍속 RMSE 약 1 m/s, 유의파고 RMSE 0.325 m). https://arxiv.org/abs/2607.08483
46. Hastie, T., Tibshirani, R., Friedman, J. (2009). *The Elements of Statistical Learning*, 2판, 식 5.4–5.5. https://hastie.su.domains/ElemStatLearn/
47. SOLAS V/34-1(선장의 재량) — PRD 부록 B.
48. Kerwin, J. T., Rostom, N., Sterck, O. (2024). Striking the Right Balance: Why Standard Balance Tests Over-Reject the Null. IZA DP 17217. https://docs.iza.org/dp17217.pdf
49. Interreg North Sea WASP. Norsepower Rotor Sail 사양(평균 소비 전력 15\~35 kW). https://northsearegion.eu/wasp/our-technologies/flettner-rotor-norsepower/ship-profile-page-copenhagen
50. A method of intentional derating operation for rotor sails to enhance overall energy efficiency of ships(TRID 초록). https://trid.trb.org/View/2743866
51. Roshko, A. (1961). Experiments on the flow past a circular cylinder at very high Reynolds number. *Journal of Fluid Mechanics* 10(3), 345–356. https://resolve.cambridge.org/core/journals/journal-of-fluid-mechanics/article/experiments-on-the-flow-past-a-circular-cylinder-at-very-high-reynolds-number/7859A6C46BF4B0F43F11F52AE1C60150
52. Norsepower 브로슈어(추력의 추진 동력 환산 효율 0.7, 기울임 기초). https://www.norsepower.com/app/uploads/2023/08/brochure_ENG_print.pdf
53. Sustainable Ships. Specific Fuel Consumption for Marine Engines. https://sustainable-ships.org/tools/sfc
