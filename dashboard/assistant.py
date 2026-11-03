"""The AI assistant's tools: what it can do in the dashboard, always as the signed-in user.

The model (ai/agent.py) picks a tool and its arguments; these functions do the
work and report back. They read the files attached to the chat, search and read
the published data, draw charts into the chat, and save **draft** requests,
which a reviewer still has to approve, exactly like the Add data and Graph
builder pages. Nothing here publishes, and a tool that needs a permission the
user lacks refuses.

Files live in uploads/assistant/<user id>/<chat id>/; a tool can only open
files in the current user's current chat folder.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional

import plotly.graph_objects as go

from ai.agent import Tool, ToolError, ToolResult, describe_tools
from auth.audit import AuditLog, Origin
from auth.users import User
from dashboard import indicator_view as iv
from dashboard.theme import color_map, restyle
from etl.normalize import parse_value, title_key as make_title_key
from models import changes, matching, tabular
from models import indicators as ind
from models.repository import AnalyticsRepository, HdsFilters
from models.requests import RequestError

CHAT_ID_RE = re.compile(r"^[0-9a-f]{32}$")
SHOWN = " It's on screen in the chat now. If that completes the request, reply now (tool \"reply\"): one or two sentences, saying \"you\" to the reader."
MAX_SERIES = 10
ALLOWED_SUFFIXES = (".csv", ".txt", ".tsv", ".xlsx", ".xlsm")


@dataclass
class Context:
    """What the assistant's tools act on: who is asking, the data, and this chat's folder (plus where the task came from, for the log)."""
    user: User
    repo: AnalyticsRepository
    data: object  # models.publishing.DataService
    folder: Path  # this chat's files
    audit: Optional[AuditLog] = None  # each tool call is logged as the user, from where they sent the task
    origin: Origin = field(default_factory=Origin)


def chat_folder(uploads: Path, user: User, chat_id: str) -> Path:
    """This user's folder for one chat. The chat id comes from the browser, so it must be 32 hex characters."""
    if not CHAT_ID_RE.match(chat_id or ""):
        raise ValueError("Bad chat id.")
    return Path(uploads) / "assistant" / str(user.id) / chat_id


def safe_name(name: str) -> str:
    """A file name safe to join onto the chat folder: no directories, no odd characters, at most 100 characters."""
    return re.sub(r"[^A-Za-z0-9._ -]+", "_", Path(name or "file").name).strip(" .")[:100] or "file"


def system_prompt(ctx: Context, tools: list[Tool]) -> str:
    """The model's instructions for this user (their name and role, whether they can save drafts, attached files, the tools)."""
    can = "can" if ctx.user.can("contribute") else "can't"
    files = ", ".join(sorted(p.name for p in ctx.folder.glob("*"))) if ctx.folder.exists() else ""
    return f"""You are the assistant inside ChallengeX Analytics, a dashboard over the USPS Household Diary Study: \
yearly reports on the mail American households send and receive, extracted into tables (each table has a title_key that \
links its printings across report editions, rows, and measures; values are by year).

You help {ctx.user.name} ({ctx.user.role_label}) explore the data, read files they attach, draw charts, and prepare changes. \
Work in small steps: call one tool at a time, look at its result, then decide the next step. When you have what you need, reply.

Rules:
- Every number you state must come from a tool result. Never estimate or invent values; say when data is missing.
- To find a table, search first (search_tables), then use table_details for its row and measure names. Pass the title_key \
(the short lowercase key search_tables shows), not the title.
- Leave out optional arguments you don't need; don't write placeholders.
- Do only what the user asked. Save draft requests only when the user asks to save, draft, add or submit something. \
Reply as soon as the task is done.
- Charts appear in the chat for the user. Draft requests are saved for the user to check and submit; a reviewer must approve \
them before anything is published. You can't publish or approve anything. This user {can} save draft requests.
- Keep replies short and plain, speaking to the user directly as "you". Mention charts you drew and drafts you saved \
(with their request number).

Files attached to this chat: {files or "none yet"}.

Tools:
{describe_tools(tools)}"""


def build_tools(ctx: Context) -> list[Tool]:
    """The assistant's tools for `ctx`, each logged to the activity log as the user when it runs."""
    return [_logged(ctx, tool) for tool in _tools(ctx)]


