#!/usr/bin/env python3
"""Macro-to-personal stress tester — 표준 라이브러리만 사용.

`config/sample_profile.json` (합성 개인·소상공인 프로필)과
`config/scenarios.json` (4개 시나리오: Baseline / 금리 +150bp / 매출 -30% /
스태그플레이션)을 읽어, 금리·매출·물가·환율 충격이 가계·마이크로 비즈니스
현금흐름에 미치는 영향을 월 단위로 시뮬레이션한다.

산출물
  · 터미널 요약 (시나리오별 월 순현금흐름, 현금 런웨이, 손익분기 여유, 절벽 경고)
  · `docs/index.html` — 시나리오 비교 카드 + 인라인 SVG 런웨이 막대 + 현금 경로 차트

v0.4 추가
  · URL 쿼리 파라미터 공유 (`?rev=-20&rate=100&cost=15&cash=25000000`) + '시나리오 링크 복사' 버튼
  · Related Open-Source Demos 바닥글 — 6개 공개 데모 상호 링크
  · 모발일(≤480px) 레이아웃 보정

v0.5 추가
  · 슬라이더 바로 아래 자동 갱신 리스크 알림 배너 — 현금 런웨이 < 6개월·
    순현금 적자 → 빨간 경고, DSR > 40% → 주황 주의, 그 외 → 녹색 정상

v0.6 추가
  · Baseline vs 현재 조정 나란히 비교 — 지표별 델타(Δ) 표
  · 슬라이더 접근성 — aria-valuetext 즉시 갱신 + 포커스 링 + 키보드 안내
  · 요약 리포트 복사 버튼 — 현재 시나리오 지표·위험 판정·델타를 클립보드로 복사

v0.7 추가
  · 프리셋 3종(보수 · 기준 · 스트레스) 동시 미리보기 비교표 — 현재 시작 현금 기준으로
    세 프리셋을 한 표에서 비교하고, ‘적용’ 버튼 한 번으로 슬라이더에 채운다
  · 현재 설정 JSON 저장/불러오기 — 슬라이더 설정을 stress_setting.json 으로 내려받고,
    불러올 때 항목·숫자 검증 및 슬라이더 범위 클램프
  · 모바일 폭(≤480px) 비교표 스크롤 가독성 보정 — 첫 열 고정(sticky)

사용 예:
    python3 scripts/stress_test.py
    python3 scripts/stress_test.py --profile config/sample_profile.json --scenarios config/scenarios.json
    python3 scripts/stress_test.py --json-out /tmp/stress_result.json
"""
from __future__ import annotations

import argparse
import html
import json
import math
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROFILE = REPO_ROOT / "config" / "sample_profile.json"
DEFAULT_SCENARIOS = REPO_ROOT / "config" / "scenarios.json"
DEFAULT_OUTPUT = REPO_ROOT / "docs" / "index.html"

REQUIRED_PROFILE_KEYS = ("horizon_months", "monthly", "cash_reserve_krw", "debt", "assumptions", "cliffs")
REQUIRED_MONTHLY_KEYS = (
    "salary_net_krw", "business_revenue_krw", "business_cost_krw",
    "living_cost_krw", "tax_reserve_krw", "health_insurance_krw",
)

DEMO_BASE = "https://leeyoungjin-git.github.io/"
SISTER_DEMOS = [
    ("g2b-b2b-kpi-template", "G2B·B2B KPI Dashboard", "주간 KPI·실적 대시보드 템플릿"),
    ("icfr-control-tester", "ICFR Control Tester", "전표 이상치·SoD 내부통제 테스트"),
    ("cognitive-ledger", "Cognitive Ledger", "의사결정 감사로그·인지편향 분석"),
    ("personal-stress-engine", "Personal Stress Engine", "금리·환율·물가 → 현금흐름 스트레스 테스트"),
    ("saksin-motion-diff", "Sākṣin Motion Diff", "프라이버시 우선 모션 델타 라이브러리"),
    ("yoga-pose-check-poc", "Yoga Pose Check PoC", "온디바이스 요가 자세 각도 PoC"),
]


def related_demos_nav(current: str) -> str:
    """모든 공개 데모가 공유하는 'Related Open-Source Demos' 바닥글."""
    items = []
    for slug, name, desc in SISTER_DEMOS:
        cur = ' aria-current="page"' if slug == current else ""
        items.append(
            f'<li><a href="{DEMO_BASE}{slug}/"{cur} title="{html.escape(desc)}">{html.escape(name)}</a></li>'
        )
    return (
        '<nav class="related-demos" aria-label="Related Open-Source Demos">\n'
        '    <p class="rd-title">Related Open-Source Demos</p>\n'
        '    <p class="rd-sub">같은 시리즈의 다른 오픈소스 데모 6종 — 모두 표준 라이브러리만 쓰는 무의존(zero-dependency) 데모입니다.</p>\n'
        '    <ul class="rd-list">' + "".join(items) + '</ul>\n'
        '  </nav>'
    )
SCENARIO_DEFAULTS = {
    "revenue_change_pct": 0.0,
    "cost_change_pct": 0.0,
    "rate_change_bp": 0.0,
    "inflation_change_pct": 0.0,
    "salary_change_pct": 0.0,
    "fx_change_pct": 0.0,
}
SCENARIO_COLORS = ["#2f5df5", "#7c3aed", "#f79009", "#e11d48", "#0d9488", "#334155"]

# v0.7 — 프리셋 3종(보수 · 기준 · 스트레스) · 설정 JSON 검증
CONSERVATIVE_PRESET = {
    "id": "preset_conservative",
    "name": "Conservative",
    "label_ko": "보수 (완만한 여유 가정)",
    "description": "매출 +5% · 비용 -5% · 금리 변동 없음",
    "revenue_change_pct": 5,
    "cost_change_pct": -5,
    "rate_change_bp": 0,
    "inflation_change_pct": 0,
    "salary_change_pct": 0,
    "fx_change_pct": 0,
}
PRESET_TIERS = [("conservative", "보수"), ("base", "기준"), ("stress", "스트레스")]
SETTING_FIELDS = (
    ("revenue_change_pct", -50, 20),
    ("rate_change_bp", 0, 400),
    ("cost_change_pct", -10, 40),
    ("starting_cash_krw", 0, 60_000_000),
)


def scenario_severity(sc: dict) -> float:
    """v0.7: 시나리오 충격 강도 점수 — 클수록 뎤 심한 스트레스."""
    return (
        abs(float(sc.get("revenue_change_pct", 0) or 0))
        + float(sc.get("cost_change_pct", 0) or 0)
        + float(sc.get("rate_change_bp", 0) or 0) / 25.0
        + float(sc.get("inflation_change_pct", 0) or 0) * 5.0
        + abs(float(sc.get("fx_change_pct", 0) or 0))
    )


def preset_trio(scenarios: list[dict]) -> list[dict]:
    """v0.7: 프리셋 3종(보수 · 기준 · 스트레스) — JS presetTrio() 와 같은 규칙.

    보수 = 완만한 여유 가정(+5%/−5%), 기준 = baseline 시나리오(없으면 충격 없음),
    스트레스 = 설정된 시나리오 중 충격 강도가 가장 큰 것.
    """
    base = next((s for s in scenarios if s.get("id") == "baseline"), None)
    if base is None:
        base = {"id": "preset_base", "name": "Base", "label_ko": "기준 (충격 없음)",
                "description": "충격 없음", "revenue_change_pct": 0, "cost_change_pct": 0,
                "rate_change_bp": 0, "inflation_change_pct": 0, "salary_change_pct": 0, "fx_change_pct": 0}
    stress = base
    best = float("-inf")
    for sc in scenarios:
        sev = scenario_severity(sc)
        if sev > best:
            best = sev
            stress = sc
    picks = [dict(CONSERVATIVE_PRESET), base, stress]
    return [{"tier": tier, "tier_label": label, "scenario": sc}
            for (tier, label), sc in zip(PRESET_TIERS, picks)]


def preset_overview(profile: dict, scenarios: list[dict], starting_cash: float | None = None) -> list[dict]:
    """v0.7: 프리셋 3종 동시 미리보기 — 각 프리셋을 현재 시작 현금으로 시뮬레이션."""
    cash = profile["cash_reserve_krw"] if starting_cash is None else starting_cash
    out = []
    for item in preset_trio(scenarios):
        r = simulate_scenario(profile, item["scenario"], starting_cash=cash)
        out.append({"tier": item["tier"], "tier_label": item["tier_label"],
                    "scenario": item["scenario"], "result": r, "risk": assess_risk(r)})
    return out


def validate_setting_json(text: str) -> dict:
    """v0.7: 설정 JSON 불러오기 검증 — JS parseSettingJson() 과 같은 규칙."""
    try:
        obj = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return {"error": "JSON 파싱 오류 — 올바른 JSON 파일이 아닙니다."}
    if not isinstance(obj, dict):
        return {"error": "설정 JSON 은 객체여야 합니다."}
    out = {}
    clamped = False
    for key, lo, hi in SETTING_FIELDS:
        if key not in obj:
            return {"error": "필수 항목이 없습니다: " + key}
        v = obj[key]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
            return {"error": key + " 값이 숫자가 아닙니다."}
        c = max(float(lo), min(float(hi), float(v)))
        if c != float(v):
            clamped = True
        out[key] = int(c) if float(c) == int(c) else c
    return {"setting": out, "clamped": clamped}



class StressError(Exception):
    """사용자에게 그대로 보여 줄 입력 오류."""


# ---------------------------------------------------------------------------
# 로딩 / 검증
# ---------------------------------------------------------------------------

def load_profile(path: Path) -> dict:
    if not path.is_file():
        raise StressError(f"프로필 파일을 찾을 수 없습니다: {path}")
    try:
        profile = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise StressError(f"프로필 JSON 파싱 실패({path}): {exc}") from exc
    missing = [k for k in REQUIRED_PROFILE_KEYS if k not in profile]
    if missing:
        raise StressError(f"프로필에 필요한 키가 없습니다: {', '.join(missing)}")
    miss_m = [k for k in REQUIRED_MONTHLY_KEYS if k not in profile["monthly"]]
    if miss_m:
        raise StressError(f"프로필 monthly 에 필요한 키가 없습니다: {', '.join(miss_m)}")
    for key in ("balance_krw", "annual_rate_pct", "monthly_payment_krw"):
        if key not in profile["debt"]:
            raise StressError(f"프로필 debt 에 '{key}' 가 없습니다.")
    try:
        int(profile["horizon_months"])
    except (TypeError, ValueError) as exc:
        raise StressError("horizon_months 는 정수여야 합니다.") from exc
    if int(profile["horizon_months"]) < 1:
        raise StressError("horizon_months 는 1 이상이어야 합니다.")
    return profile


def load_scenarios(path: Path) -> list[dict]:
    if not path.is_file():
        raise StressError(f"시나리오 파일을 찾을 수 없습니다: {path}")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise StressError(f"시나리오 JSON 파싱 실패({path}): {exc}") from exc
    scenarios = doc.get("scenarios") if isinstance(doc, dict) else doc
    if not isinstance(scenarios, list) or not scenarios:
        raise StressError(f"시나리오가 비어 있거나 리스트가 아닙니다: {path}")
    out = []
    for i, sc in enumerate(scenarios):
        if not isinstance(sc, dict) or "id" not in sc:
            raise StressError(f"{i}번째 시나리오에 id 가 없습니다.")
        merged = {"name": sc["id"], "label_ko": sc["id"], "description": ""}
        merged.update(SCENARIO_DEFAULTS)
        merged.update(sc)
        for k in SCENARIO_DEFAULTS:
            try:
                merged[k] = float(merged[k])
            except (TypeError, ValueError) as exc:
                raise StressError(f"시나리오 {merged['id']}: '{k}' 가 숫자가 아닙니다: {merged[k]!r}") from exc
        out.append(merged)
    return out


# ---------------------------------------------------------------------------
# 시뮬레이션 엔진
# ---------------------------------------------------------------------------

