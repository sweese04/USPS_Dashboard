"""Forecast formula tests. Run with: python -m unittest discover -s tests -t ."""
from __future__ import annotations

import math
import unittest

import numpy as np

from models import forecast as fc

YEARS = list(range(2014, 2025))


class FormulaTest(unittest.TestCase):
    def test_linear_trend_is_recovered(self):
        values = [300 - 8 * i for i in range(len(YEARS))]
        result = fc.forecast(YEARS, values, formula="linear", horizon=3)
        self.assertEqual(result.years, [2025, 2026, 2027])
        for got, want in zip(result.values, [212, 204, 196]):
            self.assertAlmostEqual(got, want, places=6)

    def test_compound_growth_is_recovered(self):
        values = [100 * 0.95 ** i for i in range(len(YEARS))]
        result = fc.forecast(YEARS, values, formula="compound", horizon=2)
        self.assertAlmostEqual(result.values[0], 100 * 0.95 ** 11, places=6)
        self.assertAlmostEqual(result.values[1], 100 * 0.95 ** 12, places=6)

    def test_damped_trend_levels_off(self):
        values = [300 - 8 * i for i in range(len(YEARS))]
        result = fc.forecast(YEARS, values, formula="damped", horizon=8)
        steps = [a - b for a, b in zip([values[-1]] + result.values, result.values)]
        self.assertTrue(all(later <= earlier + 1e-9 for earlier, later in zip(steps, steps[1:])))
        self.assertGreater(result.values[-1], 300 - 8 * (len(YEARS) + 7))  # above the straight-line path

    def test_flat_formulas(self):
        values = [10, 12, 11, 13, 12, 14]
        avg = fc.forecast(YEARS[:6], values, formula="average", horizon=2)
        self.assertEqual(avg.values, [13.0, 13.0])
        last = fc.forecast(YEARS[:6], values, formula="last", horizon=2)
        self.assertEqual(last.values, [14.0, 14.0])

    def test_percent_series_stay_within_0_and_100(self):
        values = [40, 30, 20, 12, 6, 2]
        bounds = fc.classify_bounds(values, "%")
        self.assertEqual(bounds, fc.PERCENT)
        result = fc.forecast(YEARS[:6], values, formula="linear", horizon=5, bounds=bounds)
        self.assertTrue(all(0 <= v <= 100 for v in result.values + result.lower + result.upper))
        self.assertEqual(result.values[-1], 0)

    def test_gappy_history_uses_real_years(self):
        years = [1987, 2014, 2015, 2016, 2017]
        values = [100, 73, 72, 71, 70]
        result = fc.forecast(years, values, formula="linear", horizon=1)
        self.assertEqual(result.years, [2018])
        self.assertLess(result.values[0], 70)

    def test_start_year_skips_years_already_reported(self):
        values = [300 - 8 * i for i in range(9)]  # 2014-2022
        result = fc.forecast(YEARS[:9], values, formula="linear", horizon=3, start_year=2026)
        self.assertEqual(result.years, [2026, 2027, 2028])
        for got, want in zip(result.values, [204, 196, 188]):  # the line carried across the 2023-2025 gap
            self.assertAlmostEqual(got, want, places=6)
        widths = [hi - lo for lo, hi in zip(result.lower, result.upper)]
        near = fc.forecast(YEARS[:9], values, formula="linear", horizon=1)
        self.assertGreaterEqual(widths[0], near.upper[0] - near.lower[0])  # further out, wider band

    def test_start_year_never_moves_a_forecast_back(self):
        result = fc.forecast(YEARS, [300 - 8 * i for i in range(len(YEARS))], formula="linear", horizon=2, start_year=2020)
        self.assertEqual(result.years, [2025, 2026])

    def test_auto_picks_the_formula_that_fit_recent_years(self):
        linear = [300 - 8 * i for i in range(len(YEARS))]
        self.assertEqual(fc.forecast(YEARS, linear).key, "linear")
        flat = [50.0] * len(YEARS)
        self.assertEqual(fc.forecast(YEARS, flat).key, "last")  # ties go to the simplest formula
        growth = [100 * 1.12 ** i for i in range(len(YEARS))]
        self.assertEqual(fc.forecast(YEARS, growth).key, "compound")

    def test_needs_four_years(self):
        result = fc.forecast([2022, 2023, 2024], [1, 2, 3])
        self.assertFalse(result.ok)
        self.assertIn("at least 4 years", result.note)
        self.assertTrue(fc.forecast([2021, 2022, 2023, 2024], [1, 2, 3, 4]).ok)

    def test_band_contains_forecast_and_widens(self):
        values = [300 - 8 * i + (5 if i % 2 else -5) for i in range(len(YEARS))]
        result = fc.forecast(YEARS, values, formula="linear", horizon=5)
        widths = [hi - lo for lo, hi in zip(result.lower, result.upper)]
        self.assertTrue(all(lo <= v <= hi for lo, v, hi in zip(result.lower, result.values, result.upper)))
        self.assertTrue(all(b > a for a, b in zip(widths, widths[1:])))

    def test_compound_falls_back_when_values_hit_zero(self):
        result = fc.forecast(YEARS[:5], [5, 3, 0, 2, 1], formula="compound", horizon=2, bounds=fc.NON_NEGATIVE)
        self.assertEqual(result.key, "linear")
        self.assertIn("above zero", result.note)

    def test_scores_cover_every_formula(self):
        scores = fc.evaluate(YEARS, [300 - 8 * i for i in range(len(YEARS))])
        self.assertEqual({s.key for s in scores}, set(fc.FORMULAS))
        linear = next(s for s in scores if s.key == "linear")
        self.assertAlmostEqual(linear.mae, 0, places=6)
        self.assertEqual(linear.holdout_years, fc.holdout_years(len(YEARS)))

    def test_forecasts_follow_the_data(self):
        """Nothing is fixed in the code: a new year moves the forecast, refits its numbers and can change the formula."""
        years, values = list(range(2005, 2021)), [100 - 3 * i for i in range(16)]  # a steady fall
        before = fc.forecast(years, values)
        after = fc.forecast(years + [2021], values + [40.0])             # one more, much lower, year
        self.assertEqual((before.years[0], after.years[0]), (2021, 2022))
        self.assertNotEqual(before.equation, after.equation)
        self.assertLess(after.values[0], before.values[0])
        self.assertGreater(after.step_error, before.step_error)          # the surprise widens the likely range
        flat = fc.forecast(years + list(range(2021, 2027)), values + [55.0] * 6)   # the fall stops for six years
        self.assertNotEqual(flat.key, before.key)                        # auto now picks a different formula
        self.assertGreater(flat.scores[0].holdout_years, before.scores[0].holdout_years)  # longer history, longer back-test

    def test_damped_trend_parameters_are_fitted(self):
        steady = fc.FORMULAS["damped"].fit(*map(np.array, (YEARS, [50 + 4 * i for i in range(len(YEARS))])))
        fading = fc.FORMULAS["damped"].fit(*map(np.array, (YEARS, [50 + 20 * (1 - 0.6 ** i) for i in range(len(YEARS))])))
        phi = lambda fit: dict((n, v) for n, v, _ in fit.params)["Damping φ"]  # noqa: E731
        self.assertGreater(phi(steady), phi(fading))  # a trend that keeps going is damped less than one already fading

    def test_trend_summary(self):
        trend = fc.summarize_trend([2014, 2024], [100, 100 * 1.05 ** 10])
        self.assertEqual(trend.change_kind, "pct")
        self.assertAlmostEqual(trend.yearly_change, 5.0, places=6)
        shares = fc.summarize_trend([2014, 2024], [78, 53], bounds=fc.PERCENT)
        self.assertEqual(shares.change_kind, "points")
        self.assertAlmostEqual(shares.yearly_change, -2.5)

    def test_ignores_missing_values(self):
        result = fc.forecast([2018, 2019, 2020, 2021, 2022], [1.0, None, 3.0, 4.0, math.nan], formula="linear")
        self.assertEqual(result.history_years, [2018, 2020, 2021])
        self.assertFalse(result.ok)

    def test_browser_supplied_horizon_and_formula_are_checked(self):
        # Both arrive from Dash callbacks: a huge horizon must not size an array, an unknown formula must not crash.
        years, values = list(range(2010, 2020)), [float(v) for v in range(10)]
        self.assertEqual(len(fc.forecast(years, values, horizon=10**12).years), fc.MAX_HORIZON)
        self.assertEqual(len(fc.forecast(years, values, horizon=-3).years), 1)
        self.assertEqual(len(fc.forecast(years, values, horizon="lots").years), 5)
        self.assertTrue(fc.forecast(years, values, formula="__nope__").auto)


if __name__ == "__main__":
    unittest.main()