def _logged(ctx: Context, tool: Tool) -> Tool:
    if ctx.audit is None:
        return tool

    def run(args: dict) -> ToolResult:
        """Run the tool, then record the call (arguments clipped) in the activity log."""
        shown = {k: (v if len(str(v)) <= 300 else str(v)[:300] + "…") for k, v in (args or {}).items()}
        try:
            result = tool.run(args)
        except ToolError as exc:
            ctx.audit.record(f"AI tool: {tool.name}", category="ai", user=ctx.user, origin=ctx.origin, outcome="failed",
                             target=ctx.folder.name, detail={"args": shown, "error": str(exc)[:300]})
            raise
        ctx.audit.record(f"AI tool: {tool.name}", category="ai", user=ctx.user, origin=ctx.origin, target=ctx.folder.name, detail={"args": shown})
        return result

    return Tool(tool.name, tool.description, tool.params, run)


def _tools(ctx: Context) -> list[Tool]:
    t = _Tools(ctx)
    return [
        Tool("list_files", "List the files attached to this chat, with their sheets and tables.", {}, t.list_files),
        Tool("read_file", "Read an attached CSV or Excel file: each table's title, units, columns and rows.",
             {"file": "file name", "sheet": "optional sheet name (default: all sheets)"}, t.read_file),
        Tool("search_tables", "Search the published tables by words in their titles.", {"query": "words to look for"}, t.search_tables),
        Tool("table_details", "A published table's exact row names, measures and years.", {"title_key": "from search_tables"}, t.table_details),
        Tool("get_values", "Values by year for rows of a published table (newest edition per year).",
             {"title_key": "from search_tables", "rows": "list of exact row names", "measure": "exact measure name (default: the first)"},
             t.get_values),
        Tool("chart_data", "Draw a chart in the chat from published data.",
             {"title": "chart title", "series": "list of {title_key, row, measure, name}", "kind": "line or bar (default line)",
              "unit": "axis title (default: the table's units)", "percent": "true if values are percentages"}, t.chart_data),
        Tool("chart_file", "Draw a chart in the chat from a table in an attached file.",
             {"file": "file name", "table": "table number from read_file (default 0)", "rows": "row names to draw (default: up to 10)",
              "kind": "line or bar (default: line when columns are years, else bar)", "title": "optional chart title"}, t.chart_file),
        Tool("suggest_matches", "Which published tables a file's table looks like (to continue their series).",
             {"file": "file name", "table": "table number (default 0)"}, t.suggest_matches),
        Tool("list_graphs", "The graphs published on the Topics page.", {}, t.list_graphs),
        Tool("draft_graph", "Save a new Topics graph as a draft request (needs Analyst, Reviewer or Root).",
             {"title": "graph title", "topic": f"one of: {', '.join(ind.TOPICS)}", "question": "the question it answers",
              "unit": "axis title", "percent": "true/false", "display": "chart or table",
              "lines": "list of {name, title_key, row, measure} and/or combined lines {name, op: sum|difference|ratio|share, of: [line names], hidden}"},
             t.draft_graph),
        Tool("draft_table", "Save a table from an attached file as a draft request to add it to the data (needs Analyst, Reviewer or Root).",
             {"file": "file name", "table": "table number (default 0)", "report_id": "edition, e.g. FY2025", "fiscal_year": "edition year",
              "table_number": "e.g. 1.1", "title": "optional; default the file's title or the matched table's",
              "match_title_key": "optional published table to continue (rows are renamed to its names)", "units": "optional"},
             t.draft_table),
    ]