def simulate_scenario(profile: dict, scenario: dict, starting_cash: float | None = None) -> dict:
    """한 시나리오를 horizon_months 개월 시뮬레이션한다. (v0.7: 시작 현금 override 지원)"""
    horizon = int(profile["horizon_months"])
    m = profile["monthly"]
    ass = profile["assumptions"]
    debt = profile["debt"]

    revenue0 = float(m["business_revenue_krw"]) * (1.0 + scenario["revenue_change_pct"] / 100.0)
    fx_share = float(ass.get("fx_linked_cost_share_pct", 0.0)) / 100.0
    fx_factor = 1.0 + fx_share * scenario["fx_change_pct"] / 100.0
    cost0 = float(m["business_cost_krw"]) * (1.0 + scenario["cost_change_pct"] / 100.0) * fx_factor
    living0 = float(m["living_cost_krw"]) * (1.0 + scenario["cost_change_pct"] / 100.0)
    salary0 = float(m["salary_net_krw"]) * (1.0 + scenario["salary_change_pct"] / 100.0)
    tax_m = float(m["tax_reserve_krw"])
    health_m = float(m["health_insurance_krw"])

    base_rate = float(debt["annual_rate_pct"])
    rate_delta = scenario["rate_change_bp"] / 100.0
    balance = float(debt["balance_krw"])
    base_payment = float(debt["monthly_payment_krw"])

    annual_infl = float(ass.get("base_inflation_pct", 0.0)) + scenario["inflation_change_pct"]
    monthly_growth = (1.0 + annual_infl / 100.0) ** (1.0 / 12.0) if annual_infl > -100.0 else 0.0

    cash = float(profile["cash_reserve_krw"] if starting_cash is None else starting_cash)
    path: list[dict] = [{
        "month": 0, "cash": cash, "net": 0.0, "revenue": revenue0,
        "business_cost": cost0, "living_cost": living0, "debt_service": 0.0,
        "debt_balance": balance,
    }]
    net_total = 0.0
    debt_service_total = 0.0
    revenue_total = 0.0
    cost_total = 0.0
    runway = 0 if cash < 0 else None
    month1: dict | None = None

    for month in range(1, horizon + 1):
        infl_t = monthly_growth ** (month - 1)
        cost_t = cost0 * infl_t
        living_t = living0 * infl_t

        if balance > 0.0:
            interest_base = balance * base_rate / 100.0 / 12.0
            extra_interest = balance * rate_delta / 100.0 / 12.0
            payment = base_payment + extra_interest
            principal = base_payment - interest_base  # 원금 상환 일정은 기준 금리 기준으로 유지
            if principal <= 0:
                principal = 0.0
                payment = interest_base + extra_interest
            if principal > balance:
                principal = balance
                payment = principal + interest_base + extra_interest
            balance -= principal
            debt_service = payment
        else:
            debt_service = 0.0

        net = salary0 + revenue0 - cost_t - living_t - debt_service - tax_m - health_m
        cash += net
        net_total += net
        debt_service_total += debt_service
        revenue_total += revenue0
        cost_total += cost_t

        rec = {
            "month": month, "cash": cash, "net": net, "revenue": revenue0,
            "business_cost": cost_t, "living_cost": living_t,
            "debt_service": debt_service, "debt_balance": max(balance, 0.0),
        }
        path.append(rec)
        if month1 is None:
            month1 = rec
        if cash < 0 and runway is None:
            runway = month - 1

    assert month1 is not None
    avg_net = net_total / horizon
    survives = runway is None

    # 손익분기 매출 (1개월차 기준): 월 순현금흐름 = 0 이 되는 매출
    breakeven_revenue = (
        month1["business_cost"] + month1["living_cost"] + month1["debt_service"]
        + tax_m + health_m - salary0
    )
    buffer_krw = revenue0 - breakeven_revenue
    buffer_pct = (buffer_krw / revenue0 * 100.0) if revenue0 > 0 else 0.0

    # 절벽(cliff) 근접도 — 1개월차 run-rate 기준 연환산
    annual_business_revenue = revenue0 * 12.0
    annual_business_income = (revenue0 - cost0) * 12.0
    metric_values = {
        "annual_business_revenue_krw": annual_business_revenue,
        "annual_business_income_krw": annual_business_income,
        "annual_salary_krw": salary0 * 12.0,
    }
    near_ratio = float(ass.get("cliff_near_ratio", 0.9))
    cliffs = []
    for cliff in profile["cliffs"]:
        val = metric_values.get(cliff.get("metric", ""))
        threshold = float(cliff.get("threshold_krw", 0.0))
        if val is None or threshold <= 0:
            cliffs.append({
                "id": cliff.get("id", "?"), "label": cliff.get("label", "?"),
                "metric": cliff.get("metric", "?"), "value": val, "threshold": threshold,
                "ratio_pct": None, "status": "unknown", "note": cliff.get("note", ""),
                "gap_krw": None,
            })
            continue
        ratio = val / threshold
        if ratio > 1.0:
            status = "exceeded"
        elif ratio >= near_ratio:
            status = "near"
        else:
            status = "ok"
        cliffs.append({
            "id": cliff.get("id", "?"), "label": cliff.get("label", "?"),
            "metric": cliff.get("metric", "?"), "value": val, "threshold": threshold,
            "ratio_pct": ratio * 100.0, "status": status, "note": cliff.get("note", ""),
            "gap_krw": threshold - val,
        })

    # 경고 메시지
    warnings: list[str] = []
    for c in cliffs:
        if c["status"] == "exceeded":
            warnings.append(f"{c['label']}: 기준 초과 ({c['ratio_pct']:.0f}%)")
        elif c["status"] == "near":
            warnings.append(f"{c['label']}: 임계값의 {c['ratio_pct']:.0f}% — 여유 {c['gap_krw']:,.0f}원")
    if not survives:
        warnings.append(f"현금 런웨이 {runway}개월 — {horizon}개월 기간 내 현금 소진")
    if buffer_pct < 10.0:
        warnings.append(f"손익분기 매출 여유 {buffer_pct:.1f}% — 매출 소폭 하락에도 적자 전환 위험")
    if avg_net < 0:
        warnings.append(f"평균 월 순현금흐름 {avg_net:,.0f}원 — 구조적 적자")

    return {
        "scenario": scenario,
        "horizon_months": horizon,
        "monthly": {
            "revenue": revenue0,
            "business_cost": cost0,
            "living_cost": living0,
            "salary": salary0,
            "tax_reserve": tax_m,
            "health_insurance": health_m,
            "debt_service_month1": month1["debt_service"],
            "net_month1": month1["net"],
            "avg_net": avg_net,
            "net_total": net_total,
        },
        "cash": {
            "start": float(profile["cash_reserve_krw"] if starting_cash is None else starting_cash),
            "end": path[-1]["cash"],
            "min": min(p["cash"] for p in path),
            "runway_months": runway,
            "survives_horizon": survives,
        },
        "break_even": {
            "revenue_month1": breakeven_revenue,
            "buffer_krw": buffer_krw,
            "buffer_pct": buffer_pct,
        },
        "annual": {
            "business_revenue_krw": annual_business_revenue,
            "business_income_krw": annual_business_income,
        },
        "cliffs": cliffs,
        "warnings": warnings,
        "debt_service_total": debt_service_total,
        "path": path,
    }


def compare_metrics(base: dict, cur: dict) -> list[dict]:
    """Baseline vs 현재 조정 시나리오 지표 델타 (브라우저 compareMetrics() 와 같은 정의, v0.6)."""
    def row(label: str, b: float, c: float, kind: str, better: int) -> dict:
        d = c - b
        return {"label": label, "baseline": b, "current": c, "delta": d, "kind": kind,
                "better": better, "improved": None if abs(d) < 1e-9 else (d * better > 0)}

    return [
        row("월 순현금흐름 (1개월차)", base["monthly"]["net_month1"], cur["monthly"]["net_month1"], "krw", 1),
        row("평균 월 순현금흐름", base["monthly"]["avg_net"], cur["monthly"]["avg_net"], "krw", 1),
        row("기말 현금", base["cash"]["end"], cur["cash"]["end"], "krw", 1),
        row("손익분기 매출 여유", base["break_even"]["buffer_pct"], cur["break_even"]["buffer_pct"], "pct", 1),
        row("월 부채 서비스 (1개월차)", base["monthly"]["debt_service_month1"],
            cur["monthly"]["debt_service_month1"], "krw", -1),
    ]


def assess_risk(result: dict) -> dict:
    """v0.5 리스크 알림 배너 판정.

    · danger: 현금 런웨이 < 6개월(또는 지평 내 소진) 또는 1개월차 순현금흐름 < 0
    · warn  : DSR > 40% (연간 부채 상환액 ÷ 연간 가처분소득 × 100)
    · ok    : 그 외
    """
    m = result["monthly"]
    cash = result["cash"]
    runway = cash["runway_months"]
    annual_debt = m["debt_service_month1"] * 12.0
    monthly_disposable = m["salary"] + m["revenue"] - m["business_cost"] - m["living_cost"]
    annual_disposable = monthly_disposable * 12.0
    if annual_disposable > 0:
        dsr_pct = annual_debt / annual_disposable * 100.0
        dsr_undefined = False
    else:
        dsr_pct = 100.0 if annual_debt > 0 else 0.0
        dsr_undefined = annual_debt > 0

    level = "ok"
    reasons: list[str] = []
    if not cash["survives_horizon"]:
        level = "danger"
        if runway is not None and runway < 6:
            reasons.append(f"현금 런웨이 {runway}개월 (< 6개월)")
        else:
            reasons.append(f"현금 런웨이 {runway}개월 ({result['horizon_months']}개월 내 소진)")
    if m["net_month1"] < 0:
        level = "danger"
        reasons.append(f"1개월차 순현금흐름 {m['net_month1']:,.0f}원 — 적자")
    if dsr_pct > 40.0:
        if level != "danger":
            level = "warn"
        reasons.append("DSR 100%+ (> 40%, 가처분소득 적자)" if dsr_undefined else f"DSR {dsr_pct:.1f}% (> 40%)")
    return {"level": level, "dsr_pct": dsr_pct, "dsr_undefined": dsr_undefined, "reasons": reasons}


def run_all(profile: dict, scenarios: list[dict]) -> list[dict]:
    return [simulate_scenario(profile, sc) for sc in scenarios]


# ---------------------------------------------------------------------------
# 포맷 / 터미널 출력
# ---------------------------------------------------------------------------

def fmt_krw(n: float) -> str:
    return f"{n:,.0f}원"


def fmt_krw_compact(n: float) -> str:
    sign = "-" if n < 0 else ""
    n = abs(n)
    if n >= 100_000_000:
        return f"{sign}{n / 100_000_000:,.1f}억 원"
    if n >= 10_000:
        return f"{sign}{n / 10_000:,.0f}만 원"
    return f"{sign}{n:,.0f}원"


def runway_text(r: dict) -> str:
    if r["cash"]["survives_horizon"]:
        return f"{r['horizon_months']}개월+ (지속 가능)"
    return f"{r['cash']['runway_months']}개월"


def print_report(results: list[dict], profile_path: Path, scenario_path: Path) -> None:
    print("=" * 92)
    print("  Macro-to-Personal Stress Test — 시나리오별 가계·마이크로 비즈니스 현금흐름 (합성 프로필)")
    print("=" * 92)
    print(f"프로필: {profile_path.name} | 시나리오: {scenario_path.name} | 지평: {results[0]['horizon_months']}개월")
    header = f"  {'시나리오':<30}{'월 순현금(1M)':>14}{'평균 월 순현금':>14}{'런웨이':>20}{'기말 현금':>14}{'손익분기 여유':>12}"
    print("\n" + header)
    print("  " + "-" * 100)
    for r in results:
        sc = r["scenario"]
        name = sc["name"]
        print(f"  {name:<30}{r['monthly']['net_month1']:>14,.0f}{r['monthly']['avg_net']:>14,.0f}"
              f"{runway_text(r):>20}{r['cash']['end']:>14,.0f}{r['break_even']['buffer_pct']:>10.1f}%")
    print("\n[절벽(cliff) 근접도 — 연환산 기준]")
    for r in results:
        print(f"  · {r['scenario']['name']}")
        for c in r["cliffs"]:
            if c["ratio_pct"] is None:
                print(f"      - {c['label']}: 측정 불가")
                continue
            tag = {"ok": "OK", "near": "근접 ⚠", "exceeded": "초과 ⛔"}[c["status"]]
            print(f"      - {c['label']}: {c['ratio_pct']:.0f}% [{tag}] "
                  f"(값 {c['value']:,.0f}원 / 임계 {c['threshold']:,.0f}원)")
    print("\n[경고 요약]")
    for r in results:
        ws = r["warnings"]
        print(f"  · {r['scenario']['name']}: " + (" / ".join(ws) if ws else "경고 없음"))


# ---------------------------------------------------------------------------
# SVG helpers
# ---------------------------------------------------------------------------

def esc(v) -> str:
    return html.escape(str(v), quote=True)


