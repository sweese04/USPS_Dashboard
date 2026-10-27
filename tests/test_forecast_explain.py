"""Tests for the forecast working shown in "How the forecast is calculated". Run with: python -m unittest discover -s tests -t ."""
from __future__ import annotations

import json
import unittest

from plotly.utils import PlotlyJSONEncoder

from dashboard import forecast_explain
from models import forecast as fc

YEARS, VALUES = [2018, 2019, 2020, 2021, 2022], [10.0, 12.0, 13.0, 15.0, 16.0]


class EquationTest(unittest.TestCase):
    def test_equations_reproduce_the_forecast(self):
        """The printed equation's numbers give back the forecast values (to display precision)."""
        r = fc.forecast(YEARS, VALUES, formula="linear", horizon=2, start_year=2023)
        at_ref, slope = (v for _, v, _ in r.params)
        self.assertEqual(r.equation, f"value = {fc.num(at_ref)} + {fc.num(slope)} × (year − 2022)")
        for year, value in zip(r.years, r.values):
            self.assertAlmostEqual(at_ref + slope * (year - 2022), value, places=6)

        r = fc.forecast(YEARS, VALUES, formula="compound", horizon=2, start_year=2023)
        at_ref, growth_pct = (v for _, v, _ in r.params)
        self.assertAlmostEqual(at_ref * (1 + growth_pct / 100), r.values[0], places=6)

        r = fc.forecast(YEARS, VALUES, formula="average", horizon=1, start_year=2023)
        self.assertEqual(r.equation, "value = (13 + 15 + 16) ÷ 3 = 14.7")

    def test_every_formula_records_its_working(self):
        for key in fc.FORMULAS:
            with self.subTest(formula=key):
                r = fc.forecast(YEARS, VALUES, formula=key, horizon=3, start_year=2023)
                self.assertTrue(r.equation.startswith("value ="))
                self.assertTrue(r.params and all(isinstance(v, float) for _, v, _ in r.params))
                self.assertGreater(r.step_error, 0)

    def test_band_matches_its_stated_formula(self):
        r = fc.forecast(YEARS, VALUES, formula="linear", horizon=3, start_year=2023)
        for year, centre, upper in zip(r.years, r.values, r.upper):
            self.assertAlmostEqual(upper - centre, fc.BAND_Z * r.step_error * (year - 2022) ** 0.5, places=6)

    def test_auto_flag(self):
        self.assertTrue(fc.forecast(YEARS, VALUES, horizon=2).auto)
        self.assertFalse(fc.forecast(YEARS, VALUES, formula="last", horizon=2).auto)

    def test_num(self):
        self.assertEqual(fc.num(1234.56), "1,235")
        self.assertEqual(fc.num(0.98), "0.98")
        self.assertEqual(fc.num(-2.0749), "-2.07")
        self.assertEqual(fc.num(0.0), "0")


class PanelTest(unittest.TestCase):
    def test_panel_serialises_and_names_each_line(self):
        results = {
            "Mail": fc.forecast(YEARS, VALUES, horizon=3, start_year=2023),
            "Too short": fc.forecast([2021, 2022], [1.0, 2.0], horizon=3),
        }
        text = json.dumps(forecast_explain.explain(results), cls=PlotlyJSONEncoder, ensure_ascii=False)  # as Dash sends it
        for needed in ("Mail", "Too short", "Back-test", "Likely range", "no forecast"):
            self.assertIn(needed, text)

    def test_change_working(self):
        div = forecast_explain.change_working("Row", 2023, 50.0, 2030, 40.0, points=False)
        self.assertIn("(40 − 50) ÷ 50 × 100 = -20.0%", str(div))
        div = forecast_explain.change_working("Row", 2023, 50.0, 2030, 40.0, points=True)
        self.assertIn("40 − 50 = -10 points", str(div))


if __name__ == "__main__":
    unittest.main()
