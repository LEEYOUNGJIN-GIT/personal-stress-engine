"""tests/test_stress.py — personal-stress-engine 단위 테스트 (표준 unittest)."""
from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "stress_test.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("stress_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


st = _load_module()


class StressTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile = st.load_profile(REPO_ROOT / "config" / "sample_profile.json")
        cls.scenarios = st.load_scenarios(REPO_ROOT / "config" / "scenarios.json")
        cls.by_id = {s["id"]: s for s in cls.scenarios}

    def run_scenario(self, sid: str, profile: dict | None = None) -> dict:
        return st.simulate_scenario(profile or self.profile, self.by_id[sid])


class TestLoading(StressTestCase):
    def test_four_scenarios_named(self):
        ids = [s["id"] for s in self.scenarios]
        self.assertEqual(ids, ["baseline", "rate_hike_150bp", "revenue_shock_30", "stagflation"])

    def test_scenario_defaults(self):
        custom = {"id": "custom"}
        # load_scenarios merges defaults, simulate needs full keys → simulate custom via defaults
        p = copy.deepcopy(self.profile)
        sc = dict(st.SCENARIO_DEFAULTS)
        sc.update(custom)
        r = st.simulate_scenario(p, sc)
        self.assertEqual(r["horizon_months"], 24)

    def test_missing_profile_key_raises(self):
        import tempfile, json
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "p.json"
            p.write_text(json.dumps({"horizon_months": 12}), encoding="utf-8")
            with self.assertRaises(st.StressError):
                st.load_profile(p)

    def test_bad_scenario_number_raises(self):
        import tempfile, json
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "s.json"
            p.write_text(json.dumps({"scenarios": [{"id": "x", "revenue_change_pct": "abc"}]}), encoding="utf-8")
            with self.assertRaises(st.StressError):
                st.load_scenarios(p)


class TestScenarios(StressTestCase):
    def test_baseline_month1_net(self):
        r = self.run_scenario("baseline")
        # 3.5M + 2.5M − 1.4M − 2.2M − 550k − 150k − 180k = 1,520,000
        self.assertAlmostEqual(r["monthly"]["net_month1"], 1_520_000, places=2)
        self.assertAlmostEqual(r["monthly"]["debt_service_month1"], 550_000, places=2)

    def test_rate_hike_150bp(self):
        r = self.run_scenario("rate_hike_150bp")
        extra = 30_000_000 * 0.015 / 12  # 37,500
        self.assertAlmostEqual(r["monthly"]["net_month1"], 1_520_000 - extra, places=2)

    def test_revenue_shock_30(self):
        r = self.run_scenario("revenue_shock_30")
        self.assertAlmostEqual(r["monthly"]["revenue"], 2_500_000 * 0.7, places=2)
        self.assertAlmostEqual(r["monthly"]["net_month1"], 1_520_000 - 750_000, places=2)

    def test_stagflation(self):
        r = self.run_scenario("stagflation")
        self.assertAlmostEqual(r["monthly"]["revenue"], 2_000_000, places=2)
        self.assertAlmostEqual(r["monthly"]["business_cost"], 1_400_000 * 1.15, places=2)
        self.assertAlmostEqual(r["monthly"]["living_cost"], 2_200_000 * 1.15, places=2)
        self.assertAlmostEqual(r["monthly"]["debt_service_month1"], 550_000 + 30_000_000 * 0.01 / 12, places=2)
        self.assertAlmostEqual(r["monthly"]["net_month1"], 455_000, places=2)

    def test_baseline_survives_horizon(self):
        r = self.run_scenario("baseline")
        self.assertTrue(r["cash"]["survives_horizon"])
        self.assertIsNone(r["cash"]["runway_months"])
        self.assertGreater(r["cash"]["end"], r["cash"]["start"])

    def test_runway_calculation(self):
        p = copy.deepcopy(self.profile)
        p["monthly"].update({
            "salary_net_krw": 0, "business_revenue_krw": 0, "business_cost_krw": 0,
            "living_cost_krw": 500_000, "tax_reserve_krw": 0, "health_insurance_krw": 0,
        })
        p["debt"] = {"balance_krw": 0, "annual_rate_pct": 0, "monthly_payment_krw": 0}
        p["cash_reserve_krw"] = 1_200_000
        p["assumptions"]["base_inflation_pct"] = 0
        p["cliffs"] = []
        r = self.run_scenario("baseline", p)
        # 1.2M − 0.5M = 0.7M (m1), 0.2M (m2), −0.3M (m3) → 2 full months
        self.assertFalse(r["cash"]["survives_horizon"])
        self.assertEqual(r["cash"]["runway_months"], 2)
        self.assertAlmostEqual(r["cash"]["min"], 1_200_000 - 500_000 * 24, places=2)

    def test_break_even_buffer(self):
        r = self.run_scenario("baseline")
        # breakeven = 1.4M + 2.2M + 0.55M + 0.15M + 0.18M − 3.5M = 980,000
        self.assertAlmostEqual(r["break_even"]["revenue_month1"], 980_000, places=2)
        self.assertAlmostEqual(r["break_even"]["buffer_krw"], 1_520_000, places=2)
        self.assertAlmostEqual(r["break_even"]["buffer_pct"], 1_520_000 / 2_500_000 * 100, places=3)

    def test_fx_shock(self):
        p = copy.deepcopy(self.profile)
        sc = dict(st.SCENARIO_DEFAULTS)
        sc.update({"id": "fx", "fx_change_pct": 10.0})
        r = st.simulate_scenario(p, sc)
        # fx-linked share 20% × +10% → business cost +2% = +28,000
        self.assertAlmostEqual(r["monthly"]["business_cost"], 1_400_000 * 1.02, places=2)
        self.assertAlmostEqual(r["monthly"]["net_month1"], 1_520_000 - 28_000, places=2)