def svg_runway_bars(results: list[dict], width: int = 600) -> str:
    """Horizontal runway bars (months; survivors fill the full horizon)."""
    row_h = 44
    ml, mr, mt, mb = 190, 110, 14, 26
    height = mt + mb + row_h * len(results)
    pw = width - ml - mr
    horizon = max(1, results[0]["horizon_months"])
    out = [f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" '
           f'aria-label="시나리오별 현금 런웨이 막대" xmlns="http://www.w3.org/2000/svg">']
    for g in range(0, horizon + 1, max(1, horizon // 4)):
        x = ml + pw * g / horizon
        out.append(f'<line x1="{x:.1f}" y1="{mt - 4}" x2="{x:.1f}" y2="{height - mb}" stroke="#e4e7ec" stroke-width="1"/>')
        out.append(f'<text x="{x:.1f}" y="{height - mb + 16}" text-anchor="middle" font-size="10.5" fill="#667085">{g}개월</text>')
    for i, r in enumerate(results):
        y = mt + i * row_h
        sc = r["scenario"]
        color = SCENARIO_COLORS[i % len(SCENARIO_COLORS)]
        months = horizon if r["cash"]["survives_horizon"] else r["cash"]["runway_months"]
        bw = pw * max(0, months) / horizon
        out.append(f'<text x="{ml - 10}" y="{y + 25}" text-anchor="end" font-size="12" font-weight="600" '
                   f'fill="#344054">{esc(sc["name"])}</text>')
        out.append(f'<rect x="{ml}" y="{y + 10}" width="{pw}" height="20" rx="4" fill="#f2f4f7"/>')
        out.append(f'<rect x="{ml}" y="{y + 10}" width="{max(bw, 2):.1f}" height="20" rx="4" fill="{color}"/>')
        label = f"{horizon}개월+ 지속" if r["cash"]["survives_horizon"] else f"{months}개월"
        out.append(f'<text x="{ml + max(bw, 2) + 6:.1f}" y="{y + 25}" font-size="11.5" font-weight="700" '
                   f'fill="{color}">{esc(label)}</text>')
    out.append("</svg>")
    return "".join(out)


def svg_cash_paths(results: list[dict], width: int = 960, height: int = 340) -> str:
    """Multi-line cash balance path over the horizon for all scenarios."""
    ml, mr, mt, mb = 76, 18, 44, 38
    pw, ph = width - ml - mr, height - mt - mb
    horizon = max(1, results[0]["horizon_months"])
    all_vals = [p["cash"] for r in results for p in r["path"]]
    lo = min(min(all_vals), 0.0)
    hi = max(max(all_vals), 0.0)
    if math.isclose(lo, hi):
        hi = lo + 1.0
    pad = (hi - lo) * 0.08
    lo -= pad
    hi += pad

    def X(m: int) -> float:
        return ml + pw * m / horizon

    def Y(v: float) -> float:
        return mt + ph - ph * (v - lo) / (hi - lo)

    out = [f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" '
           f'aria-label="시나리오별 현금 잔고 경로" xmlns="http://www.w3.org/2000/svg">']
    # y grid
    for i in range(5):
        v = lo + (hi - lo) * i / 4
        y = Y(v)
        out.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{width - mr}" y2="{y:.1f}" stroke="#eef0f3" stroke-width="1"/>')
        out.append(f'<text x="{ml - 8}" y="{y + 4:.1f}" text-anchor="end" font-size="10.5" fill="#667085">'
                   f'{esc(fmt_krw_compact(v))}</text>')
    # zero line
    if lo < 0 < hi:
        out.append(f'<line x1="{ml}" y1="{Y(0):.1f}" x2="{width - mr}" y2="{Y(0):.1f}" stroke="#b42318" '
                   f'stroke-width="1.2" stroke-dasharray="5 4"/>')
    # x ticks
    step = max(1, horizon // 6)
    for m in range(0, horizon + 1, step):
        out.append(f'<text x="{X(m):.1f}" y="{height - mb + 18}" text-anchor="middle" font-size="10.5" '
                   f'fill="#667085">{m}M</text>')
    # lines
    for i, r in enumerate(results):
        color = SCENARIO_COLORS[i % len(SCENARIO_COLORS)]
        pts = " ".join(f"{X(p['month']):.1f},{Y(p['cash']):.1f}" for p in r["path"])
        out.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2.5" '
                   f'stroke-linecap="round" stroke-linejoin="round"/>')
    # legend
    lx = ml
    for i, r in enumerate(results):
        color = SCENARIO_COLORS[i % len(SCENARIO_COLORS)]
        name = r["scenario"]["name"]
        out.append(f'<rect x="{lx}" y="12" width="12" height="12" rx="2" fill="{color}"/>')
        out.append(f'<text x="{lx + 17}" y="22" font-size="11.5" fill="#344054">{esc(name)}</text>')
        lx += 17 + len(name) * 6.6 + 18
    out.append(f'<text x="{ml + pw / 2:.1f}" y="{height - 6}" text-anchor="middle" font-size="11.5" '
               f'fill="#475467">경과 월 (개월)</text>')
    out.append("</svg>")
    return "".join(out)


def svg_cliff_bar(ratio_pct: float) -> str:
    """Small proximity bar: value/threshold %, with 100% marker."""
    scale_max = max(130.0, math.ceil(ratio_pct / 10.0) * 10)
    width, height = 180, 14
    bw = width * min(ratio_pct, scale_max) / scale_max
    marker = width * 100.0 / scale_max
    color = "#b42318" if ratio_pct > 100 else ("#f79009" if ratio_pct >= 90 else "#12b76a")
    return (f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'xmlns="http://www.w3.org/2000/svg" role="img" aria-label="임계값 근접도">'
            f'<rect x="0" y="1" width="{width}" height="12" rx="3" fill="#f2f4f7"/>'
            f'<rect x="0" y="1" width="{bw:.1f}" height="12" rx="3" fill="{color}"/>'
            f'<line x1="{marker:.1f}" y1="0" x2="{marker:.1f}" y2="{height}" stroke="#475467" stroke-width="1.5"/></svg>')


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------

CSS = """
*{box-sizing:border-box}
body{margin:0;font-family:"Pretendard","Apple SD Gothic Neo","Malgun Gothic","Noto Sans KR",system-ui,-apple-system,"Segoe UI",sans-serif;background:#f5f7fb;color:#101828;line-height:1.5}
.top{background:linear-gradient(135deg,#0f172a 0%,#1e3a8a 55%,#0d9488 100%);color:#fff;padding:30px 0 26px}
.wrap{width:min(1160px,94vw);margin:0 auto}
.eyebrow{margin:0 0 6px;font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#99f6e4;font-weight:600}
.top h1{margin:0;font-size:27px;letter-spacing:-.01em}
.top .lead{margin:8px 0 0;color:#cbd5e1;font-size:13.5px;max-width:800px}
.tag{display:inline-block;padding:2px 9px;border-radius:999px;background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.3);font-size:11px;font-weight:700;margin-left:6px;vertical-align:middle}
main{padding:22px 0 48px;display:flex;flex-direction:column;gap:16px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px}
.card{background:#fff;border:1px solid #e4e7ec;border-radius:14px;padding:16px 18px;box-shadow:0 1px 2px rgba(16,24,40,.04);border-top:4px solid var(--accent,#2f5df5)}
.card h3{margin:0;font-size:15px}
.card .desc{margin:4px 0 10px;font-size:12px;color:#667085;min-height:32px}
.metric{display:flex;justify-content:space-between;gap:8px;font-size:12.5px;padding:4px 0;border-bottom:1px dashed #eaecf0}
.metric:last-of-type{border-bottom:none}
.metric span:first-child{color:#667085}
.metric span:last-child{font-weight:700;font-variant-numeric:tabular-nums}
.badge{display:inline-block;padding:2px 9px;border-radius:999px;font-size:11px;font-weight:700;margin-top:10px}
.badge.good{background:#e7f6ee;color:#067647}
.badge.warn{background:#fef4e6;color:#b54708}
.badge.bad{background:#fdecea;color:#b42318}
.panel{background:#fff;border:1px solid #e4e7ec;border-radius:16px;padding:20px 22px;box-shadow:0 1px 2px rgba(16,24,40,.04)}
.panel h2{margin:0 0 12px;font-size:16px;letter-spacing:-.01em}
.grid2{display:grid;grid-template-columns:1.05fr .95fr;gap:16px}
@media (max-width:900px){.grid2{grid-template-columns:1fr}}
.table-wrap{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}
th,td{padding:9px 10px;border-bottom:1px solid #eaecf0;text-align:left;vertical-align:top}
th{font-size:12px;color:#667085;font-weight:600;background:#f9fafb;white-space:nowrap}
th.amount,td.amount{text-align:right;white-space:nowrap}
td.nowrap{white-space:nowrap}
.pos{color:#067647;font-weight:700}
.neg{color:#b42318;font-weight:700}
.status-ok{color:#067647;font-weight:700}
.status-near{color:#b54708;font-weight:700}
.status-exceeded{color:#b42318;font-weight:700}
.note{margin:10px 0 0;font-size:12px;color:#667085}
.warning-item{font-size:12.5px;color:#93370d;background:#fffaeb;border:1px solid #fedf89;border-radius:8px;padding:6px 10px;margin:4px 0}
.risk-banner{display:flex;gap:10px;align-items:flex-start;border-radius:12px;padding:12px 14px;border:1px solid;font-size:12.5px;transition:background .15s,border-color .15s}
.risk-banner.danger{background:#fef3f2;border-color:#fecdca;color:#912018}
.risk-banner.warn{background:#fffaeb;border-color:#fedf89;color:#93370d}
.risk-banner.ok{background:#ecfdf3;border-color:#abefc6;color:#067647}
.risk-banner .risk-icon{font-size:18px;line-height:1.1}
.risk-banner .risk-title{display:block;font-size:13px;font-weight:700;margin-bottom:4px}
.risk-banner .risk-chips{display:flex;flex-wrap:wrap;gap:6px}
.risk-banner .risk-chip{display:inline-block;background:rgba(255,255,255,.7);border:1px solid currentColor;border-radius:999px;padding:2px 9px;font-size:11.5px;font-weight:600}
footer{color:#667085;font-size:12px}
code{background:#f2f4f7;border-radius:4px;padding:1px 5px;font-size:12px}

.preset-row{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0 14px}
.preset-btn{border:1px solid #d0d5dd;background:#fff;color:#344054;border-radius:999px;padding:6px 14px;font-size:12.5px;font-weight:600;cursor:pointer;display:inline-flex;align-items:center;gap:6px}
.preset-btn .dot{width:9px;height:9px;border-radius:50%;background:var(--dot,#2f5df5);display:inline-block}
.preset-btn:hover{border-color:#2f5df5;color:#2f5df5}
.preset-btn.active{background:#0d9488;border-color:#0d9488;color:#fff}
.preset-btn.ghost{background:#f8fafc;border-style:dashed}
.sim-grid{display:grid;grid-template-columns:.95fr 1.05fr;gap:18px;align-items:start}
@media (max-width:900px){.sim-grid{grid-template-columns:1fr}}
.sim-controls{display:flex;flex-direction:column;gap:14px;background:#f8fafc;border:1px solid #e4e7ec;border-radius:12px;padding:14px 16px}
.slider-row{display:grid;grid-template-columns:1fr auto;gap:6px 10px;font-size:12.5px;font-weight:600;color:#344054}
.slider-row input[type=range]{grid-column:1/-1;width:100%;accent-color:#0d9488;cursor:pointer;min-height:28px;touch-action:manipulation}
.slider-row input[type=range]:focus-visible{outline:2px solid #0d9488;outline-offset:4px;border-radius:6px}
.kbd-hint{margin:8px 0 0;font-size:11.5px;color:#667085}
.kbd-hint kbd{font-family:inherit;border:1px solid #d0d5dd;border-bottom-width:2px;border-radius:5px;padding:0 5px;font-size:10.5px;background:#fff}
.sim-compare{margin-top:4px}
.sim-compare table{font-size:12.5px}
.sim-compare .pos{color:#067647;font-weight:700}
.sim-compare .neg{color:#b42318;font-weight:700}
.slider-val{font-variant-numeric:tabular-nums;color:#0f766e;font-weight:700}
.slider-range{grid-column:1/-1;display:flex;justify-content:space-between;font-size:10.5px;color:#98a2b3;font-weight:500}
.sim-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.sim-tile{background:#fff;border:1px solid #e4e7ec;border-radius:12px;padding:10px 12px;display:flex;flex-direction:column;gap:3px}
.sim-tile.wide{grid-column:1/-1;flex-direction:row;align-items:center;justify-content:space-between}
.sim-tile .lbl{font-size:11.5px;color:#667085;font-weight:600}
.sim-tile .val{font-size:18px;font-weight:700;letter-spacing:-.01em;font-variant-numeric:tabular-nums}
.sim-tile .val.pos{color:#067647}
.sim-tile .val.neg{color:#b42318}
.chart-title{margin:14px 0 4px;font-size:13px;font-weight:700;color:#344054}
.sim-share{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:-6px 0 14px}
.sim-share-msg{font-size:12px;color:#0f766e;word-break:break-all}
.sr-only{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.preset-compare{margin-top:4px}
.preset-compare table{font-size:12.5px}
.tier-pill{display:inline-block;padding:2px 9px;border-radius:999px;font-size:11px;font-weight:700}
.tier-pill.conservative{background:#e7f6ee;color:#067647}
.tier-pill.base{background:#eef2ff;color:#3538cd}
.tier-pill.stress{background:#fdecea;color:#b42318}
.tier-apply{border:1px solid #0d9488;background:#fff;color:#0f766e;border-radius:8px;padding:4px 10px;font-size:11.5px;font-weight:700;cursor:pointer}
.tier-apply:hover{background:#f0fdfa}
.scroll-note{display:none;margin:0 0 6px;font-size:11px;color:#667085}
.related-demos{margin:4px 0 0;padding:14px 16px;border:1px solid #e4e7ec;border-radius:14px;background:#fff}
.related-demos .rd-title{margin:0;font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:#667085}
.related-demos .rd-sub{margin:4px 0 10px;font-size:12px;color:#667085}
.related-demos .rd-list{list-style:none;margin:0;padding:0;display:flex;flex-wrap:wrap;gap:6px}
.related-demos a{display:inline-block;text-decoration:none;color:#344054;border:1px solid #e4e7ec;border-radius:999px;padding:5px 11px;font-size:12px;font-weight:600;line-height:1.35}
.related-demos a:hover{border-color:#475467;color:#101828}
.related-demos a[aria-current="page"]{background:#101828;border-color:#101828;color:#fff}
@media (max-width:480px){.top h1{font-size:22px}.panel{padding:16px 14px}.card .value{font-size:21px}.sim-controls{padding:12px}.preset-btn{padding:5px 11px;font-size:12px}.preset-compare .table-wrap,.sim-compare .table-wrap{-webkit-overflow-scrolling:touch;border:1px solid #eaecf0;border-radius:10px;background:#fff}.preset-compare table,.sim-compare table{font-size:11.5px;min-width:560px}.preset-compare th,.preset-compare td,.sim-compare th,.sim-compare td{padding:6px 7px}.preset-compare th:first-child,.preset-compare td:first-child,.sim-compare th:first-child,.sim-compare td:first-child{position:sticky;left:0;z-index:1;background:#f9fafb;box-shadow:1px 0 0 #eaecf0;min-width:92px;white-space:normal}.sim-compare tbody tr:hover td:first-child,.preset-compare tbody tr:hover td:first-child{background:#f8faff}.scroll-note{display:block}}
@media (max-width:420px){.related-demos{padding:12px}.related-demos .rd-sub{font-size:11.5px}.related-demos a{font-size:11.5px;padding:4px 9px}}
@media print{body{background:#fff}.top{background:#fff;color:#101828;padding:14px 0 10px;border-bottom:2px solid #101828}.top .eyebrow,.top .lead{color:#475467}.related-demos{display:none!important}.panel,.card{box-shadow:none;border-color:#98a2b3;break-inside:avoid}main{padding:12px 0}.table-wrap{overflow:visible}}
"""


SIM_PANEL = """
  <section class="panel" id="simPanel">
    <h2>인터랙티브 시나리오 시뮬레이터 <span class="tag">브라우저에서 즉시 계산</span></h2>
    <p class="note" style="margin-top:0">슬라이더를 움직이면 현금 런웨이 · 손익분기 여유 · 월별 현금 경로 · 절벽 경고가 바로 다시 계산됩니다. 프리셋 버튼은 config/scenarios.json 의 4개 시나리오 값을 그대로 채웁니다. (모든 계산은 이 브라우저 안에서만, 합성 프로필 기준)</p>
    <div class="preset-row" id="simPresets"></div>
    <p class="kbd-hint">슬라이더는 <kbd>←</kbd> <kbd>→</kbd> 키(모바일은 드래그)로도 조절할 수 있고, 현재 값은 보조기술에 <code>aria-valuetext</code> 로 바로 전달됩니다.</p>
    <div class="sim-share">
      <button type="button" class="preset-btn" id="simShareBtn" title="현재 슬라이더 값을 URL 쿼리 파라미터로 담아 링크를 복사합니다">시나리오 링크 복사</button>
      <button type="button" class="preset-btn" id="simCopyBtn" title="현재 시나리오 지표·위험 판정·기준 대비 델타를 텍스트 리포트로 복사합니다">요약 리포트 복사</button>
      <button type="button" class="preset-btn" id="simJsonSaveBtn" title="현재 슬라이더 설정을 stress_setting.json 으로 내려받습니다">설정 JSON 저장</button>
      <button type="button" class="preset-btn" id="simJsonLoadBtn" title="내려받은 설정 JSON을 불러와 슬라이더에 적용합니다">설정 JSON 불러오기</button>
      <input type="file" id="simJsonInput" class="sr-only" accept=".json,application/json" aria-label="시뮬레이터 설정 JSON 불러오기">
      <span class="sim-share-msg" id="simShareMsg" role="status" aria-live="polite"></span>
      <span class="sim-share-msg" id="simCopyMsg" role="status" aria-live="polite"></span>
      <span class="sim-share-msg" id="simJsonMsg" role="status" aria-live="polite"></span>
    </div>
    <div class="sim-grid">
      <div class="sim-controls">
        <label class="slider-row"><span>매출 충격 (Revenue shock)</span><span class="slider-val" id="vRevenue">0%</span>
          <input type="range" id="sRevenue" min="-50" max="20" step="1" value="0" aria-label="매출 충격 퍼센트">
          <span class="slider-range"><span>-50%</span><span>+20%</span></span>
        </label>
        <label class="slider-row"><span>금리 인상 (Rate hike)</span><span class="slider-val" id="vRate">0bp</span>
          <input type="range" id="sRate" min="0" max="400" step="25" value="0" aria-label="금리 인상 베이시스포인트">
          <span class="slider-range"><span>0bp</span><span>+400bp</span></span>
        </label>
        <label class="slider-row"><span>비용/물가 충격 (Cost spike)</span><span class="slider-val" id="vCost">0%</span>
          <input type="range" id="sCost" min="-10" max="40" step="1" value="0" aria-label="비용 및 생활비 충격 퍼센트">
          <span class="slider-range"><span>-10%</span><span>+40%</span></span>
        </label>
        <label class="slider-row"><span>시작 현금 보유액 (Starting cash reserve)</span><span class="slider-val" id="vCash"></span>
          <input type="range" id="sCash" min="0" max="60000000" step="500000" value="20000000" aria-label="시작 현금 보유액">
          <span class="slider-range"><span>0원</span><span>6,000만 원</span></span>
        </label>
        <div id="riskBanner" class="risk-banner ok" role="status" aria-live="polite"></div>
      </div>
      <div class="sim-results">
        <div class="sim-cards" id="simCards"></div>
        <div id="simWarnings"></div>
        <div class="chart-title" style="margin-top:10px">Baseline vs 현재 조정 — 지표 비교</div>
        <div id="simCompare" class="sim-compare" aria-live="polite"></div>
      </div>
    </div>
    <div class="chart-title" style="margin-top:16px">프리셋 3종 동시 미리보기 — 보수 · 기준 · 스트레스 (현재 시작 현금 기준)</div>
    <p class="scroll-note" id="presetScrollNote">← 좌우로 밀어서 표의 나머지 열을 볼 수 있습니다.</p>
    <div id="simPresetCompare" class="preset-compare" aria-live="polite"><!--PRESET_COMPARE--></div>
    <div class="chart-title" style="margin-top:6px">월별 현금 잔고 경로 (사용자 조정 시나리오)</div>
    <div id="simPath"></div>
    <div class="chart-title" style="margin-top:14px">절벽(cliff) 근접도 — 사용자 조정 시나리오</div>
    <div class="table-wrap" id="simCliffs"></div>
    <p class="note">슬라이더 값은 시뮬레이션용이며 저장되지 않습니다. 실제 재무·세무 판단은 전문가와 확인하세요.</p>
  </section>
"""

SIM_JS = r"""
(function () {
  "use strict";
  var profile = JSON.parse(document.getElementById("simProfile").textContent);
  var scenarios = JSON.parse(document.getElementById("simScenarios").textContent);
  var COLORS = ["#2f5df5", "#7c3aed", "#f79009", "#e11d48", "#0d9488", "#334155"];
  var $ = function (id) { return document.getElementById(id); };

  function esc(v) {
    return String(v === null || v === undefined ? "" : v).replace(/[&<>"']/g, function (c) {
      return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c];
    });
  }
  function num(n) { return Math.round(n).toLocaleString("ko-KR"); }
  function fmtKrwCompact(n) {
    var sign = n < 0 ? "-" : ""; n = Math.abs(n);
    if (n >= 100000000) return sign + (n / 100000000).toFixed(1) + "억 원";
    if (n >= 10000) return sign + Math.round(n / 10000).toLocaleString("ko-KR") + "만 원";
    return sign + Math.round(n).toLocaleString("ko-KR") + "원";
  }
  function runwayText(r) {
    return r.cash.survives_horizon ? r.horizon_months + "개월+ (지속 가능)" : r.cash.runway_months + "개월";
  }

  // ---------- v0.5 리스크 알림 판정 (Python assess_risk 와 동일 로직) ----------
  var RISK_RUNWAY_MIN_MONTHS = 6;
  var RISK_DSR_MAX_PCT = 40.0;
  function riskAssessment(r) {
    var m = r.monthly, cash = r.cash;
    var annualDebt = m.debt_service_month1 * 12.0;
    var monthlyDisposable = m.salary + m.revenue - m.business_cost - m.living_cost;
    var annualDisposable = monthlyDisposable * 12.0;
    var dsrPct, dsrUndefined;
    if (annualDisposable > 0) {
      dsrPct = annualDebt / annualDisposable * 100.0;
      dsrUndefined = false;
    } else {
      dsrPct = annualDebt > 0 ? 100.0 : 0.0;
      dsrUndefined = annualDebt > 0;
    }
    var level = "ok", reasons = [];
    if (!cash.survives_horizon) {
      level = "danger";
      if (cash.runway_months !== null && cash.runway_months < RISK_RUNWAY_MIN_MONTHS) {
        reasons.push("현금 런웨이 " + cash.runway_months + "개월 (< " + RISK_RUNWAY_MIN_MONTHS + "개월)");
      } else {
        reasons.push("현금 런웨이 " + cash.runway_months + "개월 (" + r.horizon_months + "개월 내 소진)");
      }
    }
    if (m.net_month1 < 0) {
      level = "danger";
      reasons.push("1개월차 순현금흐름 " + num(m.net_month1) + "원 — 적자");
    }
    if (dsrPct > RISK_DSR_MAX_PCT) {
      if (level !== "danger") level = "warn";
      reasons.push(dsrUndefined ? "DSR 100%+ (> " + RISK_DSR_MAX_PCT + "%, 가처분소득 적자)"
        : "DSR " + dsrPct.toFixed(1) + "% (> " + RISK_DSR_MAX_PCT + "%)");
    }
    return {level: level, dsr_pct: dsrPct, dsr_undefined: dsrUndefined, reasons: reasons};
  }
  function renderRiskBanner(r) {
    var el = $("riskBanner");
    if (!el) return;
    var risk = riskAssessment(r);
    var tone = {danger: {icon: "⛔", title: "위험 경고"}, warn: {icon: "⚠", title: "주의"}, ok: {icon: "✅", title: "정상"}}[risk.level];
    var chips = risk.reasons.length ? risk.reasons : [
      "현금 런웨이 " + runwayText(r) + " (≥ " + RISK_RUNWAY_MIN_MONTHS + "개월)",
      "DSR " + risk.dsr_pct.toFixed(1) + "% (≤ " + RISK_DSR_MAX_PCT + "%)"
    ];
    el.className = "risk-banner " + risk.level;
    el.innerHTML = '<span class="risk-icon" aria-hidden="true">' + tone.icon + '</span>' +
      '<div class="risk-body"><strong class="risk-title">위험 알림: ' + tone.title + '</strong>' +
      '<div class="risk-chips">' + chips.map(function (t) { return '<span class="risk-chip">' + esc(t) + '</span>'; }).join("") + '</div></div>';
  }

  // ---------- v0.7 프리셋 3종(보수 · 기준 · 스트레스) — Python preset_trio() 와 같은 규칙 ----------
  var CONSERVATIVE_PRESET = {
    id: "preset_conservative", name: "Conservative", label_ko: "보수 (완만한 여유 가정)",
    description: "매출 +5% · 비용 -5% · 금리 변동 없음",
    revenue_change_pct: 5, cost_change_pct: -5, rate_change_bp: 0,
    inflation_change_pct: 0, salary_change_pct: 0, fx_change_pct: 0
  };
  function scenarioSeverity(sc) {
    return Math.abs(+sc.revenue_change_pct || 0) + (+sc.cost_change_pct || 0) +
      (+sc.rate_change_bp || 0) / 25 + (+sc.inflation_change_pct || 0) * 5 + Math.abs(+sc.fx_change_pct || 0);
  }
  function presetTrio() {
    var base = null;
    for (var i = 0; i < scenarios.length; i++) if (scenarios[i].id === "baseline") { base = scenarios[i]; break; }
    if (!base) base = {id: "preset_base", name: "Base", label_ko: "기준 (충격 없음)", description: "충격 없음",
      revenue_change_pct: 0, cost_change_pct: 0, rate_change_bp: 0,
      inflation_change_pct: 0, salary_change_pct: 0, fx_change_pct: 0};
    var stress = base, best = -Infinity;
    scenarios.forEach(function (s) { var sev = scenarioSeverity(s); if (sev > best) { best = sev; stress = s; } });
    return [
      {tier: "conservative", tier_label: "보수", scenario: CONSERVATIVE_PRESET},
      {tier: "base", tier_label: "기준", scenario: base},
      {tier: "stress", tier_label: "스트레스", scenario: stress}
    ];
  }

  // ---------- 시뮬레이션 엔진 (Python simulate_scenario 와 동일 로직) ----------
  function simulate(profile, scenario, cashOverride) {
    var horizon = parseInt(profile.horizon_months, 10);
    var m = profile.monthly, ass = profile.assumptions || {}, debt = profile.debt;

    var revenue0 = Number(m.business_revenue_krw) * (1.0 + scenario.revenue_change_pct / 100.0);
    var fx_share = Number(ass.fx_linked_cost_share_pct || 0) / 100.0;
    var fx_factor = 1.0 + fx_share * scenario.fx_change_pct / 100.0;
    var cost0 = Number(m.business_cost_krw) * (1.0 + scenario.cost_change_pct / 100.0) * fx_factor;
    var living0 = Number(m.living_cost_krw) * (1.0 + scenario.cost_change_pct / 100.0);
    var salary0 = Number(m.salary_net_krw) * (1.0 + scenario.salary_change_pct / 100.0);
    var tax_m = Number(m.tax_reserve_krw);
    var health_m = Number(m.health_insurance_krw);

    var base_rate = Number(debt.annual_rate_pct);
    var rate_delta = scenario.rate_change_bp / 100.0;
    var balance = Number(debt.balance_krw);
    var base_payment = Number(debt.monthly_payment_krw);

    var annual_infl = Number(ass.base_inflation_pct || 0) + scenario.inflation_change_pct;
    var monthly_growth = annual_infl > -100.0 ? Math.pow(1.0 + annual_infl / 100.0, 1.0 / 12.0) : 0.0;

    var cash = cashOverride !== undefined && cashOverride !== null ? cashOverride : Number(profile.cash_reserve_krw);
    var startCash = cash;
    var path = [{month: 0, cash: cash}];
    var net_total = 0.0, debt_service_total = 0.0;
    var runway = cash < 0 ? 0 : null;
    var month1 = null;

    for (var month = 1; month <= horizon; month++) {
      var infl_t = Math.pow(monthly_growth, month - 1);
      var cost_t = cost0 * infl_t;
      var living_t = living0 * infl_t;
      var debt_service = 0.0;
      if (balance > 0.0) {
        var interest_base = balance * base_rate / 100.0 / 12.0;
        var extra_interest = balance * rate_delta / 100.0 / 12.0;
        var payment = base_payment + extra_interest;
        var principal = base_payment - interest_base;
        if (principal <= 0) { principal = 0.0; payment = interest_base + extra_interest; }
        if (principal > balance) { principal = balance; payment = principal + interest_base + extra_interest; }
        balance -= principal;
        debt_service = payment;
      }
      var net = salary0 + revenue0 - cost_t - living_t - debt_service - tax_m - health_m;
      cash += net;
      net_total += net;
      debt_service_total += debt_service;
      var rec = {month: month, cash: cash, net: net, debt_service: debt_service};
      path.push(rec);
      if (month1 === null) month1 = rec;
      if (cash < 0 && runway === null) runway = month - 1;
    }

    var avg_net = net_total / horizon;
    var survives = runway === null;
    // 1개월차 기준 손익분기 매출 (infl_t=1 → cost_t=cost0, living_t=living0)
    var breakeven_revenue = cost0 + living0 + month1.debt_service + tax_m + health_m - salary0;
    var buffer_krw = revenue0 - breakeven_revenue;
    var buffer_pct = revenue0 > 0 ? buffer_krw / revenue0 * 100.0 : 0.0;

    var metric_values = {
      annual_business_revenue_krw: revenue0 * 12.0,
      annual_business_income_krw: (revenue0 - cost0) * 12.0,
      annual_salary_krw: salary0 * 12.0
    };
    var near_ratio = Number(ass.cliff_near_ratio !== undefined ? ass.cliff_near_ratio : 0.9);
    var cliffs = (profile.cliffs || []).map(function (cliff) {
      var val = metric_values[cliff.metric];
      var threshold = Number(cliff.threshold_krw || 0);
      if (val === undefined || threshold <= 0) {
        return {id: cliff.id || "?", label: cliff.label || "?", metric: cliff.metric || "?", value: val,
          threshold: threshold, ratio_pct: null, status: "unknown", note: cliff.note || "", gap_krw: null};
      }
      var ratio = val / threshold;
      var status = ratio > 1.0 ? "exceeded" : (ratio >= near_ratio ? "near" : "ok");
      return {id: cliff.id || "?", label: cliff.label || "?", metric: cliff.metric || "?",
        value: val, threshold: threshold, ratio_pct: ratio * 100.0, status: status,
        note: cliff.note || "", gap_krw: threshold - val};
    });

    var warnings = [];
    cliffs.forEach(function (c) {
      if (c.status === "exceeded") warnings.push(c.label + ": 기준 초과 (" + c.ratio_pct.toFixed(0) + "%)");
      else if (c.status === "near") warnings.push(c.label + ": 임계값의 " + c.ratio_pct.toFixed(0) + "% — 여유 " + num(c.gap_krw) + "원");
    });
    if (!survives) warnings.push("현금 런웨이 " + runway + "개월 — " + horizon + "개월 기간 내 현금 소진");
    if (buffer_pct < 10.0) warnings.push("손익분기 매출 여유 " + buffer_pct.toFixed(1) + "% — 매출 소폭 하락에도 적자 전환 위험");
    if (avg_net < 0) warnings.push("평균 월 순현금흐름 " + num(avg_net) + "원 — 구조적 적자");

    return {
      scenario: scenario, horizon_months: horizon,
      monthly: {
        revenue: revenue0, business_cost: cost0, living_cost: living0, salary: salary0,
        tax_reserve: tax_m, health_insurance: health_m,
        debt_service_month1: month1.debt_service, net_month1: month1.net,
        avg_net: avg_net, net_total: net_total
      },
      cash: {
        start: startCash, end: path[path.length - 1].cash,
        min: Math.min.apply(null, path.map(function (p) { return p.cash; })),
        runway_months: runway, survives_horizon: survives
      },
      break_even: {revenue_month1: breakeven_revenue, buffer_krw: buffer_krw, buffer_pct: buffer_pct},
      annual: {business_revenue_krw: revenue0 * 12.0, business_income_krw: (revenue0 - cost0) * 12.0},
      cliffs: cliffs, warnings: warnings, debt_service_total: debt_service_total, path: path
    };
  }

  // ---------- SVG ----------
  function svgCashPath(r, width, height) {
    width = width || 960; height = height || 320;
    var ml = 86, mr = 18, mt = 24, mb = 34;
    var pw = width - ml - mr, ph = height - mt - mb;
    var horizon = Math.max(1, r.horizon_months);
    var vals = r.path.map(function (p) { return p.cash; }).concat([0]);
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals);
    if (lo === hi) hi = lo + 1;
    var pad = (hi - lo) * 0.08; lo -= pad; hi += pad;
    function X(m) { return ml + pw * m / horizon; }
    function Y(v) { return mt + ph - ph * (v - lo) / (hi - lo); }
    var out = ['<svg viewBox="0 0 ' + width + " " + height + '" width="100%" role="img" ' +
      'aria-label="사용자 조정 시나리오의 월별 현금 잔고 경로" xmlns="http://www.w3.org/2000/svg">'];
    for (var i = 0; i < 5; i++) {
      var v = lo + (hi - lo) * i / 4, y = Y(v);
      out.push('<line x1="' + ml + '" y1="' + y.toFixed(1) + '" x2="' + (width - mr) + '" y2="' + y.toFixed(1) + '" stroke="#eef0f3" stroke-width="1"/>');
      out.push('<text x="' + (ml - 8) + '" y="' + (y + 4).toFixed(1) + '" text-anchor="end" font-size="10.5" fill="#667085">' + esc(fmtKrwCompact(v)) + "</text>");
    }
    if (lo < 0 && hi > 0) {
      out.push('<line x1="' + ml + '" y1="' + Y(0).toFixed(1) + '" x2="' + (width - mr) + '" y2="' + Y(0).toFixed(1) + '" stroke="#b42318" stroke-width="1.2" stroke-dasharray="5 4"/>');
    }
    var step = Math.max(1, Math.floor(horizon / 6));
    for (var mm = 0; mm <= horizon; mm += step) {
      out.push('<text x="' + X(mm).toFixed(1) + '" y="' + (height - mb + 18) + '" text-anchor="middle" font-size="10.5" fill="#667085">' + mm + "M</text>");
    }
    var pts = r.path.map(function (p) { return X(p.month).toFixed(1) + "," + Y(p.cash).toFixed(1); }).join(" ");
    var lineColor = r.cash.survives_horizon ? "#0d9488" : "#e11d48";
    out.push('<polyline points="' + pts + '" fill="none" stroke="' + lineColor + '" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>');
    var last = r.path[r.path.length - 1];
    out.push('<circle cx="' + X(last.month).toFixed(1) + '" cy="' + Y(last.cash).toFixed(1) + '" r="4.5" fill="' + lineColor + '"/>');
    out.push('<text x="' + X(last.month).toFixed(1) + '" y="' + (Y(last.cash) - 10).toFixed(1) + '" text-anchor="end" font-size="11.5" font-weight="700" fill="' + lineColor + '">기말 ' + esc(fmtKrwCompact(last.cash)) + "</text>");
    out.push('<text x="' + (ml + pw / 2).toFixed(1) + '" y="' + (height - 6) + '" text-anchor="middle" font-size="11.5" fill="#475467">경과 월 (개월)</text>');
    out.push("</svg>");
    return out.join("");
  }

  function svgCliffBar(ratioPct) {
    var scaleMax = Math.max(130.0, Math.ceil(ratioPct / 10.0) * 10);
    var width = 180, height = 14;
    var bw = width * Math.min(ratioPct, scaleMax) / scaleMax;
    var marker = width * 100.0 / scaleMax;
    var color = ratioPct > 100 ? "#b42318" : (ratioPct >= 90 ? "#f79009" : "#12b76a");
    return '<svg viewBox="0 0 ' + width + " " + height + '" width="' + width + '" height="' + height +
      '" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="임계값 근접도">' +
      '<rect x="0" y="1" width="' + width + '" height="12" rx="3" fill="#f2f4f7"/>' +
      '<rect x="0" y="1" width="' + bw.toFixed(1) + '" height="12" rx="3" fill="' + color + '"/>' +
      '<line x1="' + marker.toFixed(1) + '" y1="0" x2="' + marker.toFixed(1) + '" y2="' + height + '" stroke="#475467" stroke-width="1.5"/></svg>';
  }

  // ---------- 렌더 ----------
  function updateLabels() {
    var rev = +$("sRevenue").value, rate = +$("sRate").value, cost = +$("sCost").value, cash = +$("sCash").value;
    $("vRevenue").textContent = (rev > 0 ? "+" : "") + rev + "%";
    $("vRate").textContent = (rate > 0 ? "+" : "") + rate + "bp" + (rate ? " (+" + (rate / 100).toFixed(2) + "%p)" : "");
    $("vCost").textContent = (cost > 0 ? "+" : "") + cost + "%";
    $("vCash").textContent = fmtKrwCompact(cash);
    setAriaValuetext();
  }

  // ---------- v0.6 슬라이더 접근성: aria-valuetext 즉시 갱신 ----------
  function setAriaValuetext() {
    var rev = +$("sRevenue").value, rate = +$("sRate").value, cost = +$("sCost").value, cash = +$("sCash").value;
    if ($("sRevenue")) $("sRevenue").setAttribute("aria-valuetext", "매출 충격 " + (rev > 0 ? "+" : "") + rev + "%");
    if ($("sRate")) $("sRate").setAttribute("aria-valuetext", "금리 인상 +" + rate + "bp");
    if ($("sCost")) $("sCost").setAttribute("aria-valuetext", "비용·물가 충격 " + (cost > 0 ? "+" : "") + cost + "%");
    if ($("sCash")) $("sCash").setAttribute("aria-valuetext", "시작 현금 " + fmtKrwCompact(cash));
  }

  // ---------- v0.6 Baseline vs 현재 조정 비교 ----------
  function compareMetrics(baseR, r) {
    return [
      {label: "월 순현금흐름 (1개월차)", base: baseR.monthly.net_month1, cur: r.monthly.net_month1, kind: "krw", better: 1},
      {label: "평균 월 순현금흐름", base: baseR.monthly.avg_net, cur: r.monthly.avg_net, kind: "krw", better: 1},
      {label: "기말 현금 (" + r.horizon_months + "개월)", base: baseR.cash.end, cur: r.cash.end, kind: "krw", better: 1},
      {label: "손익분기 매출 여유", base: baseR.break_even.buffer_pct, cur: r.break_even.buffer_pct, kind: "pct", better: 1},
      {label: "월 부채 서비스 (1개월차)", base: baseR.monthly.debt_service_month1, cur: r.monthly.debt_service_month1, kind: "krw", better: -1}
    ];
  }
  function fmtMetric(v, kind) {
    return kind === "pct" ? v.toFixed(1) + "%" : num(v) + "원";
  }
  function deltaText(d, kind) {
    var sign = d > 0 ? "+" : "";
    if (kind === "pct") return sign + d.toFixed(1) + "%p";
    return sign + num(d) + "원";
  }
  function renderCompare(baseR, r) {
    var el = $("simCompare");
    if (!el) return;
    var rows = compareMetrics(baseR, r);
    var html = "<div class='table-wrap'><table><thead><tr><th>지표</th><th class='amount'>Baseline</th><th class='amount'>현재 조정</th><th class='amount'>변화 (Δ)</th></tr></thead><tbody>";
    rows.forEach(function (m) {
      var d = m.cur - m.base;
      var cls = Math.abs(d) < 1e-9 ? "" : (d * m.better > 0 ? "pos" : "neg");
      html += "<tr><td>" + esc(m.label) + "</td><td class='amount'>" + esc(fmtMetric(m.base, m.kind)) + "</td><td class='amount'>" + esc(fmtMetric(m.cur, m.kind)) + "</td><td class='amount " + cls + "'>" + esc(deltaText(d, m.kind)) + "</td></tr>";
    });
    var same = runwayText(baseR) === runwayText(r);
    html += "<tr><td>현금 런웨이</td><td class='amount'>" + esc(runwayText(baseR)) + "</td><td class='amount'>" + esc(runwayText(r)) + "</td><td class='amount">" + (same ? "동일" : "변화") + "</td></tr>" + "</tbody></table></div>" +
      "<p class='note' style='margin-top:6px'>변화(Δ)는 현재 조정 − Baseline. 초록은 개선 방향(현금·여유 증가 또는 부채 상환 감소), 빨강은 악화 방향입니다.</p>";
    el.innerHTML = html;
  }

  // ---------- v0.7 프리셋 3종 동시 미리보기 비교표 (현재 시작 현금 기준) ----------
  function renderPresetCompare(cash) {
    var el = $("simPresetCompare");
    if (!el) return;
    var trio = presetTrio();
    var html = "<div class='table-wrap'><table><thead><tr><th>프리셋</th><th>시나리오</th><th class='amount'>월 순현금 (1M)</th><th class='amount'>평균 월 순현금</th><th>런웨이</th><th class='amount'>기말 현금</th><th class='amount'>손익분기 여유</th><th>위험 판정</th><th>적용</th></tr></thead><tbody>";
    trio.forEach(function (item, idx) {
      var r = simulate(profile, item.scenario, cash);
      var risk = riskAssessment(r);
      var tone = {danger: "neg", warn: "status-near", ok: "status-ok"}[risk.level];
      var label = {danger: "위험 경고", warn: "주의", ok: "정상"}[risk.level];
      var netTone = r.monthly.net_month1 >= 0 ? "pos" : "neg";
      html += "<tr data-tier='" + item.tier + "'><td class='nowrap'><span class='tier-pill " + item.tier + "'>" + esc(item.tier_label) + "</span></td>" +
        "<td>" + esc(item.scenario.label_ko || item.scenario.name) + "</td>" +
        "<td class='amount " + netTone + "'>" + num(r.monthly.net_month1) + "원</td>" +
        "<td class='amount " + netTone + "'>" + num(r.monthly.avg_net) + "원</td>" +
        "<td class='nowrap'>" + esc(runwayText(r)) + "</td>" +
        "<td class='amount'>" + esc(fmtKrwCompact(r.cash.end)) + "</td>" +
        "<td class='amount'>" + r.break_even.buffer_pct.toFixed(1) + "%</td>" +
        "<td class='nowrap " + tone + "'>" + label + "</td>" +
        "<td class='nowrap'><button type='button' class='tier-apply' data-tier-idx='" + idx + "' title='이 프리셋을 슬라이더에 적용합니다'>적용</button></td></tr>";
    });
    html += "</tbody></table></div><p class='note' style='margin-top:6px'>세 프리셋을 지금 설정한 시작 현금으로 동시에 계산합니다. ‘적용’을 누르면 그 프리셋 값이 슬라이더에 채워집니다. 스트레스 프리셋은 설정된 시나리오 중 충격 강도가 가장 큰 것입니다.</p>";
    el.innerHTML = html;
  }

  function buildSummaryText(baseR, r) {
    var sc = r.scenario, risk = riskAssessment(r);
    var levelLabel = {danger: "위험 경고", warn: "주의", ok: "정상"}[risk.level];
    var lines = ["[Personal Stress Engine 시나리오 요약]"];
    lines.push("조정값: 매출 충격 " + (sc.revenue_change_pct > 0 ? "+" : "") + sc.revenue_change_pct + "% · 금리 인상 +" + sc.rate_change_bp + "bp · 비용/물가 " + (sc.cost_change_pct > 0 ? "+" : "") + sc.cost_change_pct + "% · 시작 현금 " + fmtKrwCompact(+$("sCash").value));
    lines.push("월 순현금흐름(1M): " + num(r.monthly.net_month1) + "원 · 평균 월 순현금흐름: " + num(r.monthly.avg_net) + "원");
    lines.push("현금 런웨이: " + runwayText(r) + " · 기말 현금: " + fmtKrwCompact(r.cash.end) + " · 손익분기 매출 여유: " + r.break_even.buffer_pct.toFixed(1) + "%");
    lines.push("위험 판정: " + levelLabel + (risk.reasons.length ? " — " + risk.reasons.join("; ") : " — 특이 경고 없음"));
    lines.push("Baseline 대비:");
    compareMetrics(baseR, r).forEach(function (m) {
      lines.push("  - " + m.label + ": " + fmtMetric(m.base, m.kind) + " → " + fmtMetric(m.cur, m.kind) + " (" + deltaText(m.cur - m.base, m.kind) + ")");
    });
    lines.push("경고: " + (r.warnings.length ? r.warnings.join(" | ") : "없음"));
    lines.push("※ 합성 프로필 기준 · 브라우저 로컬 계산(업로드 없음) · 재무·세무 조언 아님");
    return lines.join("\n");
  }

  function renderSim() {
    var sc = {
      id: "custom", name: "사용자 조정", label_ko: "", description: "",
      revenue_change_pct: +$("sRevenue").value, cost_change_pct: +$("sCost").value,
      rate_change_bp: +$("sRate").value, inflation_change_pct: 0,
      salary_change_pct: 0, fx_change_pct: 0
    };
    var r = simulate(profile, sc, +$("sCash").value);
    var horizon = r.horizon_months;
    var netTone = r.monthly.net_month1 >= 0 ? "pos" : "neg";
    var verdict = (!r.cash.survives_horizon || r.monthly.net_month1 < 0)
      ? '<span class="badge bad">현금 소진 위험</span>'
      : (r.warnings.length ? '<span class="badge warn">주의 필요</span>' : '<span class="badge good">충격 흡수 여유</span>');

    $("simCards").innerHTML =
      '<div class="sim-tile"><span class="lbl">월 순현금흐름 (1개월차)</span><span class="val ' + netTone + '">' + num(r.monthly.net_month1) + "원</span></div>" +
      '<div class="sim-tile"><span class="lbl">평균 월 순현금흐름</span><span class="val ' + netTone + '">' + num(r.monthly.avg_net) + "원</span></div>" +
      '<div class="sim-tile"><span class="lbl">현금 런웨이</span><span class="val">' + esc(runwayText(r)) + "</span></div>" +
      '<div class="sim-tile"><span class="lbl">기말 현금 (' + horizon + '개월)</span><span class="val">' + esc(fmtKrwCompact(r.cash.end)) + "</span></div>" +
      '<div class="sim-tile"><span class="lbl">손익분기 매출 여유</span><span class="val">' + r.break_even.buffer_pct.toFixed(1) + "%</span></div>" +
      '<div class="sim-tile"><span class="lbl">월 부채 서비스 (1개월차)</span><span class="val">' + num(r.monthly.debt_service_month1) + "원</span></div>" +
      '<div class="sim-tile wide"><span class="lbl">판정</span><span class="val">' + verdict + "</span></div>";

    $("simWarnings").innerHTML = r.warnings.length
      ? r.warnings.map(function (w) { return "<div class=\"warning-item\">⚠ " + esc(w) + "</div>"; }).join("")
      : "<div class=\"warning-item\" style=\"background:#ecfdf3;border-color:#abefc6;color:#067647\">경고 없음 — 설정한 충격을 흡수합니다.</div>";

    $("simPath").innerHTML = svgCashPath(r);

    renderRiskBanner(r);
    var baseSc = scenarios[0] || {id: "baseline", revenue_change_pct: 0, cost_change_pct: 0, rate_change_bp: 0, inflation_change_pct: 0, salary_change_pct: 0, fx_change_pct: 0};
    renderCompare(simulate(profile, baseSc, +$("sCash").value), r);
    renderPresetCompare(+$("sCash").value);

    $("simCliffs").innerHTML = "<table><thead><tr><th>절벽 항목</th><th class=\"amount\">연환산 값</th><th class=\"amount\">임계값</th><th>근접도</th><th class=\"amount\">여유</th></tr></thead><tbody>" +
      r.cliffs.map(function (c) {
        if (c.ratio_pct === null) {
          return "<tr><td>" + esc(c.label) + "</td><td class=\"amount\">—</td><td class=\"amount\">—</td><td>측정 불가</td><td class=\"amount\">—</td></tr>";
        }
        var cls = c.status === "exceeded" ? "status-exceeded" : (c.status === "near" ? "status-near" : "status-ok");
        var tag = c.status === "exceeded" ? "초과 ⛔" : (c.status === "near" ? "근접 ⚠" : "여유");
        return "<tr><td>" + esc(c.label) + "</td><td class=\"amount\">" + num(c.value) + "원</td>" +
          "<td class=\"amount\">" + num(c.threshold) + "원</td>" +
          "<td class=\"nowrap\">" + svgCliffBar(c.ratio_pct) + " <span class=\"" + cls + "\">" + c.ratio_pct.toFixed(0) + "% " + tag + "</span></td>" +
          "<td class=\"amount\">" + (c.gap_krw >= 0 ? "+" : "") + num(c.gap_krw) + "원</td></tr>";
      }).join("") + "</tbody></table>";

    Array.prototype.forEach.call(document.querySelectorAll("#simPresets .preset-btn"), function (b) {
      b.classList.toggle("active", b.getAttribute("data-active") === "1");
    });
  }

  function applyScenario(sc, presetIdx) {
    $("sRevenue").value = sc.revenue_change_pct;
    $("sRate").value = sc.rate_change_bp;
    $("sCost").value = sc.cost_change_pct;
    $("sCash").value = profile.cash_reserve_krw;
    Array.prototype.forEach.call(document.querySelectorAll("#simPresets .preset-btn"), function (b, i) {
      b.setAttribute("data-active", i === presetIdx ? "1" : "0");
    });
    updateLabels();
    renderSim();
  }

  // ---------- 프리셋 버튼 ----------
  $("simPresets").innerHTML = scenarios.map(function (sc, i) {
    return '<button type="button" class="preset-btn" data-idx="' + i + '" data-active="0" ' +
      'style="--dot:' + COLORS[i % COLORS.length] + '"><span class="dot"></span>' + esc(sc.label_ko || sc.name) + "</button>";
  }).join("") + '<button type="button" class="preset-btn ghost" id="simReset">슬라이더 초기화</button>';

  $("simPresets").addEventListener("click", function (ev) {
    var btn = ev.target.closest ? ev.target.closest("button") : null;
    if (!btn) return;
    if (btn.id === "simReset") {
      $("sRevenue").value = 0; $("sRate").value = 0; $("sCost").value = 0; $("sCash").value = profile.cash_reserve_krw;
      Array.prototype.forEach.call(document.querySelectorAll("#simPresets .preset-btn"), function (b) { b.setAttribute("data-active", "0"); });
      updateLabels(); renderSim();
      return;
    }
    var idx = parseInt(btn.getAttribute("data-idx"), 10);
    if (!isNaN(idx) && scenarios[idx]) applyScenario(scenarios[idx], idx);
  });

  ["sRevenue", "sRate", "sCost", "sCash"].forEach(function (id) {
    $(id).addEventListener("input", function () {
      Array.prototype.forEach.call(document.querySelectorAll("#simPresets .preset-btn"), function (b) { b.setAttribute("data-active", "0"); });
      updateLabels(); renderSim();
    });
  });

  // ---------- URL 쿼리 파라미터 공유 (v0.4) ----------
  function clampNum(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

  function applyQueryParams() {
    if (typeof URLSearchParams === "undefined") return false;
    var qs = new URLSearchParams(window.location.search);
    if (!qs.has("rev") && !qs.has("rate") && !qs.has("cost") && !qs.has("cash")) return false;
    var revEl = $("sRevenue"), rateEl = $("sRate"), costEl = $("sCost"), cashEl = $("sCash");
    if (qs.has("rev")) revEl.value = clampNum(parseInt(qs.get("rev"), 10) || 0, +revEl.min, +revEl.max);
    if (qs.has("rate")) rateEl.value = clampNum(parseInt(qs.get("rate"), 10) || 0, +rateEl.min, +rateEl.max);
    if (qs.has("cost")) costEl.value = clampNum(parseInt(qs.get("cost"), 10) || 0, +costEl.min, +costEl.max);
    if (qs.has("cash")) cashEl.value = clampNum(parseInt(qs.get("cash"), 10) || 0, +cashEl.min, +cashEl.max);
    return true;
  }

  function shareScenario() {
    var rev = +$("sRevenue").value, rate = +$("sRate").value, cost = +$("sCost").value, cash = +$("sCash").value;
    var qs = "?rev=" + rev + "&rate=" + rate + "&cost=" + cost + "&cash=" + cash;
    var url = window.location.origin + window.location.pathname + qs;
    var msg = $("simShareMsg");
    if (window.history && window.history.replaceState) window.history.replaceState(null, "", qs);
    function done(ok) {
      if (!msg) return;
      msg.textContent = (ok ? "시나리오 링크를 복사했습니다: " : "복사 권한이 없어 링크를 표시합니다 — 직접 복사하세요: ") + url;
    }
    if (msg) msg.textContent = "링크: " + url;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(url).then(function () { done(true); }, function () { done(false); });
    } else { done(false); }
  }

  var shareBtn = $("simShareBtn");
  if (shareBtn) shareBtn.addEventListener("click", shareScenario);

  // ---------- v0.6 요약 리포트 복사 ----------
  function copyTextFallback(text) {
    try {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "readonly");
      ta.style.position = "fixed";
      ta.style.top = "-1000px";
      document.body.appendChild(ta);
      ta.select();
      var ok = document.execCommand("copy");
      document.body.removeChild(ta);
      return ok;
    } catch (err) { return false; }
  }
  var copyBtn = $("simCopyBtn");
  if (copyBtn) copyBtn.addEventListener("click", function () {
    var sc = {
      id: "custom", name: "사용자 조정", label_ko: "", description: "",
      revenue_change_pct: +$("sRevenue").value, cost_change_pct: +$("sCost").value,
      rate_change_bp: +$("sRate").value, inflation_change_pct: 0,
      salary_change_pct: 0, fx_change_pct: 0
    };
    var r = simulate(profile, sc, +$("sCash").value);
    var baseSc = scenarios[0] || {id: "baseline", revenue_change_pct: 0, cost_change_pct: 0, rate_change_bp: 0, inflation_change_pct: 0, salary_change_pct: 0, fx_change_pct: 0};
    var text = buildSummaryText(simulate(profile, baseSc, +$("sCash").value), r);
    var msg = $("simCopyMsg");
    function done(ok) {
      if (msg) msg.textContent = ok ? "요약 리포트를 클립보드에 복사했습니다 (" + text.split("\n").length + "줄)." : "클립보드 접근 불가 — 요약을 화면에 표시했습니다.";
      if (!ok) setMessage(text);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { done(true); }, function () { done(copyTextFallback(text)); });
    } else { done(copyTextFallback(text)); }
  });
  function setMessage(text) {
    var msg = $("simCopyMsg");
    if (msg) { msg.textContent = text; msg.style.whiteSpace = "pre-wrap"; }
  }

  // ---------- v0.7 프리셋 적용 버튼 · 설정 JSON 저장/불러오기 ----------
  var presetCompareEl = $("simPresetCompare");
  if (presetCompareEl) presetCompareEl.addEventListener("click", function (ev) {
    var btn = ev.target.closest ? ev.target.closest("button.tier-apply") : null;
    if (!btn) return;
    var idx = parseInt(btn.getAttribute("data-tier-idx"), 10);
    var trio = presetTrio();
    if (isNaN(idx) || !trio[idx]) return;
    var sc = trio[idx].scenario;
    function clampTo(el, v) { return Math.max(+el.min, Math.min(+el.max, +v || 0)); }
    $("sRevenue").value = clampTo($("sRevenue"), sc.revenue_change_pct);
    $("sRate").value = clampTo($("sRate"), sc.rate_change_bp);
    $("sCost").value = clampTo($("sCost"), sc.cost_change_pct);
    Array.prototype.forEach.call(document.querySelectorAll("#simPresets .preset-btn"), function (b) { b.setAttribute("data-active", "0"); });
    updateLabels();
    renderSim();
    var msg = $("simJsonMsg");
    if (msg) msg.textContent = trio[idx].tier_label + " 프리셋 적용: " + (sc.label_ko || sc.name);
  });

  function currentSetting() {
    return {
      version: 1,
      saved_at: new Date().toISOString(),
      revenue_change_pct: +$("sRevenue").value,
      rate_change_bp: +$("sRate").value,
      cost_change_pct: +$("sCost").value,
      starting_cash_krw: +$("sCash").value
    };
  }
  var SETTING_FIELDS = [["revenue_change_pct", "sRevenue"], ["rate_change_bp", "sRate"], ["cost_change_pct", "sCost"], ["starting_cash_krw", "sCash"]];
  function parseSettingJson(text) {
    var obj;
    try { obj = JSON.parse(text); }
    catch (e) { return {error: "JSON 파싱 오류 — 올바른 JSON 파일이 아닙니다."}; }
    if (!obj || typeof obj !== "object" || Array.isArray(obj)) return {error: "설정 JSON 은 객체여야 합니다."};
    var out = {}, clamped = false;
    for (var i = 0; i < SETTING_FIELDS.length; i++) {
      var key = SETTING_FIELDS[i][0], el = $(SETTING_FIELDS[i][1]);
      if (!(key in obj)) return {error: "필수 항목이 없습니다: " + key};
      var raw = obj[key];
      if (typeof raw === "boolean" || raw === null || raw === "" || typeof raw === "object") return {error: key + " 값이 숫자가 아닙니다."};
      var n = Number(raw);
      if (!isFinite(n)) return {error: key + " 값이 숫자가 아닙니다."};
      var c = Math.max(+el.min, Math.min(+el.max, n));
      if (c !== n) clamped = true;
      out[key] = c;
    }
    return {setting: out, clamped: clamped};
  }
  function applySetting(setting) {
    $("sRevenue").value = setting.revenue_change_pct;
    $("sRate").value = setting.rate_change_bp;
    $("sCost").value = setting.cost_change_pct;
    $("sCash").value = setting.starting_cash_krw;
    Array.prototype.forEach.call(document.querySelectorAll("#simPresets .preset-btn"), function (b) { b.setAttribute("data-active", "0"); });
    updateLabels();
    renderSim();
  }
  var jsonSaveBtn = $("simJsonSaveBtn");
  if (jsonSaveBtn) jsonSaveBtn.addEventListener("click", function () {
    var payload = JSON.stringify(currentSetting(), null, 2) + "\n";
    var blob = new Blob([payload], {type: "application/json;charset=utf-8"});
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url; a.download = "stress_setting.json";
    document.body.appendChild(a); a.click(); document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
    var msgEl = $("simJsonMsg");
    if (msgEl) msgEl.textContent = "현재 설정을 stress_setting.json 으로 저장했습니다.";
  });
  var jsonInput = $("simJsonInput");
  var jsonLoadBtn = $("simJsonLoadBtn");
  if (jsonLoadBtn && jsonInput) jsonLoadBtn.addEventListener("click", function () { jsonInput.click(); });
  if (jsonInput) jsonInput.addEventListener("change", function () {
    var f = jsonInput.files && jsonInput.files[0];
    if (!f) return;
    var reader = new FileReader();
    reader.onload = function () {
      var parsed = parseSettingJson(String(reader.result));
      var msgEl = $("simJsonMsg");
      if (parsed.error) {
        if (msgEl) msgEl.textContent = "불러오기 실패: " + parsed.error + " — 기존 설정을 유지합니다.";
        return;
      }
      applySetting(parsed.setting);
      if (msgEl) msgEl.textContent = "설정을 불러왔습니다: " + f.name + (parsed.clamped ? " (슬라이더 범위 밖 값은 범위 안으로 조정)" : "");
    };
    reader.readAsText(f, "utf-8");
    jsonInput.value = "";
  });

  applyQueryParams();
  updateLabels();
  renderSim();
})();
"""


def status_badge(status: str) -> str:
    if status == "exceeded":
        return '<span class="badge bad">기준 초과</span>'
    if status == "near":
        return '<span class="badge warn">임계값 근접</span>'
    return '<span class="badge good">여유 있음</span>'


def render_html(results: list[dict], profile: dict) -> str:
    horizon = results[0]["horizon_months"]

    cards = []
    for i, r in enumerate(results):
        sc = r["scenario"]
        color = SCENARIO_COLORS[i % len(SCENARIO_COLORS)]
        runway = runway_text(r)
        net_tone = "pos" if r["monthly"]["net_month1"] >= 0 else "neg"
        if r["cash"]["survives_horizon"] and not r["warnings"]:
            badge = '<span class="badge good">충격 흡수 여유</span>'
        elif not r["cash"]["survives_horizon"] or r["monthly"]["net_month1"] < 0:
            badge = '<span class="badge bad">현금 소진 위험</span>'
        else:
            badge = '<span class="badge warn">주의 필요</span>'
        cards.append(f"""
      <div class="card" style="--accent:{color}">
        <h3>{esc(sc['name'])}</h3>
        <p class="desc">{esc(sc.get('label_ko', ''))} — {esc(sc.get('description', ''))}</p>
        <div class="metric"><span>월 순현금흐름 (1개월차)</span><span class="{net_tone}">{r['monthly']['net_month1']:,.0f}원</span></div>
        <div class="metric"><span>평균 월 순현금흐름</span><span class="{net_tone}">{r['monthly']['avg_net']:,.0f}원</span></div>
        <div class="metric"><span>현금 런웨이</span><span>{esc(runway)}</span></div>
        <div class="metric"><span>기말 현금 ({horizon}개월)</span><span>{fmt_krw_compact(r['cash']['end'])}</span></div>
        <div class="metric"><span>손익분기 매출 여유</span><span>{r['break_even']['buffer_pct']:.1f}%</span></div>
        {badge}
      </div>""")

    rows = []
    for r in results:
        sc = r["scenario"]
        rows.append(
            f"<tr><td class='nowrap'><strong>{esc(sc['name'])}</strong></td>"
            f"<td class='amount'>{r['monthly']['net_month1']:,.0f}원</td>"
            f"<td class='amount'>{r['monthly']['avg_net']:,.0f}원</td>"
            f"<td class='nowrap'>{esc(runway_text(r))}</td>"
            f"<td class='amount'>{r['cash']['end']:,.0f}원</td>"
            f"<td class='amount'>{r['cash']['min']:,.0f}원</td>"
            f"<td class='amount'>{r['break_even']['buffer_krw']:,.0f}원<br><span style='color:#667085;font-size:11px'>{r['break_even']['buffer_pct']:.1f}%</span></td>"
            f"<td class='amount'>{r['monthly']['debt_service_month1']:,.0f}원</td>"
            f"<td class='amount'>{r['annual']['business_revenue_krw']:,.0f}원</td>"
            f"<td class='amount'>{r['annual']['business_income_krw']:,.0f}원</td>"
            "</tr>"
        )

    # cliff table rows: scenario × cliff
    cliff_rows = []
    for r in results:
        sc = r["scenario"]
        for j, c in enumerate(r["cliffs"]):
            if c["ratio_pct"] is None:
                cliff_rows.append(
                    f"<tr>{'<td rowspan=\"%d\"><strong>%s</strong></td>' % (len(r['cliffs']), esc(sc['name'])) if j == 0 else ''}"
                    f"<td>{esc(c['label'])}</td><td class='amount'>—</td><td class='amount'>—</td>"
                    f"<td>측정 불가</td><td>—</td></tr>"
                )
                continue
            cls = {"ok": "status-ok", "near": "status-near", "exceeded": "status-exceeded"}[c["status"]]
            tag = {"ok": "여유", "near": "근접 ⚠", "exceeded": "초과 ⛔"}[c["status"]]
            cliff_rows.append(
                (f"<tr><td rowspan='{len(r['cliffs'])}' class='nowrap'><strong>{esc(sc['name'])}</strong></td>"
                 if j == 0 else "<tr>") +
                f"<td>{esc(c['label'])}</td>"
                f"<td class='amount'>{c['value']:,.0f}원</td>"
                f"<td class='amount'>{c['threshold']:,.0f}원</td>"
                f"<td class='nowrap'>{svg_cliff_bar(c['ratio_pct'])} <span class='{cls}'>{c['ratio_pct']:.0f}% {tag}</span></td>"
                f"<td class='amount'>{c['gap_krw']:+,.0f}원</td></tr>"
            )

    warning_blocks = []
    for r in results:
        if r["warnings"]:
            items = "".join(f"<div class='warning-item'>⚠ {esc(w)}</div>" for w in r["warnings"])
            warning_blocks.append(f"<h3 style='margin:12px 0 4px;font-size:13px'>{esc(r['scenario']['name'])}</h3>{items}")
    warnings_html = "".join(warning_blocks) if warning_blocks else "<p class='note'>경고가 없습니다.</p>"

    runway_svg = svg_runway_bars(results)
    cash_svg = svg_cash_paths(results)

    scenarios = [r["scenario"] for r in results]
    # v0.7: 프리셋 3종(보수 · 기준 · 스트레스) 동시 미리보기 SSR 표 (JS renderPresetCompare() 와 같은 마크업)
    preset_rows = []
    for idx, item in enumerate(preset_overview(profile, scenarios)):
        pr = item["result"]
        risk = item["risk"]
        tone = {"danger": "neg", "warn": "status-near", "ok": "status-ok"}[risk["level"]]
        label = {"danger": "위험 경고", "warn": "주의", "ok": "정상"}[risk["level"]]
        net_tone = "pos" if pr["monthly"]["net_month1"] >= 0 else "neg"
        psc = item["scenario"]
        preset_rows.append(
            f"<tr data-tier='{item['tier']}'><td class='nowrap'><span class='tier-pill {item['tier']}'>{esc(item['tier_label'])}</span></td>"
            f"<td>{esc(psc.get('label_ko') or psc.get('name', ''))}</td>"
            f"<td class='amount {net_tone}'>{pr['monthly']['net_month1']:,.0f}원</td>"
            f"<td class='amount {net_tone}'>{pr['monthly']['avg_net']:,.0f}원</td>"
            f"<td class='nowrap'>{esc(runway_text(pr))}</td>"
            f"<td class='amount'>{fmt_krw_compact(pr['cash']['end'])}</td>"
            f"<td class='amount'>{pr['break_even']['buffer_pct']:.1f}%</td>"
            f"<td class='nowrap {tone}'>{label}</td>"
            f"<td class='nowrap'><button type='button' class='tier-apply' data-tier-idx='{idx}' title='이 프리셋을 슬라이더에 적용합니다'>적용</button></td></tr>"
        )
    preset_compare_html = (
        "<div class='table-wrap'><table><thead><tr><th>프리셋</th><th>시나리오</th><th class='amount'>월 순현금 (1M)</th>"
        "<th class='amount'>평균 월 순현금</th><th>런웨이</th><th class='amount'>기말 현금</th><th class='amount'>손익분기 여유</th>"
        "<th>위험 판정</th><th>적용</th></tr></thead><tbody>" + "".join(preset_rows) + "</tbody></table></div>"
        "<p class='note' style='margin-top:6px'>세 프리셋을 지금 설정한 시작 현금으로 동시에 계산합니다. ‘적용’을 누르면 그 프리셋 값이 슬라이더에 채워집니다. 스트레스 프리셋은 설정된 시나리오 중 충격 강도가 가장 큰 것입니다.</p>"
    )
    sim_panel_html = SIM_PANEL.replace("<!--PRESET_COMPARE-->", preset_compare_html)
    profile_payload = json.dumps(profile, ensure_ascii=False).replace("</", "<\\/")
    scenarios_payload = json.dumps(scenarios, ensure_ascii=False).replace("</", "<\\/")

    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Macro-to-Personal Stress Test — 4 시나리오 리포트</title>
<style>{CSS}</style>
</head>
<body>
<header class="top">
  <div class="wrap">
    <p class="eyebrow">Macro-to-Personal Stress Tester — synthetic profile · v0.7</p>
    <h1>금리·매출·물가 충격을 내 현금흐름에 투영하기 <span class="tag">합성 프로필</span></h1>
    <p class="lead">FRED·ECOS 같은 거시 모니터링을 개인·소상공인 현금흐름으로 번역합니다. 시나리오 4개 × {horizon}개월 월 단위 시뮬레이션 — 모든 수치는 합성(synthetic) 플레이스홀더입니다.</p>
  </div>
</header>
<main class="wrap">
  <section class="cards">{''.join(cards)}</section>

{sim_panel_html}

  <div class="grid2">
    <section class="panel">
      <h2>현금 런웨이 (개월)</h2>
      {runway_svg}
      <p class="note">막대가 지평({horizon}개월) 끝까지 닿으면 “{horizon}개월+ 지속 가능”을 뜻합니다.</p>
    </section>
    <section class="panel">
      <h2>절벽(cliff) 근접 경고</h2>
      <div class="table-wrap">
        <table>
          <thead><tr><th>시나리오</th><th>절벽 항목 (예시 임계값)</th><th class="amount">연환산 값</th><th class="amount">임계값</th><th>근접도</th><th class="amount">여유</th></tr></thead>
          <tbody>{''.join(cliff_rows)}</tbody>
        </table>
      </div>
      <p class="note">임계값은 모두 <strong>예시·설정값</strong>이며 config에서 교체할 수 있습니다. 제도 기준은 변경될 수 있습니다.</p>
    </section>
  </div>

  <section class="panel">
    <h2>현금 잔고 경로 ({horizon}개월)</h2>
    {cash_svg}
    <p class="note">0 미만으로 내려가면 보유 현금이 소진된 시점입니다(붉은 점선 = 0원).</p>
  </section>

  <section class="panel">
    <h2>시나리오 비교표</h2>
    <div class="table-wrap">
      <table>
        <thead><tr>
          <th>시나리오</th><th class="amount">월 순현금 (1M)</th><th class="amount">평균 월 순현금</th>
          <th>런웨이</th><th class="amount">기말 현금</th><th class="amount">최저 현금</th>
          <th class="amount">손익분기 여유</th><th class="amount">월 부채 서비스 (1M)</th>
          <th class="amount">연간 사업 매출</th><th class="amount">연간 사업 소득</th>
        </tr></thead>
        <tbody>{''.join(rows)}</tbody>
      </table>
    </div>
    <p class="note">모든 값은 합성 프로필 기준이며 원화(KRW) 단위입니다.</p>
  </section>

  <section class="panel">
    <h2>경고 요약</h2>
    {warnings_html}
  </section>

  <section class="panel">
    <h2>계산 방법론</h2>
    <ul style="margin:0;padding-left:18px;font-size:13px;color:#344054">
      <li><strong>월 순현금흐름</strong> = 순급여 + 사업 매출 − 사업 비용 − 생활비 − 부채 상환 − 세금 적립 − 보험료.
        사업 비용·생활비는 기준 물가 상승률(연 {profile['assumptions'].get('base_inflation_pct', 0)}%)로 매월 복리 상승합니다.</li>
      <li><strong>현금 런웨이</strong> = 보유 현금이 0 미만으로 떨어지기 전까지 버틸 수 있는 개월 수. 기간 내 소진되지 않으면 “{horizon}개월+ (지속 가능)”으로 표시합니다.</li>
      <li><strong>손익분기 매출 여유</strong> = (현재 매출 − 월 순현금흐름이 0이 되는 매출) ÷ 현재 매출. 양수면 매출이 그만큼 줄어도 1개월차 흑자 유지.</li>
      <li><strong>금리 충격</strong> = 변동금리 가정. 상승분만큼 월 상환액이 늘고 원금 상환 일정은 유지됩니다(추가 이자 = 잔액 × 금리변화 ÷ 12).</li>
      <li><strong>절벽(cliff) 근접도</strong> = 연환산 지표 ÷ 설정 임계값. 90% 이상이면 “근접”, 100% 초과면 “초과”.</li>
      <li><strong>환율(FX)</strong> — 시나리오의 <code>fx_change_pct</code> 와 프로필의 <code>fx_linked_cost_share_pct</code>(비용 중 FX 연동 비중)로 지원합니다. 기본 4개 시나리오에서는 0입니다.</li>
      <li><strong>DSR</strong> = 연간 부채 상환액(1개월차 월 상환액 × 12) ÷ 연간 가처분소득(급여 + 사업매출 − 사업비용 − 생활비) × 100. 슬라이더 바로 아래 <strong>위험 알림 배너</strong>가 현금 런웨이 &lt; 6개월·순현금 적자 → 빨간 경고, DSR &gt; 40% → 주황 주의, 그 외 → 녹색 정상으로 즉시 갱신됩니다.</li>
    </ul>
    <p class="note">이 리포트는 재무·세무 조언이 아니며, 합성 프로필을 이용한 개념 시뮬레이션입니다. 실제 세법·보험·대출 조건은 전문가와 확인하세요.</p>
  </section>

  {related_demos_nav("personal-stress-engine")}
  <footer>
    <p>이 리포트는 <code>scripts/stress_test.py</code> 가 <code>config/sample_profile.json</code> 과 <code>config/scenarios.json</code> 으로부터 자동 생성했습니다(표준 라이브러리만 사용, 외부 요청 없음). 실제 개인·사업 데이터가 아닙니다. 슬라이더 값은 <strong>시나리오 링크 복사</strong>로 URL에 담아 공유할 수 있고, 슬라이더 바로 아래 <strong>위험 알림 배너</strong>가 슬라이더 값에 따라 실시간으로 갱신됩니다. <strong>Baseline vs 현재 조정</strong> 표로 기준 시나리오 대비 지표 델타를 바로 보고, <strong>요약 리포트 복사</strong> 버튼으로 현재 판정과 델타를 텍스트로 복사할 수 있습니다.</p>
  </footer>
</main>
<script id="simProfile" type="application/json">{profile_payload}</script>
<script id="simScenarios" type="application/json">{scenarios_payload}</script>
<script>{SIM_JS}</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="합성 프로필과 시나리오로 개인·마이크로 비즈니스 현금흐름 스트레스 테스트를 실행합니다.",
    )
    parser.add_argument("--profile", "-p", default=str(DEFAULT_PROFILE),
                        help="프로필 JSON 경로 (기본: config/sample_profile.json)")
    parser.add_argument("--scenarios", "-s", default=str(DEFAULT_SCENARIOS),
                        help="시나리오 JSON 경로 (기본: config/scenarios.json)")
    parser.add_argument("--output", "-o", default=str(DEFAULT_OUTPUT),
                        help="HTML 리포트 경로 (기본: docs/index.html)")
    parser.add_argument("--json-out", default=None, help="결과 요약을 JSON으로 저장할 경로")
    parser.add_argument("--no-html", action="store_true", help="HTML 리포트 생성 생략")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        profile = load_profile(Path(args.profile))
        scenarios = load_scenarios(Path(args.scenarios))
        results = run_all(profile, scenarios)
    except StressError as exc:
        print(f"오류: {exc}", file=sys.stderr)
        return 2

    print_report(results, Path(args.profile), Path(args.scenarios))

    if not args.no_html:
        out_path = Path(args.output)
        try:
            doc = render_html(results, profile)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(doc, encoding="utf-8")
        except OSError as exc:
            print(f"오류: HTML 리포트를 쓸 수 없습니다: {out_path} ({exc})", file=sys.stderr)
            return 2
        print(f"\nHTML 리포트 생성: {out_path}")

    if args.json_out:
        summary = [{
            "scenario": r["scenario"]["id"],
            "name": r["scenario"]["name"],
            "net_month1": r["monthly"]["net_month1"],
            "avg_net": r["monthly"]["avg_net"],
            "runway_months": r["cash"]["runway_months"],
            "survives_horizon": r["cash"]["survives_horizon"],
            "end_cash": r["cash"]["end"],
            "break_even_buffer_pct": r["break_even"]["buffer_pct"],
            "warnings": r["warnings"],
            "cliffs": [{k: c[k] for k in ("id", "status", "ratio_pct", "value", "threshold")} for c in r["cliffs"]],
        } for r in results]
        try:
            p = Path(args.json_out)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError as exc:
            print(f"오류: JSON을 저장할 수 없습니다: {args.json_out} ({exc})", file=sys.stderr)
            return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
