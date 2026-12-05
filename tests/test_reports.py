"""PDF report tests. Run with: python -m unittest discover -s tests -t ."""
from __future__ import annotations

import json
import threading
import time
import unittest
from datetime import datetime
from unittest import mock

import polars as pl
from dash import html

from ai import providers, writer
from dashboard import indicator_view as iv
from dashboard.factory import create_app
from dashboard import report_pdf
from dashboard.theme import SURFACE
from models import forecast as fc
from models import indicators as ind
from models.repository import HdsFilters
from utils.chrome_pdf import find_browser, html_to_pdf
from tests.support import MOCK, signed_in_client
from tests.test_auth import _fire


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


class Writer:
    """A stand-in model for write-ups: waits for `go` (so a test can see the page isn't held up), then answers."""
    label, model, description, supports_tools = "Test model", "m", "Test model · m", False

    def __init__(self):
        self.go, self.prompts = threading.Event(), []

    def status(self):
        return providers.Status(True, "Ready")

    def complete_json(self, system, user, schema, think=None):
        self.go.wait(10)
        self.prompts.append(user)
        return {"headline": "Paying by mail fell.", "summary": "Fewer bills were paid by mail.", "key_points": ["It fell steadily."],
                **({"caveat": "Survey estimates."} if "caveat" in schema["properties"] else {})}


def _series(_repo, indicator, _filters):
    """A Topics graph's data for these tests (the mock database has none): its first line, 2016-2023."""
    name = indicator.shown_lines[0].name
    return pl.DataFrame({"data_year": list(range(2016, 2024)), "line": [name] * 8, "value": [27.0, 30.0, 27.0, 23.0, 21.0, 19.0, 17.0, 15.0],
                         "report_id": ["FY2023"] * 8, "table_number": ["A8-6"] * 8})


class WriteUpJobTest(unittest.TestCase):
    """AI write-ups run as background jobs: the Draft and Build buttons answer at once, and the result arrives by polling."""

    @classmethod
    def setUpClass(cls):
        cls.app = create_app(MOCK)
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True
        cls.analyst = signed_in_client(cls.app, "analyst")
        cls.deps = cls.analyst.get("/_dash-dependencies").get_json()
        # The callback that builds the PDF once drafting is done (its outputs are shared with Build, so pick it by its input).
        cls.finish = next(d["output"] for d in cls.deps if any(i["id"] == "report-ai-done" for i in d["inputs"]))

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()

    def fire(self, output, values, changed=""):
        resp = _fire(self.analyst, self.deps, output, values, changed)
        self.assertIn(resp.status_code, (200, 204), resp.get_data(as_text=True)[:300])
        return resp.get_json()["response"] if resp.status_code == 200 else {}

    def poll(self, output, values, until):
        for _ in range(200):
            out = self.fire(output, values)
            if until(out):
                return out
            time.sleep(0.05)
        self.fail("the job never finished")

    def test_topic_page_draft(self):
        model = Writer()
        line = ind.get("bills-paid-by-method").shown_lines[0].name
        with mock.patch.object(providers, "get_provider", lambda: model), mock.patch.object(ind, "load", _series):
            started = self.fire("topic-ai-job.data", {("topic-ai-draft", "n_clicks"): 1, ("topic-lines", "data"): [line],
                                                      ("topic-forecast", "value"): [], ("topic-id", "data"): "bills-paid-by-method"})
            job = started["topic-ai-job"]["data"]
            self.assertFalse(model.prompts)                                   # answered before the model did anything
            self.assertIn("Drafting with", json.dumps(started))
            self.assertIn("so far", json.dumps(self.fire("topic-ai-text.value", {("topic-ai-job", "data"): job})))
            model.go.set()
            out = self.poll("topic-ai-text.value", {("topic-ai-job", "data"): job}, lambda o: "topic-ai-text" in o)
        self.assertIn("Paying by mail fell.", out["topic-ai-text"]["value"])
        self.assertTrue(out["topic-ai-poll"]["disabled"])
        other = signed_in_client(self.app, "reviewer")  # someone else polling the same job gets nothing
        resp = _fire(other, self.deps, "topic-ai-text.value", {("topic-ai-job", "data"): job})
        self.assertNotIn("Paying by mail", resp.get_data(as_text=True))

    def test_report_with_write_ups(self):
        model = Writer()
        values = {("report-build", "n_clicks"): 1, ("report-indicators", "data"): ["bills-paid-by-method", "mail-received"],
                  ("report-title", "value"): "Mail report", ("report-options", "value"): ["ai", "made-up"], ("report-chart-type", "value"): "line",
                  ("report-save", "value"): []}
        fake_pdf = b"%PDF-1.4 /Type /Page /Type /Pages"
        with mock.patch.object(providers, "get_provider", lambda: model), mock.patch.object(ind, "load", _series), \
                mock.patch.object(report_pdf, "build_pdf", return_value=fake_pdf) as build:
            started = self.fire("report-ai-job.data", values)
            job = started["report-ai-job"]["data"]
            self.assertFalse(model.prompts)
            self.assertIsNone(started["report-download"]["data"])            # nothing to download yet
            model.go.set()
            done = self.poll("report-ai-done.data", {("report-ai-job", "data"): job}, lambda o: "report-ai-done" in o)["report-ai-done"]["data"]
            self.assertEqual(len(model.prompts), 3)                           # two write-ups and an executive summary
            out = self.fire(self.finish, {("report-ai-done", "data"): done})
        self.assertIn("report-download", out)
        self.assertIn("2 AI write-ups by Test model", json.dumps(out))
        kwargs = build.call_args.kwargs
        self.assertEqual(build.call_args.args[0], "Mail report")
        self.assertIn("Paying by mail fell.", kwargs["overview"])
        self.assertEqual(sum(1 for s in build.call_args.args[1] if s.ai_text), 2)
        stranger = signed_in_client(self.app, "reviewer")                    # a job id from someone else builds nothing
        resp = _fire(stranger, self.deps, self.finish, {("report-ai-done", "data"): done})
        self.assertIn("no longer waiting", resp.get_data(as_text=True))


@unittest.skipUnless(find_browser(), "needs Chrome, Edge or Chromium")
class PdfTest(unittest.TestCase):
    def test_prints_a_pdf(self):
        pdf = html_to_pdf(report_pdf.build_html("R", [report_pdf.Section(_view(forecast=True), "line")], HdsFilters()))
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf), 20_000)


if __name__ == "__main__":
    unittest.main()