class _Tools:
    def __init__(self, ctx: Context):
        self.ctx = ctx

    # --- files -------------------------------------------------------------------------

    def _path(self, name: str) -> Path:
        if not name:
            raise ToolError("Say which file.")
        path = (self.ctx.folder / safe_name(name)).resolve()
        if path.parent != self.ctx.folder.resolve() or not path.exists():
            names = ", ".join(sorted(p.name for p in self.ctx.folder.glob("*"))) if self.ctx.folder.exists() else "none"
            raise ToolError(f"No attached file called {name!r}. Attached: {names}.")
        return path

    def _tables(self, name: str, sheet: str = "") -> list[tuple[str, tabular.Grid]]:
        path = self._path(name)
        try:
            sheets = tabular.read_upload(path.name, path.read_bytes())
        except Exception as exc:
            raise ToolError(f"Couldn't read {path.name}: {exc}") from exc
        if sheet and sheet not in sheets:
            sheet = ""  # an unknown sheet name (often a placeholder): read them all
        found = [(s, tabular.detect(rows)) for s, rows in sheets.items() if not sheet or s == sheet]
        found = [(s, g) for s, g in found if g.columns and g.rows]
        if not found:
            raise ToolError(f"No table found in {path.name}" + (f" sheet {sheet!r}" if sheet else "") + ".")
        return found

    def _table(self, args: dict) -> tabular.Grid:
        tables = self._tables(args.get("file", ""))
        index = int(args.get("table") or 0)
        if not 0 <= index < len(tables):
            raise ToolError(f"{args.get('file')} has tables 0–{len(tables) - 1}.")
        return tables[index][1]

    def list_files(self, _args: dict) -> ToolResult:
        """Tool: the attached files and the tables found in each."""
        files = sorted(self.ctx.folder.glob("*")) if self.ctx.folder.exists() else []
        if not files:
            return ToolResult("No files are attached. Ask the user to attach a CSV or Excel file.", "No files attached")
        lines = []
        for f in files:
            try:
                lines.append(f"{f.name}: " + "; ".join(f"table {i} (sheet {s}): {g.title or 'untitled'}, {len(g.rows)} rows"
                                                       for i, (s, g) in enumerate(self._tables(f.name))))
            except ToolError as exc:
                lines.append(f"{f.name}: {exc}")
        return ToolResult("\n".join(lines), f"{len(files)} file(s) attached")

    def read_file(self, args: dict) -> ToolResult:
        """Tool: an attached file's tables (title, units, columns, the first rows)."""
        tables = self._tables(args.get("file", ""), args.get("sheet", ""))
        out = []
        for i, (sheet, g) in enumerate(tables):
            rows = "\n".join(f"  {_series(r)}: {', '.join(v or '–' for v in r['values'])}" for r in g.rows[:25])
            more = f"\n  …and {len(g.rows) - 25} more rows" if len(g.rows) > 25 else ""
            out.append(f"Table {i} (sheet {sheet}): title {g.title or '(none)'!r}; units {g.units or '(none)'!r}; "
                       f"columns: {' / '.join(g.columns)}\n{rows}{more}" + (f"\n  notes: {g.notes}" if g.notes else ""))
        return ToolResult("\n\n".join(out), f"Read {args.get('file')}: {len(tables)} table(s), {sum(len(g.rows) for _, g in tables)} rows")

    def chart_file(self, args: dict) -> ToolResult:
        """Tool: chart rows of a table from an attached file."""
        g = self._table(args)
        wanted = [str(r) for r in args.get("rows") or []]
        rows = [r for r in g.rows if not wanted or r["row"] in wanted or _series(r) in wanted][:MAX_SERIES]
        if not rows:
            raise ToolError(f"None of those rows are in the table. Rows: {', '.join(r['row'] for r in g.rows[:30])}.")
        years = [tabular.split_column(c)[1] for c in g.columns]
        by_year = all(years)
        kind = args.get("kind") or ("line" if by_year else "bar")
        series = {}
        for r in rows:
            points = [(years[j] if by_year else c, parse_value(v)[0]) for j, (c, v) in enumerate(zip(g.columns, r["values"]))]
            series[_series(r)] = [(x, y) for x, y in points if y is not None]
        title = args.get("title") or g.title or Path(args.get("file", "")).stem
        fig = _figure(series, title, g.units, any("%" in v for r in rows for v in r["values"]), kind)
        return ToolResult(f"Drew a {kind} chart “{title}” with {len(series)} series.{SHOWN}", f"Chart: {title}", charts=[fig])

    def suggest_matches(self, args: dict) -> ToolResult:
        """Tool: published tables a file's table looks like, and row renames to match the best one."""
        g = self._table(args)
        found = matching.suggest_tables(self.ctx.repo, g.title, [r["row"] for r in g.rows] + [_series(r) for r in g.rows])
        if not found:
            return ToolResult("No published table looks like it; it would start new series.", "No matching tables")
        lines = [f"{t['title_key']} | {t['title']} (table {t['table_number']}, newest {t['last_year']}) score {t['score']}" for t in found]
        renames = matching.row_renames(self.ctx.repo, found[0]["title_key"], [_series(r) for r in g.rows])
        if renames:
            lines.append("Row names that would be renamed to match the best one: " + "; ".join(f"{a} → {b}" for a, b in renames.items()))
        return ToolResult("\n".join(lines), f"Best match: {found[0]['title']}")

    # --- published data ----------------------------------------------------------------

    def search_tables(self, args: dict) -> ToolResult:
        """Tool: published table titles matching some words, best first."""
        query = str(args.get("query") or "").strip().lower()
        if not query:
            raise ToolError("Give some words to search for.")
        words = [w for w in re.findall(r"[a-z0-9]+", query) if len(w) > 2] or [query]
        scored = []
        for t in self.ctx.repo.get_title_catalog().iter_rows(named=True):
            text = f"{t['title_key']} {(t['title'] or '').lower()}"
            hits = sum(w in text for w in words)
            if hits:
                scored.append((hits + SequenceMatcher(None, query, t["title_key"]).ratio(), t))
        scored.sort(key=lambda x: (-x[0], -x[1]["reports"]))
        if not scored:
            return ToolResult(f"No table titles contain {query!r}. Try other words.", f"No tables for “{query}”")
        lines = [f'title_key="{t["title_key"]}"  title="{t["title"]}"  (table {t["table_number"]}, {t["reports"]} editions, newest {t["last_year"]})'
                 for _, t in scored[:10]]
        return ToolResult("Pass title_key (not the title) to the other tools.\n" + "\n".join(lines), f"Searched “{query}”: {len(scored)} table(s)")

    def table_details(self, args: dict) -> ToolResult:
        """Tool: a published table's measures, rows and years."""
        key = self._title_key(args)
        opts = self.ctx.repo.get_compare_options(key)
        rows = opts["rows"]
        years = self.ctx.repo.get_points(key)["data_year"]
        span = f"{years.min()}–{years.max()}" if len(years) else "no values"
        text = (f"Table {key}: years {span}.\nMeasures: {' | '.join(opts['measures'])}\nRows ({len(rows)}): "
                + " | ".join(rows[:80]) + (" | …" if len(rows) > 80 else ""))
        return ToolResult(text, f"Details of {key}: {len(rows)} rows, {len(opts['measures'])} measures")

    def get_values(self, args: dict) -> ToolResult:
        """Tool: values by year for rows of a published table."""
        key = self._title_key(args)
        opts = self.ctx.repo.get_compare_options(key)
        measure = self._measure(opts, args.get("measure"))
        rows = [self._row(opts, r) for r in args.get("rows") or []]
        if not rows:
            raise ToolError(f"Say which rows. Rows: {' | '.join(opts['rows'][:40])}.")
        df = self.ctx.repo.get_compare_series(key, rows, measure)
        lines = []
        for row in rows:
            part = df.filter(df["series"] == row).sort("data_year")
            lines.append(f"{row}: " + ", ".join(f"{y}={v:g}" for y, v in zip(part["data_year"], part["value"])) if part.height else f"{row}: no values")
        return ToolResult(f"{key}, measure {measure} (newest edition per year):\n" + "\n".join(lines), f"Values for {len(rows)} row(s) of {key}")

    def chart_data(self, args: dict) -> ToolResult:
        """Tool: chart rows of published tables."""
        specs = args.get("series") or []
        if not isinstance(specs, list) or not specs:
            raise ToolError("series must be a list of {title_key, row, measure, name}.")
        series, units = {}, set()
        catalog = self.ctx.repo.get_title_catalog()
        for spec in specs[:MAX_SERIES]:
            key = self._title_key(spec)
            units.add(catalog.filter(catalog["title_key"] == key)["units"].item() or "")
            opts = self.ctx.repo.get_compare_options(key)
            measure = self._measure(opts, spec.get("measure"))
            row = self._row(opts, spec.get("row", ""))
            df = self.ctx.repo.get_compare_series(key, [row], measure).sort("data_year")
            series[spec.get("name") or row.split(" › ")[-1]] = list(zip(df["data_year"].to_list(), df["value"].to_list()))
        title = args.get("title") or "Chart"
        unit = units.pop() if len(units) == 1 and next(iter(units)) else args.get("unit") or ""  # the table's own units beat a guess
        fig = _figure(series, title, unit, bool(args.get("percent")), args.get("kind") or "line")
        empty = [n for n, pts in series.items() if not pts]
        note = f" No values for: {', '.join(empty)}." if empty else ""
        return ToolResult(f"Drew “{title}” with {len(series)} series.{note}{SHOWN}", f"Chart: {title}", charts=[fig])

    def list_graphs(self, _args: dict) -> ToolResult:
        """Tool: the Topics graphs currently published."""
        graphs = ind.catalog(self.ctx.repo)
        return ToolResult("\n".join(f"{g.id} | {g.topic} | {g.title}: {g.question}" for g in graphs), f"{len(graphs)} Topics graphs")

    def _title_key(self, args: dict) -> str:
        """The title_key meant: the key itself, or a table title (models often pass the title instead)."""
        given = str(args.get("title_key") or args.get("title") or "").strip()
        catalog = self.ctx.repo.get_title_catalog()
        known = set(catalog["title_key"].to_list())
        for candidate in (given, given.lower(), make_title_key(given)):
            if candidate in known:
                return candidate
        by_title = {(t or "").lower(): k for k, t in zip(catalog["title_key"], catalog["title"])}
        if given.lower() in by_title:
            return by_title[given.lower()]
        raise ToolError(f"Unknown title_key {given!r}; use search_tables to find one.")

    @staticmethod
    def _row(opts: dict, row: str) -> str:
        """The published row meant, ignoring case and a missing group ('First-class mail' -> 'First-Class Mail')."""
        row = str(row or "").strip()
        if row in opts["rows"]:
            return row
        lowered = {r.lower(): r for r in opts["rows"]} | {r.split(" › ")[-1].lower(): r for r in opts["rows"]}
        if row.lower() in lowered:
            return lowered[row.lower()]
        raise ToolError(f"{row!r} isn't a row of this table. Rows: {' | '.join(opts['rows'][:40])}.")

    @staticmethod
    def _measure(opts: dict, measure) -> str:
        measures = opts["measures"]
        if not measure or len(measures) == 1:
            return measures[0] if measures else ""
        lowered = {m.lower(): m for m in measures}
        if str(measure).lower() in lowered:
            return lowered[str(measure).lower()]
        raise ToolError(f"Unknown measure {measure!r}. Measures: {' | '.join(measures)}.")

    # --- drafts ------------------------------------------------------------------------

    def _save(self, ops: list[dict], title: str, message: str) -> ToolResult:
        if not self.ctx.user.can("contribute"):
            raise ToolError("This account can't save requests (only Analyst, Reviewer and Root accounts can).")
        problems = changes.check(self.ctx.repo, ops)
        plain = [{"message": p.message, "blocking": p.blocking} for p in problems]
        try:
            request = self.ctx.data.requests.create(self.ctx.user, kind=changes.kind_of(ops), title=title, message=message, ops=ops,
                                                    problems=plain, submit=False)
        except RequestError as exc:
            raise ToolError(str(exc)) from exc
        issues = "; ".join(("BLOCKING: " if p.blocking else "") + p.message for p in problems[:8]) or "no problems found"
        link = {"href": f"/requests?id={request.id}", "label": f"Open draft request #{request.id}"}
        return ToolResult(f"Saved draft request #{request.id} “{title}”. Checks: {issues}. The user must submit it for review on the Requests page.{SHOWN}",
                          f"Saved draft #{request.id}", links=[link])

    def draft_graph(self, args: dict) -> ToolResult:
        """Tool: save a new Topics graph as a draft request (needs "contribute"), and show its preview."""
        specs = args.get("lines") or []
        if not isinstance(specs, list) or not specs:
            raise ToolError("lines must be a non-empty list.")
        lines = []
        for spec in specs:
            name = str(spec.get("name") or spec.get("row") or "").strip()
            if spec.get("op"):
                if spec["op"] not in ind.OPS:
                    raise ToolError(f"op must be one of {', '.join(ind.OPS)}.")
                lines.append(ind.Line(name, op=spec["op"], of=tuple(spec.get("of") or ()), hidden=bool(spec.get("hidden"))))
                continue
            key = self._title_key(spec)
            opts = self.ctx.repo.get_compare_options(key)
            row = self._row(opts, spec.get("row", ""))
            keys = [key, *matching.similar_titles(self.ctx.repo, key)]
            lines.append(ind.Line(name or row.split(" › ")[-1], rows=tuple(matching.similar_rows(self.ctx.repo, keys, row)),
                                  measures=(self._measure(opts, spec.get("measure")),), title_keys=tuple(keys), hidden=bool(spec.get("hidden"))))
        graph = ind.Indicator(
            id="", topic=args.get("topic") if args.get("topic") in ind.TOPICS else list(ind.TOPICS)[0], title=str(args.get("title") or "").strip(),
            question=str(args.get("question") or "").strip(), unit=str(args.get("unit") or "").strip(),
            title_keys=tuple(dict.fromkeys(k for line in lines for k in line.title_keys)), lines=tuple(lines),
            percent=bool(args.get("percent")), display="table" if args.get("display") == "table" else "chart", author=self.ctx.user.username,
        )
        graph = ind.with_id(graph, {g.id for g in ind.catalog(self.ctx.repo)})
        result = self._save([changes.put_indicator(graph)], f"Add the Topics graph “{graph.title}”", "Drafted with the AI assistant.")
        view = iv.compute(self.ctx.repo, graph, None, False, HdsFilters())
        result.charts.append(json.loads(iv.figure(view).to_json()))
        return result

    def draft_table(self, args: dict) -> ToolResult:
        """Tool: save a table from an attached file as a draft add-table request (needs "contribute")."""
        g = self._table(args)
        match = str(args.get("match_title_key") or "").strip()
        title = str(args.get("title") or "").strip()
        units = str(args.get("units") or g.units)
        if match:
            match = self._title_key({"title_key": match})
            catalog = self.ctx.repo.get_title_catalog()
            t = catalog.filter(catalog["title_key"] == match).row(0, named=True)
            title = title or t["title"]
            units = units or (t["units"] or "")
            renames = matching.row_renames(self.ctx.repo, match, [_series(r) for r in g.rows])
            for r in g.rows:
                if _series(r) in renames:
                    r["group"], _, r["row"] = renames[_series(r)].rpartition(" › ")
            if make_title_key(title) != match:
                raise ToolError(f"The title {title!r} wouldn't continue {match}; leave title empty to use the published one.")
        title = title or g.title
        try:
            fiscal_year = int(args.get("fiscal_year") or 0)
        except (TypeError, ValueError):
            raise ToolError("fiscal_year must be a year, e.g. 2025.") from None
        op = changes.add_table(report_id=str(args.get("report_id") or ""), fiscal_year=fiscal_year, table_number=str(args.get("table_number") or ""),
                               title=title, cells=g.cells(), units=units, notes=g.notes, source=f"ai:{safe_name(args.get('file', ''))}")
        return self._save([op], f"Add {title} ({op['report']['report_id']})", "Drafted with the AI assistant from an attached file.")


