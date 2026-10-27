"""PDF report tests. Run with: python -m unittest discover -s tests -t ."""
from __future__ import annotations

import unittest
from datetime import datetime

import polars as pl
from dash import html

from ai import writer
from dashboard import indicator_view as iv
from dashboard import report_pdf
from dashboard.theme import SURFACE
from models import forecast as fc
from models import indicators as ind
from models.repository import HdsFilters
from utils.chrome_pdf import find_browser, html_to_pdf


def _view(forecast: bool) -> iv.View:
    indicator = ind.get("bills-paid-by-method")
    years = list(range(2016, 2024))
    values = [27.0, 30.0, 27.0, 23.0, 21.0, 19.0, 17.0, 15.0]
    df = pl.DataFrame({"data_year": years, "line": ["Mail"] * 8, "value": values,
                       "report_id": ["FY2023"] * 8, "table_number": ["A8-6"] * 8})
    result = (fc.forecast(years, values, formula="linear", horizon=3, start_year=2026, bounds=fc.PERCENT) if forecast
              else fc.ForecastResult("", "", years, values))
    return iv.View(indicator, df, ["Mail"], {"Mail": result}, forecast=forecast)


class HtmlTest(unittest.TestCase):
    def test_report_structure(self):
        view = _view(forecast=True)
        text = "Mail payments fell.\n\nMail fell to 15% in 2023 and 99% in 2023.\n\n- Point one."
        check = writer.check(text, writer.facts(view.indicator, view.lines(), view.results))
        page = report_pdf.build_html("My report", [report_pdf.Section(view, "bar", text, check)],
                                     HdsFilters(year_min=2016, year_max=2023), ai_label="Fake · m", generated=datetime(2026, 1, 2, 3, 4))
        for needed in ("My report", "Contents", "How bills get paid", "Table A8-6", "How the forecasts are calculated",
                       "How these numbers are put together", "AI-drafted with Fake · m", "02 January 2026", "Plotly.newPlot('chart0'"):
            self.assertIn(needed, page)
        self.assertIn("<mark>99</mark>", page)  # the unverified number is highlighted
        self.assertNotIn("<mark>15</mark>", page)
        self.assertIn("1 couldn&#x27;t be matched and is highlighted", page)

    def test_no_forecast_means_no_working_appendix(self):
        page = report_pdf.build_html("R", [report_pdf.Section(_view(forecast=False))], HdsFilters())
        self.assertNotIn("id='working'", page)
        self.assertIn("all report editions", page)

    def test_render_dash_components(self):
        out = report_pdf.render(html.Details([html.Summary("Head"), html.P(["a < b", html.Strong("x")], style={"fontSize": "9pt"})], open=False))
        self.assertEqual(out, "<div><div class='fx-summary-print'>Head</div><p style='font-size:9pt'>a &lt; b<strong>x</strong></p></div>")

    def test_print_figure_goes_light(self):
        fig = report_pdf._print_figure(iv.figure(_view(forecast=True)))
        self.assertEqual(fig.layout.paper_bgcolor, "white")
        self.assertNotIn(SURFACE, {getattr(t.marker, "color", None) for t in fig.data})
        self.assertEqual((fig.layout.width, fig.layout.height), (report_pdf.CHART_W, report_pdf.CHART_H))


@unittest.skipUnless(find_browser(), "needs Chrome, Edge or Chromium")
class PdfTest(unittest.TestCase):
    def test_prints_a_pdf(self):
        pdf = html_to_pdf(report_pdf.build_html("R", [report_pdf.Section(_view(forecast=True), "line")], HdsFilters()))
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf), 20_000)


if __name__ == "__main__":
    unittest.main()