class TestCliffs(StressTestCase):
    def test_baseline_cliff_statuses(self):
        r = self.run_scenario("baseline")
        cliffs = {c["id"]: c for c in r["cliffs"]}
        # annual business income = (2.5M − 1.4M) × 12 = 13.2M
        self.assertAlmostEqual(cliffs["income_tax_bracket_example"]["value"], 13_200_000, places=2)
        self.assertEqual(cliffs["income_tax_bracket_example"]["status"], "near")       # 94.3% of 14M
        self.assertEqual(cliffs["dependent_health_insurance_example"]["status"], "ok")  # 66%
        self.assertEqual(cliffs["vat_simplified_exclusion_example"]["status"], "ok")   # 28.8%
        self.assertTrue(any("임계값" in w for w in r["warnings"]) or any("근접" in w for w in r["warnings"]))

    def test_exceeded_cliff_warns(self):
        p = copy.deepcopy(self.profile)
        p["cliffs"] = [{
            "id": "tiny_threshold", "label": "테스트 임계값", "metric": "annual_business_income_krw",
            "threshold_krw": 10_000_000, "note": "",
        }]
        r = self.run_scenario("baseline", p)
        self.assertEqual(r["cliffs"][0]["status"], "exceeded")
        self.assertTrue(any("초과" in w for w in r["warnings"]))

    def test_shock_reduces_cliff_pressure(self):
        base = {c["id"]: c for c in self.run_scenario("baseline")["cliffs"]}
        shock = {c["id"]: c for c in self.run_scenario("stagflation")["cliffs"]}
        self.assertLess(shock["income_tax_bracket_example"]["ratio_pct"],
                        base["income_tax_bracket_example"]["ratio_pct"])

    def test_debt_balance_amortizes(self):
        r = self.run_scenario("baseline")
        self.assertLess(r["path"][-1]["debt_balance"], r["path"][0]["debt_balance"])
        # rate hike adds interest cost but keeps amortisation schedule (same ending balance)
        rh = self.run_scenario("rate_hike_150bp")
        self.assertAlmostEqual(rh["path"][-1]["debt_balance"], r["path"][-1]["debt_balance"], places=2)
        self.assertGreater(rh["debt_service_total"], r["debt_service_total"])


