"""Chart-type switching tests. Run with: python -m unittest discover -s tests -t ."""
from __future__ import annotations

import unittest

from dashboard.charts import forecast_figure
from dashboard.theme import CHART_TYPES, restyle
from models import forecast as fc


def _figure(with_forecast: bool = True):
    years, values = [2018, 2019, 2020, 2021, 2022], [10.0, 12.0, 13.0, 15.0, 16.0]
    result = fc.forecast(years, values, formula="linear", horizon=3, start_year=2023) if with_forecast else fc.ForecastResult("", "", years, values)
    return forecast_figure({"Mail": result}, {"Mail": "Mail"}, None, "Pieces", "", legend_title="")


class RestyleTest(unittest.TestCase):
    def test_line_is_unchanged(self):
        fig = _figure()
        self.assertIs(restyle(fig, "line"), fig)
        self.assertIs(restyle(fig, None), fig)

    def test_bar_drops_band_and_repeated_year(self):
        fig = restyle(_figure(), "bar")
        self.assertTrue(all(t.type == "bar" for t in fig.data))
        history, forecast = fig.data
        self.assertEqual(list(history.x), [2018, 2019, 2020, 2021, 2022])
        self.assertEqual(list(forecast.x), [2023, 2024, 2025])  # the 2022 joining point isn't drawn twice
        self.assertEqual(fig.layout.barmode, "group")
        self.assertLessEqual(fig.layout.yaxis.range[0], 0)  # bars read from zero

    def test_other_kinds_keep_every_trace(self):
        base = _figure()
        for kind in ("scatter", "area", "step"):
            with self.subTest(kind=kind):
                fig = restyle(base, kind)
                self.assertEqual(len(fig.data), len(base.data))
        self.assertEqual(restyle(base, "scatter").data[0].mode, "markers")
        self.assertEqual(restyle(base, "step").data[0].line.shape, "hv")
        self.assertEqual(restyle(base, "area").data[0].fill, "tozeroy")

    def test_does_not_change_the_original(self):
        base = _figure()
        restyle(base, "area")
        self.assertIsNone(base.data[0].fill)

    def test_every_listed_type_works(self):
        for key, _label, _icon in CHART_TYPES:
            with self.subTest(kind=key):
                self.assertGreater(len(restyle(_figure(with_forecast=False), key).data), 0)


if __name__ == "__main__":
    unittest.main()
