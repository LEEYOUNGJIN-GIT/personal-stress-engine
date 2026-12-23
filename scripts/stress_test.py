#!/usr/bin/env python3
"""Macro-to-personal stress tester — 표준 라이브러리만 사용.

`config/sample_profile.json` (합성 개인·소상공인 프로필)과
`config/scenarios.json` (4개 시나리오: Baseline / 금리 +150bp / 매출 -30% /
스태그플레이션)을 읽어, 금리·매출·물가·환율 충격이 가계·마이크로 비즈니스
현금흐름에 미치는 영향을 월 단위로 시뮬레이션한다.

산출물
  · 터미널 요약 (시나리오별 월 순현금흐름, 현금 런웨이, 손익분기 여유, 절벽 경고)
  · `docs/index.html` — 시나리오 비교 카드 + 인라인 SVG 런웨이 막대 + 현금 경로 차트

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
SCENARIO_DEFAULTS = {
    "revenue_change_pct": 0.0,
    "cost_change_pct": 0.0,
    "rate_change_bp": 0.0,
    "inflation_change_pct": 0.0,
    "salary_change_pct": 0.0,
    "fx_change_pct": 0.0,
}
SCENARIO_COLORS = ["#2f5df5", "#7c3aed", "#f79009", "#e11d48", "#0d9488", "#334155"]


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

def simulate_scenario(profile: dict, scenario: dict) -> dict:
    """한 시나리오를 horizon_months 개월 시뮬레이션한다."""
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

    cash = float(profile["cash_reserve_krw"])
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
            "start": float(profile["cash_reserve_krw"]),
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
footer{color:#667085;font-size:12px}
code{background:#f2f4f7;border-radius:4px;padding:1px 5px;font-size:12px}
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
    <p class="eyebrow">Macro-to-Personal Stress Tester — synthetic profile</p>
    <h1>금리·매출·물가 충격을 내 현금흐름에 투영하기 <span class="tag">합성 프로필</span></h1>
    <p class="lead">FRED·ECOS 같은 거시 모니터링을 개인·소상공인 현금흐름으로 번역합니다. 시나리오 4개 × {horizon}개월 월 단위 시뮬레이션 — 모든 수치는 합성(synthetic) 플레이스홀더입니다.</p>
  </div>
</header>
<main class="wrap">
  <section class="cards">{''.join(cards)}</section>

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
    </ul>
    <p class="note">이 리포트는 재무·세무 조언이 아니며, 합성 프로필을 이용한 개념 시뮬레이션입니다. 실제 세법·보험·대출 조건은 전문가와 확인하세요.</p>
  </section>

  <footer>
    <p>이 리포트는 <code>scripts/stress_test.py</code> 가 <code>config/sample_profile.json</code> 과 <code>config/scenarios.json</code> 으로부터 자동 생성했습니다(표준 라이브러리만 사용, 외부 요청 없음). 실제 개인·사업 데이터가 아닙니다.</p>
  </footer>
</main>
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
