# personal-stress-engine

> **Macro-to-personal stress tester** — project rate, FX, and inflation shocks onto personal / micro-business cashflow

[![Demo](https://img.shields.io/badge/demo-GitHub%20Pages-0d9488)](https://leeyoungjin-git.github.io/personal-stress-engine/)
![Python](https://img.shields.io/badge/python-3.10%2B-3776ab)
![Dependencies](https://img.shields.io/badge/dependencies-none-12b76a)
![Tests](https://img.shields.io/badge/tests-unittest%2037%20passing-12b76a)
![Data](https://img.shields.io/badge/data-synthetic%20only-12b76a)

**라이브 데모** → <https://leeyoungjin-git.github.io/personal-stress-engine/>
*(GitHub Pages — `main` 브랜치 `/docs` 폴더에서 자동 배포. `python3 scripts/stress_test.py` 로 `docs/index.html` 을 다시 만들고 커밋하면 사이트에 반영됩니다.)*

### v0.3 — 슬라이더로 직접 돌려 보는 스트레스 테스트

| 기능 | 설명 |
|---|---|
| **인터랙티브 슬라이더 4종** | 매출 충격(%) · 금리 인상(bp) · 비용/물가 충격(%) · 시작 현금 보유액을 움직이면 현금 런웨이·손익분기 여유·월별 현금 경로 SVG·절벽 경고가 브라우저에서 즉시 재계산 |
| **시나리오 프리셋 원클릭** | `config/scenarios.json` 의 4개 시나리오(Baseline / 금리 +150bp / 매출 -30% / 스태그플레이션) 값을 슬라이더에 그대로 채움 |
| **동일 엔진 이식** | Python `simulate_scenario` 로직을 JavaScript로 그대로 옮겨 서버 없이 동작 (요청 0건) |
| **테스트** | `python3 -m unittest discover -s tests` — 22개 테스트 (기존 19 + v0.3 2 + v0.4 공유·관련 데모 1) |

### v0.4 — 시나리오 링크 공유 + Related Open-Source Demos

| 기능 | 설명 |
|---|---|
| **시나리오 링크 복사** | 필터 버튼 옆 `시나리오 링크 복사` 를 누르면 현재 슬라이더 값이 담긴 URL(`?rev=-20&rate=100&cost=15&cash=25000000`)을 복사하고 주소표시줄도 갱신 |
| **URL 쿼리로 재현** | 링크를 열면 쿼리 파라미터를 읽어 슬라이더를 초기화하고 즉시 시뮬레이션 재계산 (범위를 벗어나면 자동 clamp) |
| **Related Open-Source Demos 바닥글** | 같은 시리즈의 공개 데모 6종 상호 링크 (현재 페이지는 `aria-current` 로 표시) |
| **모바일 보정** | ≤480px 폭에서 슬라이더 패널·프리셋 버튼 크기를 조정해 가로 스크롤이 없습니다 |

### v0.5 — 슬라이더 아래 자동 갱신 리스크 알림 배너

| 기능 | 설명 |
|---|---|
| **리스크 알림 배너** | 슬라이더 바로 아래 배너가 슬라이더 값을 움직일 때마다 즉시 다시 계산됩니다. 현금 런웨이 < 6개월(또는 24개월 내 소진)이나 1개월차 순현금흐름 적자 → **빨간 위험 경고**, DSR > 40% → **주황 주의**, 그 외 → **녹색 정상** |
| **DSR 계산** | DSR = 연간 부채 상환액(1개월차 월 상환액 × 12) ÷ 연간 가처분소득(급여 + 사업매출 − 사업비용 − 생활비) × 100. 가처분소득이 0 이하면 100%+로 표시 |
| **테스트** | `python3 -m unittest discover -s tests` — 27개 테스트 (v0.5 리스크 배너 5개 포함) |

### v0.6 — Baseline 비교 표 + 슬라이더 접근성 + 요약 리포트 복사

| 기능 | 설명 |
|---|---|
| **Baseline vs 현재 조정 비교표** | 결과 카드 아래 표가 기준 시나리오(Baseline)와 현재 슬라이더 조정의 주요 지표(1개월차·평균 월 순현금흐름, 기말 현금, 손익분기 여유, 월 부채 서비스, 현금 런웨이)를 나란히 놓고 변화(Δ)를 초록/빨강으로 표시합니다 |
| **슬라이더 접근성** | 슬라이더를 움직일 때마다 `aria-valuetext`(예: `매출 충격 -10%`)가 즉시 갱신되고, `:focus-visible` 포커스 링과 `←`/`→` 키 안내를 추가했습니다 |
| **요약 리포트 복사** | `요약 리포트 복사` 버튼이 현재 조정값·지표·위험 판정·Baseline 대비 델타·경고를 플레인텍스트로 클립보드에 복사합니다 (클립보드가 막히면 화면에 표시) |
| **테스트** | `python3 -m unittest discover -s tests` — 31개 테스트 (v0.6 비교표·접근성·요약 복사 4개 포함) |

### v0.7 — 프리셋 3종 동시 미리보기 + 설정 JSON 저장/불러오기 + 모바일 비교표 보정

| 기능 | 설명 |
|---|---|
| **프리셋 3종 동시 미리보기 비교표** | `프리셋 3종 동시 미리보기 — 보수 · 기준 · 스트레스` 표(`#simPresetCompare`)가 현재 시작 현금 슬라이더 값으로 세 프리셋을 한 번에 계산해 월 순현금(1M) · 평균 월 순현금 · 런웨이 · 기말 현금 · 손익분기 여유 · 위험 판정을 나란히 보여 줍니다. 보수 = 매출 +5%·비용 -5%(완만한 여유 가정), 기준 = Baseline, 스트레스 = 설정된 시나리오 중 충격 강도가 가장 큰 것(샘플에서는 스태그플레이션). 각 행의 `적용` 버튼을 누르면 그 프리셋이 슬라이더에 채워집니다 |
| **현재 설정 JSON 저장/불러오기** | `설정 JSON 저장`이 현재 슬라이더 설정을 `stress_setting.json`으로 내려받고, `설정 JSON 불러오기`가 항목·숫자 검증 후 슬라이더에 적용합니다(범위 밖 값은 슬라이더 범위로 클램프, 잘못된 파일은 기존 설정 유지 + 안내) |
| **모바일 폭(≤480px) 비교표 가독성 보정** | 비교표(`#simCompare`·`#simPresetCompare`)를 가로 스크롤 컨테이너로 감싸고 첫 열을 고정(`position:sticky`)하며 글자·패딩을 줄입니다. `← 좌우로 밀어서…` 안내 문구(`#presetScrollNote`)도 모바일에서만 표시됩니다 |
| **테스트** | `python3 -m unittest discover -s tests` — 37개 테스트 (v0.7 프리셋·설정 JSON·모바일 CSS 6개 포함) |

---

## 개념 — 거시(FRED·ECOS)를 내 현금흐름으로 번역

`fred-macro-review` · `ecos-macro-review` 같은 거시 모니터링은 금리·물가·환율이 **어디로 가는지**를 알려 줍니다.
하지만 실제로 궁금한 것은 **"그래서 내 통장은 어떻게 되는가?"** 입니다.

`personal-stress-engine` 은 합성 프로필(급여 + 마이크로 비즈니스 + 대출)에
거시 충격을 투영해 **현금 런웨이(개월)** 와 **위험 신호**를 계산합니다.

- 표준 라이브러리만 사용 (zero dependency)
- 프로필·시나리오는 **JSON 설정** — 4개 기본 시나리오를 그대로 쓰거나 자유롭게 추가·수정
- 결과는 `docs/index.html` 단일 리포트(외부 요청 0건)로 생성
- **모든 수치는 합성(synthetic) 플레이스홀더** — 실제 개인 소득·세금·계좌 정보는 코드·설정에 없습니다

---

## 기본 시나리오 4개 (`config/scenarios.json`)

| ID | 이름 | 충격 |
|---|---|---|
| `baseline` | **Baseline** | 충격 없음 — 현재 수준 유지 |
| `rate_hike_150bp` | **Rate Hike +150bp** | 부채 금리 +1.5%p (변동금리 가정, 원금 상환 일정 유지) |
| `revenue_shock_30` | **Revenue Shock -30%** | 사업 매출 −30% |
| `stagflation` | **Stagflation** | 매출 −20% · 비용 +15% · 금리 +100bp · 물가 상승률 +3.0%p |

시나리오 스키마: `revenue_change_pct`, `cost_change_pct`, `rate_change_bp`,
`inflation_change_pct`, `salary_change_pct`, `fx_change_pct` (선택).

샘플 프로필(합성) 기준 실행 결과:

```text
시나리오                         월 순현금(1M)   평균 월 순현금        런웨이        기말 현금   손익분기 여유
Baseline                           1,520,000     1,433,421   24개월+ (지속 가능)   54,402,094     60.8%
Rate Hike +150bp                   1,482,500     1,402,386   24개월+ (지속 가능)   53,657,265     59.3%
Revenue Shock -30%                   770,000       683,421   24개월+ (지속 가능)   36,402,094     44.0%
Stagflation                          455,000       239,264   24개월+ (지속 가능)   25,742,346     22.8%
```

---

## 빠른 시작

```bash
# 샘플 프로필·시나리오로 즉시 실행 (설치할 것 없음 — stdlib only)
python3 scripts/stress_test.py

# 설정·출력 경로 지정
python3 scripts/stress_test.py \
  --profile config/sample_profile.json \
  --scenarios config/scenarios.json \
  --output docs/index.html

# 결과 요약 JSON 저장 (파이프라인 연동)
python3 scripts/stress_test.py --json-out /tmp/stress_result.json

# 단위 테스트
python3 -m unittest discover -s tests -v
```

- 종료코드: `0` 정상, `2` 입력 오류 (어떤 파일의 어떤 키가 문제인지 stderr에 출력)

---

## 입력 설정

### `config/sample_profile.json` (합성 프로필)

| 키 | 설명 | 샘플 값 |
|---|---|---|
| `horizon_months` | 시뮬레이션 기간(개월) | `24` |
| `monthly.salary_net_krw` | 월 순급여 | `3,500,000` |
| `monthly.business_revenue_krw` | 월 사업 매출 | `2,500,000` |
| `monthly.business_cost_krw` | 월 사업 비용 | `1,400,000` |
| `monthly.living_cost_krw` | 월 생활비 | `2,200,000` |
| `monthly.tax_reserve_krw` | 월 세금 적립 | `150,000` |
| `monthly.health_insurance_krw` | 월 건강보험료 | `180,000` |
| `cash_reserve_krw` | 보유 현금 | `20,000,000` |
| `debt.balance_krw` | 대출 잔액 | `30,000,000` |
| `debt.annual_rate_pct` | 대출 금리(연 %) | `4.5` |
| `debt.monthly_payment_krw` | 월 상환액(기준 금리) | `550,000` |
| `assumptions.base_inflation_pct` | 기준 물가 상승률(연 %) | `2.5` |
| `assumptions.fx_linked_cost_share_pct` | 비용 중 FX 연동 비중(%) | `20` |
| `assumptions.cliff_near_ratio` | 절벽 "근접" 임계 비율 | `0.9` |
| `cliffs[]` | 절벽(세금·보험 등) 임계값 목록 | 예시 3종 |

**절벽(cliff) 항목** — 모두 예시 설정값이며 config에서 교체:

| ID | 라벨(예시) | 지표 | 임계값(예시) |
|---|---|---|---|
| `income_tax_bracket_example` | 누진세율 구간 경계 — 연 소득 | `annual_business_income_krw` | 14,000,000원 |
| `dependent_health_insurance_example` | 건강보험 피부양자 소득 기준 | `annual_business_income_krw` | 20,000,000원 |
| `vat_simplified_exclusion_example` | 간이과세자 배제 기준 — 연 공급가액 | `annual_business_revenue_krw` | 104,000,000원 |

---

## 계산 방식

- **월 순현금흐름** = 순급여 + 사업 매출 − 사업 비용 − 생활비 − 부채 상환 − 세금 적립 − 보험료
  - 사업 비용·생활비는 (기준 물가상승률 + 시나리오 물가충격)으로 매월 복리 상승
  - 비용 충격(`cost_change_pct`)은 사업 비용과 생활비에 동시 적용
  - 금리 충격: 추가 이자 = 잔액 × (금리변화/100) ÷ 12 만큼 월 상환액 증가, 원금 상환 일정은 유지
  - FX 충격: 사업 비용의 `fx_linked_cost_share_pct` 부분에 `fx_change_pct` 반영
- **현금 런웨이** = 보유 현금이 0 미만이 되는 달 직전까지 버틴 개월 수.
  기간 내 소진되지 않으면 `24개월+ (지속 가능)`으로 표시
- **손익분기 매출 여유** = (현재 매출 − 월 순현금흐름 0이 되는 매출) ÷ 현재 매출
- **절벽 근접도** = 연환산 지표 ÷ 임계값. `≥ 90%` 근접(⚠), `> 100%` 초과(⛔)

---

## 산출물 (`docs/index.html`)

- **시나리오 비교 카드 4개** — 시나리오별 월/평균 순현금흐름, 런웨이, 기말 현금, 손익분기 여유, 상태 배지
- **인라인 SVG 런웨이 막대** — 4개 시나리오의 현금 런웨이(개월) 비교
- **현금 잔고 경로 차트 (SVG)** — 24개월 현금 잔고 다중 라인 + 0원 기준선
- **절벽 근접 경고표** — 시나리오 × 절벽 임계값 근접도 막대와 초과/근접/여유 상태
- **시나리오 비교표 · 경고 요약 · 계산 방법론**
- 외부 CSS·JS·폰트 요청 0건, 단독 HTML 파일

---

## 프로젝트 구조

```text
personal-stress-engine/
├── config/
│   ├── sample_profile.json     # 합성 개인·소상공인 프로필 + 절벽 임계값(예시)
│   └── scenarios.json          # 4개 시나리오 정의
├── scripts/
│   └── stress_test.py          # 시뮬레이션 엔진 + SVG/HTML 리포트 (stdlib only)
├── tests/
│   └── test_stress.py          # 단위 테스트 22개 (unittest)
├── docs/
│   └── index.html              # 생성된 리포트 (GitHub Pages 루트)
├── .gitignore
└── README.md
```

---

## 테스트

```text
$ python3 -m unittest discover -s tests -v
...
Ran 37 tests in 0.012s

OK
```

검증 항목: 시나리오 로딩·기본값·잘못된 입력 거부, Baseline 1개월차 순현금(1,520,000원),
금리 +150bp 추가이자(37,500원), 매출 −30%, 스태그플레이션(−20%/+15%/+100bp → 455,000원),
FX 충격, 런웨이 계산(현금 120만·월 −50만 → 2개월), 손익분기 여유(60.8%), 절벽 근접/초과 상태,
대출 원금 상환 일정 유지, HTML 산출물 요소, CLI 종료코드.

---

## 로드맵

- [ ] FRED·ECOS 거시 시리즈를 시나리오 프리셋으로 자동 변환(금리·CPI·환율)
- [ ] 프로필 암호화/로컬 전용 저장 (실데이터는 저장소 밖)
- [ ] 세금 구조(누진구간·공제) 설정 파일 분리, 부가세 분기 납부 반영
- [ ] 다중 시나리오 민감도 히트맵
- [ ] 영어 UI 병기

---

## 관련 오픈소스 데모 (Related Open-Source Demos)

같은 시리즈의 무의존(zero-dependency) 공개 데모 6종입니다 — 모두 GitHub Pages에서 바로 열립니다.

| 데모 | 한 줄 소개 |
|---|---|
| [G2B·B2B KPI Dashboard](https://leeyoungjin-git.github.io/g2b-b2b-kpi-template/) | 주간 KPI·실적 대시보드 템플릿 |
| [ICFR Control Tester](https://leeyoungjin-git.github.io/icfr-control-tester/) | 전표 이상치·SoD 내부통제 테스트 |
| [Cognitive Ledger](https://leeyoungjin-git.github.io/cognitive-ledger/) | 의사결정 감사로그·인지편향 분석 |
| **Personal Stress Engine** (이 저장소) | 금리·환율·물가 → 현금흐름 스트레스 테스트 |
| [Sākṣin Motion Diff](https://leeyoungjin-git.github.io/saksin-motion-diff/) | 프라이버시 우선 모션 델타 라이브러리 |
| [Yoga Pose Check PoC](https://leeyoungjin-git.github.io/yoga-pose-check-poc/) | 온디바이스 요가 자세 각도 PoC |

---

## 주의 / 라이선스

- MIT License — [LICENSE](LICENSE)
- 모든 수치는 합성(synthetic) 플레이스홀더이며 실제 개인·사업의 소득·세금·계좌·대출 정보가 아닙니다.
- 이 도구는 재무·세무·법률 조언이 아니며 개념 시뮬레이션입니다. 실제 세법·보험·대출 조건은 전문가와 확인하세요.
- 표준 라이브러리만 사용하며 상업적 활용·수정·재배포에 제약이 없습니다.