class TestCLI(StressTestCase):
    def test_missing_profile_returns_2(self):
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            rc = st.main(["--profile", "/no/such/profile.json", "--no-html"])
        self.assertEqual(rc, 2)
        self.assertIn("오류", buf.getvalue())

    def test_sample_end_to_end_no_html(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = st.main(["--no-html"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("Baseline", out)
        self.assertIn("Stagflation", out)
        self.assertIn("런웨이", out)

    def test_html_render_contains_parts(self):
        results = st.run_all(self.profile, self.scenarios)
        doc = st.render_html(results, self.profile)
        for needle in ("<svg", "Baseline", "Rate Hike", "Revenue Shock", "Stagflation", "런웨이", "절벽"):
            self.assertIn(needle, doc)

    def test_html_v03_simulator_parts(self):
        results = st.run_all(self.profile, self.scenarios)
        doc = st.render_html(results, self.profile)
        for needle in ('id="simPanel"', 'id="sRevenue"', 'id="sRate"', 'id="sCost"', 'id="sCash"',
                       'type="range"', 'id="simPresets"', 'id="simCards"', 'id="simPath"',
                       'id="simWarnings"', 'id="simCliffs"', 'id="simProfile"', 'id="simScenarios"',
                       "function simulate(", "svgCashPath", "renderSim", "applyScenario", "preset-btn"):
            self.assertIn(needle, doc)

    def test_html_v03_embedded_profile_and_scenarios_roundtrip(self):
        import json as _json
        import re
        results = st.run_all(self.profile, self.scenarios)
        doc = st.render_html(results, self.profile)
        mp = re.search(r'<script id="simProfile" type="application/json">(.*?)</script>', doc, re.S)
        ms = re.search(r'<script id="simScenarios" type="application/json">(.*?)</script>', doc, re.S)
        self.assertIsNotNone(mp)
        self.assertIsNotNone(ms)
        prof = _json.loads(mp.group(1).replace("<\\/", "</"))
        scs = _json.loads(ms.group(1).replace("<\\/", "</"))
        self.assertEqual(prof["horizon_months"], 24)
        self.assertEqual(prof["cash_reserve_krw"], 20000000)
        self.assertEqual([s["id"] for s in scs],
                         ["baseline", "rate_hike_150bp", "revenue_shock_30", "stagflation"])
        self.assertEqual(scs[3]["revenue_change_pct"], -20)
        self.assertEqual(scs[3]["cost_change_pct"], 15)

    def test_html_v04_share_and_related_demos(self):
        results = st.run_all(self.profile, self.scenarios)
        doc = st.render_html(results, self.profile)
        for needle in ('id="simShareBtn"', 'id="simShareMsg"', "URLSearchParams",
                       "shareScenario", "applyQueryParams", "replaceState",
                       "related-demos", "Related Open-Source Demos"):
            self.assertIn(needle, doc)
        self.assertIn('href="https://leeyoungjin-git.github.io/personal-stress-engine/" aria-current="page"',
                      doc)
        for slug in ("g2b-b2b-kpi-template", "icfr-control-tester", "cognitive-ledger",
                     "saksin-motion-diff", "yoga-pose-check-poc"):
            self.assertIn(f"https://leeyoungjin-git.github.io/{slug}/", doc)


class TestV05RiskBanner(StressTestCase):
    def _custom(self, **changes) -> dict:
        sc = dict(st.SCENARIO_DEFAULTS)
        sc.update(changes)
        return sc

    def test_baseline_is_ok(self):
        risk = st.assess_risk(self.run_scenario("baseline"))
        self.assertEqual(risk["level"], "ok")
        self.assertEqual(risk["reasons"], [])
        self.assertLess(risk["dsr_pct"], 40.0)

    def test_dsr_over_40_is_warn(self):
        # 매출 -20% · 비용 +20% → 가처분소득이 줄어 DSR 40% 초과, 흑자·생존 유지
        r = st.simulate_scenario(self.profile, self._custom(revenue_change_pct=-20, cost_change_pct=20))
        risk = st.assess_risk(r)
        self.assertTrue(r["cash"]["survives_horizon"])
        self.assertGreater(r["monthly"]["net_month1"], 0)
        self.assertGreater(risk["dsr_pct"], 40.0)
        self.assertEqual(risk["level"], "warn")
        self.assertTrue(any("DSR" in t for t in risk["reasons"]))

    def test_low_runway_is_danger(self):
        p = copy.deepcopy(self.profile)
        p["cash_reserve_krw"] = 3000000
        r = st.simulate_scenario(p, self._custom(revenue_change_pct=-50, cost_change_pct=40, rate_change_bp=400))
        risk = st.assess_risk(r)
        self.assertFalse(r["cash"]["survives_horizon"])
        self.assertLess(r["cash"]["runway_months"], 6)
        self.assertEqual(risk["level"], "danger")
        self.assertTrue(any("런웨이" in t for t in risk["reasons"]))

    def test_negative_net_cashflow_is_danger(self):
        r = st.simulate_scenario(self.profile, self._custom(revenue_change_pct=-50, cost_change_pct=40, rate_change_bp=400))
        risk = st.assess_risk(r)
        self.assertLess(r["monthly"]["net_month1"], 0)
        self.assertEqual(risk["level"], "danger")
        self.assertTrue(any("순현금흐름" in t for t in risk["reasons"]))

    def test_html_v05_banner_below_sliders(self):
        results = st.run_all(self.profile, self.scenarios)
        doc = st.render_html(results, self.profile)
        for needle in ('id="riskBanner"', "riskAssessment", "renderRiskBanner",
                       "RISK_RUNWAY_MIN_MONTHS = 6", "RISK_DSR_MAX_PCT = 40.0",
                       "위험 알림", 'aria-live="polite"', ".risk-banner.danger",
                       ".risk-banner.warn", ".risk-banner.ok", "v0.5"):
            self.assertIn(needle, doc)
        # banner sits after the sliders inside the controls column
        self.assertGreater(doc.index('id="riskBanner"'), doc.index('id="sCash"'))
        self.assertLess(doc.index('id="riskBanner"'), doc.index('id="simCards"'))
        # computed from live slider value on every render
        self.assertIn("renderRiskBanner(r);", doc)


class TestV06CompareA11yAndSummaryCopy(StressTestCase):
    def test_compare_metrics_baseline_vs_shock(self):
        base = self.run_scenario("baseline")
        shock = self.run_scenario("revenue_shock_30")
        rows = {r["label"]: r for r in st.compare_metrics(base, shock)}
        net = rows["월 순현금흐름 (1개월차)"]
        self.assertAlmostEqual(net["delta"], -750_000, places=2)
        self.assertFalse(net["improved"])
        self.assertEqual(len(st.compare_metrics(base, shock)), 5)
        same = st.compare_metrics(base, base)
        self.assertTrue(all(r["delta"] == 0 and r["improved"] is None for r in same))

    def test_compare_metrics_debt_direction(self):
        base = self.run_scenario("baseline")
        stag = self.run_scenario("stagflation")
        rows = {r["label"]: r for r in st.compare_metrics(base, stag)}
        debt = rows["월 부채 서비스 (1개월차)"]
        self.assertAlmostEqual(debt["delta"], 30_000_000 * 0.01 / 12, places=2)
        # 부채 상환 증가는 better=-1 기준으로 악화(improved False)
        self.assertFalse(debt["improved"])

    def test_html_v06_compare_accessibility_and_copy(self):
        results = st.run_all(self.profile, self.scenarios)
        doc = st.render_html(results, self.profile)
        for needle in ('id="simCompare"', "renderCompare", "compareMetrics",
                       "Baseline vs 현재 조정", "aria-valuetext", "setAriaValuetext",
                       ":focus-visible", "←", "touch-action:manipulation",
                       'id="simCopyBtn"', 'id="simCopyMsg"', "요약 리포트 복사",
                       "buildSummaryText", "copyTextFallback", "v0.6"):
            self.assertIn(needle, doc)
        # 비교 표는 시뮬레이터 결과 카드 아래, 요약 복사 버튼은 링크 복사 옆
        self.assertGreater(doc.index('id="simCompare"'), doc.index('id="simCards"'))
        self.assertGreater(doc.index('id="simCopyBtn"'), doc.index('id="simShareBtn"'))
        # 슬라이더 값을 움직일 때마다 aria-valuetext 와 비교 표가 갱신된다
        self.assertIn("setAriaValuetext();", doc)
        self.assertIn("renderCompare(simulate(profile, baseSc, +$(\"sCash\").value), r);", doc)

    def test_summary_text_is_built_from_live_state(self):
        results = st.run_all(self.profile, self.scenarios)
        doc = st.render_html(results, self.profile)
        self.assertIn("function buildSummaryText(baseR, r)", doc)
        self.assertIn("위험 판정: ", doc)
        self.assertIn("Baseline 대비:", doc)
        self.assertIn("navigator.clipboard.writeText(text)", doc)


class TestV07PresetTrioJsonSettingMobileCompare(StressTestCase):
    def test_scenario_severity_ordering(self):
        sev = {s["id"]: st.scenario_severity(s) for s in self.scenarios}
        self.assertEqual(sev["baseline"], 0.0)
        self.assertLess(sev["baseline"], sev["rate_hike_150bp"])
        self.assertLess(sev["rate_hike_150bp"], sev["revenue_shock_30"])
        self.assertLess(sev["revenue_shock_30"], sev["stagflation"])

    def test_preset_trio_selection(self):
        trio = st.preset_trio(self.scenarios)
        self.assertEqual([t["tier"] for t in trio], ["conservative", "base", "stress"])
        self.assertEqual([t["tier_label"] for t in trio], ["보수", "기준", "스트레스"])
        self.assertEqual(trio[0]["scenario"]["id"], "preset_conservative")
        self.assertEqual(trio[0]["scenario"]["revenue_change_pct"], 5)
        self.assertEqual(trio[0]["scenario"]["cost_change_pct"], -5)
        self.assertEqual(trio[1]["scenario"]["id"], "baseline")
        self.assertEqual(trio[2]["scenario"]["id"], "stagflation")
        # 단일 시나리오여도 3종을 항상 만든다
        only = st.preset_trio([self.by_id["rate_hike_150bp"]])
        self.assertEqual(len(only), 3)
        self.assertEqual(only[1]["scenario"]["id"], "preset_base")

    def test_preset_overview_results(self):
        overview = st.preset_overview(self.profile, self.scenarios)
        self.assertEqual(len(overview), 3)
        by = {o["tier"]: o for o in overview}
        self.assertAlmostEqual(by["conservative"]["result"]["monthly"]["net_month1"], 1_825_000, places=2)
        self.assertAlmostEqual(by["base"]["result"]["monthly"]["net_month1"], 1_520_000, places=2)
        self.assertAlmostEqual(by["stress"]["result"]["monthly"]["net_month1"], 455_000, places=2)
        self.assertEqual(by["stress"]["risk"]["level"], "warn")
        # 시작 현금을 바꾸면 기말 현금과 런웨이가 달라진다
        low = st.preset_overview(self.profile, self.scenarios, starting_cash=2_000_000)
        low_stress = {o["tier"]: o for o in low}["stress"]["result"]
        self.assertEqual(low_stress["cash"]["start"], 2_000_000)
        self.assertNotEqual(low_stress["cash"]["end"], by["stress"]["result"]["cash"]["end"])
        self.assertEqual(by["stress"]["result"]["cash"]["start"], 20_000_000)

    def test_simulate_starting_cash_override(self):
        base = self.run_scenario("baseline")
        self.assertEqual(base["cash"]["start"], 20_000_000)
        severe = {"id": "severe_test", "name": "Severe", "label_ko": "심한 충격",
                  "description": "test", "revenue_change_pct": -50, "cost_change_pct": 20,
                  "rate_change_bp": 200, "inflation_change_pct": 0, "salary_change_pct": 0, "fx_change_pct": 0}
        shock = st.simulate_scenario(self.profile, severe, starting_cash=1_000_000)
        self.assertEqual(shock["cash"]["start"], 1_000_000)
        self.assertAlmostEqual(shock["monthly"]["net_month1"], -500_000, places=2)
        self.assertEqual(shock["cash"]["runway_months"], 1)
        self.assertFalse(shock["cash"]["survives_horizon"])

    def test_validate_setting_json(self):
        good = st.validate_setting_json(
            '{"revenue_change_pct": -20, "rate_change_bp": 100, "cost_change_pct": 15, "starting_cash_krw": 25000000}')
        self.assertNotIn("error", good)
        self.assertFalse(good["clamped"])
        self.assertEqual(good["setting"], {"revenue_change_pct": -20, "rate_change_bp": 100,
                                             "cost_change_pct": 15, "starting_cash_krw": 25000000})
        clamped = st.validate_setting_json(
            '{"revenue_change_pct": -999, "rate_change_bp": 900, "cost_change_pct": -50, "starting_cash_krw": -5}')
        self.assertTrue(clamped["clamped"])
        self.assertEqual(clamped["setting"], {"revenue_change_pct": -50, "rate_change_bp": 400,
                                              "cost_change_pct": -10, "starting_cash_krw": 0})
        self.assertIn("숫자가 아닙니다", st.validate_setting_json(
            '{"revenue_change_pct": "abc", "rate_change_bp": 0, "cost_change_pct": 0, "starting_cash_krw": 0}')["error"])
        self.assertIn("숫자가 아닙니다", st.validate_setting_json(
            '{"revenue_change_pct": true, "rate_change_bp": 0, "cost_change_pct": 0, "starting_cash_krw": 0}')["error"])
        self.assertIn("필수 항목", st.validate_setting_json('{"revenue_change_pct": 0}')["error"])
        self.assertIn("JSON 파싱", st.validate_setting_json("not json")["error"])
        self.assertIn("객체", st.validate_setting_json("[1, 2]")["error"])

    def test_html_v07_preset_compare_json_setting_mobile_css(self):
        results = st.run_all(self.profile, self.scenarios)
        doc = st.render_html(results, self.profile)
        for needle in ("v0.7", 'id="simPresetCompare"', "renderPresetCompare", "presetTrio",
                       "scenarioSeverity", "CONSERVATIVE_PRESET", "프리셋 3종 동시 미리보기",
                       "data-tier='conservative'", "data-tier='base'", "data-tier='stress'",
                       "tier-pill stress", "보수 (완만한 여유 가정)", "스태그플레이션",
                       "tier-apply", "data-tier-idx=", 'id="simJsonSaveBtn"', 'id="simJsonLoadBtn"',
                       'id="simJsonInput"', "설정 JSON 저장", "설정 JSON 불러오기",
                       "parseSettingJson", "currentSetting", "applySetting", "stress_setting.json",
                       'id="simJsonMsg"', "불러오기 실패", "기존 설정을 유지합니다",
                       "scroll-note", 'id="presetScrollNote"', "position:sticky",
                       "min-width:560px", "-webkit-overflow-scrolling:touch", "preset-compare"):
            self.assertIn(needle, doc)
        # SSR 프리셋 표에 세 프리셋의 1개월차 순현금이 렌더된다
        self.assertIn("1,825,000원", doc)
        self.assertIn("1,520,000원", doc)
        self.assertIn("455,000원", doc)
        # 모바일 480px 블록 안에 비교표 첫 열 고정 규칙이 들어 있다
        m = doc[doc.index("@media (max-width:480px)"):]
        block = m[:m.index("}\n") + 1] if "}\n" in m else m
        self.assertIn("position:sticky", block)
        self.assertIn(".preset-compare th:first-child", block)
        # renderSim 이 프리셋 비교표를 같은 시작 현금으로 갱신한다
        self.assertIn("renderPresetCompare(+$(\"sCash\").value);", doc)


if __name__ == "__main__":
    unittest.main()