def _series(r: dict) -> str:
    return f"{r['group']} › {r['row']}" if r.get("group") else r["row"]


def _figure(series: dict[str, list[tuple]], title: str, unit: str, percent: bool, kind: str) -> dict:
    colors = color_map(list(series))
    fig = go.Figure()
    for name, points in series.items():
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        fig.add_trace(go.Scatter(x=xs, y=ys, name=name, mode="lines+markers", line={"color": colors[name], "width": 2.5},
                                 hovertemplate=f"{name}<br>%{{x}}: %{{y:,.4g}}{'%' if percent else ''}<extra></extra>"))
    fig.update_layout(title={"text": title, "x": 0, "font": {"size": 15}}, height=340, margin={"l": 50, "r": 20, "t": 50, "b": 40},
                      yaxis_title=unit or None, legend={"orientation": "h", "y": -0.18}, hovermode="x unified")
    if kind == "bar":
        fig = restyle(fig, "bar")
    return json.loads(fig.to_json())


def welcome_tips(user: Optional[User]) -> list[str]:
    """Starter prompts for the empty chat; the drafting ones only for accounts that can save requests."""
    tips = ["Which tables show how households pay their bills?", "Chart First-Class Mail and Marketing Mail volume over time."]
    if user and user.can("contribute"):
        tips += ["I attached a spreadsheet: read it, chart it, and draft it as a new table.",
                 "Draft a Topics graph of periodicals per household."]
    return tips
