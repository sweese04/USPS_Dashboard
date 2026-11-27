"""Dashboard: the home page. Where household mail is heading, every Topics graph, each person's own cards, and What if.

Tabs: Outlook (dashboard/outlook_view.py: the ten-year projections of every series, what's coming up and what's in decline,
with an AI-written summary), Topics (dashboard/topic_cards.py: every published graph as a small card, grouped by subject; the
old /topics address lands here), My dashboard (below), What if (dashboard/whatif_view.py: AI-built scenarios; "ai" accounts),
About.

My dashboard is made of cards each person arranges for themselves.

Every account starts on the same layout (models/dashboard_layout.DEFAULT): eight headline numbers, the mail each household
receives (stacked bars, and its mix in the chosen year), how bills get paid, letters against packages, the biggest risers
and fallers, what changed, and the top insights from Trends. "Customise" lets the person add cards (the command hub, the
same pop-up picker the other pages use: headline numbers, charts of any Topics graph, lists), move, resize, restyle, edit or
remove them, and reset to the default. Their layout is kept on the server for their account only
(models/dashboard_layout.LayoutStore) and checked against the published graphs every time it's drawn.

Everything is built from Topics graphs (models/indicators.py), so every number is a stitched, sourced series the Topics pages
also show; the cards are drawn by dashboard/dashboard_cards.py and the arithmetic lives in models/dashboard_metrics.py. The
"As of year" picker offers every year any card has (the FY2025 report prints only some series, so each tile names the year
its number is from). Volumes are pieces per household per year, the newest reports' layout: older years were converted
(models/table_links.py), which the warning at the bottom and the About tab explain.

Callbacks (Input -> what changes): data refresh or a layout change -> the years in the picker; year, a picked class, a layout
change, customising or the card being edited (or refresh) -> the cards, the as-of line, the sources and the warning;
Customise / Done -> customising on or off; a card's buttons -> the card moved, resized, picked for editing or removed; the
Add a card picker -> a new card; Reset -> the default layout; the card being edited -> its editor (lines, style, size); its
lines, style or size changed -> that card; a click on a class in a mix -> it's picked out in the other charts.
"""
from __future__ import annotations

from typing import Optional

from dash import ALL, Dash, Input, Output, State, ctx, dcc, html, no_update

from dashboard import command_hub as hub
from dashboard import dashboard_cards as cards_view
from dashboard import indicator_view as iv
from dashboard import outlook_view, topic_cards, whatif_view
from dashboard.auth import audit, can, current_user
from dashboard.components import Subpage, about_card, callout, explainer, how_it_works, page_header, panel, subpages
from dashboard.sources_view import source_library, source_line
from dashboard.state import STATE_INPUTS, insights, layouts
from models import dashboard_layout as dl
from models import dashboard_metrics as dm
from models import indicators as ind
from models import table_links
from models.repository import AnalyticsRepository, HdsFilters

PATH = "/dashboard"
NAME = "Dashboard"
ICON = "▦"
SECTION = "Explore"
PERMISSION = "explore"

# The Topics page moved here (its Topics tab); its address and tabs land on that tab.
MOVED_FROM = ("/topics",)

ADD = "dash-add"        # the Add a card picker (command hub)
LINES = "dash-lines"    # the edited card's lines (command hub)


# --- the person's layout ---------------------------------------------------------------------------------------------------


def _catalog(repo: AnalyticsRepository) -> tuple[dict, dict, dict]:
    """The published graphs: {id: line names}, {id: is a percentage}, {id: Indicator}."""
    graphs = ind.catalog(repo)
    return ({g.id: [line.name for line in g.shown_lines] for g in graphs}, {g.id: g.percent for g in graphs}, {g.id: g for g in graphs})


def default_cards(repo: AnalyticsRepository) -> list[dict]:
    """The layout every account starts with, checked against today's graphs."""
    graphs, percent, _ = _catalog(repo)
    return dl.validate(dl.DEFAULT, graphs, percent)


def cards_for(repo: AnalyticsRepository, user=None) -> list[dict]:
    """The signed-in person's Dashboard (their saved layout, else the default), checked against today's graphs."""
    graphs, percent, _ = _catalog(repo)
    user = user if user is not None else current_user()
    saved = layouts().get(user) if user is not None else None
    return dl.validate(saved if saved is not None else dl.DEFAULT, graphs, percent)


def _save(repo: AnalyticsRepository, cards: list[dict], action: str) -> list[dict]:
    """Check and keep the person's new layout; logs which control was used (never the cards' contents)."""
    user = current_user()
    graphs, percent, _ = _catalog(repo)
    clean = dl.validate(cards, graphs, percent)
    if user is not None:
        layouts().save(user, clean)
        audit("customise dashboard", category="ui", target=action, detail={"cards": len(clean)})
    return clean


def board_for(repo: AnalyticsRepository, cards: list[dict], year: Optional[int] = None, *, focus=None, editing=False, selected=None,
              scan=None) -> cards_view.Board:
    """What the cards need: the views of the graphs they use (and every graph's, for a risers-and-fallers card), the chosen
    year (one the cards have, else the latest), and the insights scan (`scan`, else the app's latest when a card shows it)."""
    graph_ids = {c["graph"] for c in cards if c.get("graph")}
    every = any(c["kind"] == "movers" for c in cards)
    found = {g.id: g for g in ind.catalog(repo)} if every or graph_ids else {}
    wanted = found if every else {gid: found[gid] for gid in graph_ids if gid in found}
    views = {gid: iv.compute(repo, g, None, False, HdsFilters()) for gid, g in wanted.items()}
    board = cards_view.Board({gid: v for gid, v in views.items() if gid in graph_ids}, 0, focus=focus, editing=editing,
                             selected=selected, every=views if every else {}, cards=cards)
    if scan is None and any(c["kind"] == "insights" for c in cards):
        try:
            scan = insights().latest()
        except RuntimeError:  # outside a request (a script): no insights service
            scan = None
    board.scan = scan or None
    try:
        board.trends = can("workspace")  # Trends' own permission (its insights open there)
    except RuntimeError:
        board.trends = False
    span = years_of(cards, board)
    board.year = year if year in span else (span[-1] if span else 0)
    return board


def years_of(cards: list[dict], board: cards_view.Board) -> list[int]:
    """Every year any tile or chart on the layout has a value for."""
    years: set[int] = set()
    for c in cards:
        if c["kind"] == "tile":
            years |= {int(y) for y in cards_view.tile_series(board, c)[0]}
        elif c["kind"] == "chart":
            lines = board.lines(c["graph"])
            years |= {int(y) for n in c["lines"] if n in lines for y in lines[n][0]}
    return sorted(years)


# --- layout ------------------------------------------------------------------------------------------------------------------


def moved_to(path: str, args: dict) -> str:
    """The Dashboard address for the old Topics page (any of its tabs): the Topics tab."""
    return PATH + "?tab=topics"


def layout(tab: str = "", **_kwargs) -> html.Div:
    """Tabs: Outlook (where every series is heading), Topics (every published graph as a card), My dashboard (the person's own
    cards, with the Customise editor), What if (AI scenarios; accounts with the "ai" permission), About."""
    editor = html.Div([
        html.Div([
            hub.command_hub(ADD, "Add a card", title="Add a card to your Dashboard", placeholder="Search the headline numbers, charts and lists",
                            nav_label="Kinds", persist=False, class_name="dash-add"),
            html.Div([html.Button("Reset to the default", id="dash-reset", n_clicks=0, className="btn btn-ghost btn-small"),
                      html.Button("Done", id="dash-done", n_clicks=0, className="btn btn-primary btn-small")], className="dash-editor-actions"),
        ], className="dash-editor-row"),
        html.P("Use the buttons on each card to move it, change its size, edit what it shows, or take it off. Your layout is kept for "
               "your account only; other people keep their own.", className="dash-note"),
        html.Div([
            html.Div(id="dash-editing-title", className="dash-editing-title"),
            html.Div([
                hub.command_hub(LINES, "Lines shown", title="Lines to show", placeholder="Search this graph's lines", persist=False,
                                class_name="dash-lines"),
                html.Div([html.Label("Style", className="field-label"), dcc.RadioItems(id="dash-style", className="dash-radio", inline=True)],
                         id="dash-style-field"),
                html.Div([html.Label("Size", className="field-label"), dcc.RadioItems(id="dash-size", className="dash-radio", inline=True)]),
            ], className="dash-card-fields"),
        ], id="dash-card-editor", className="dash-card-editor", hidden=True),
    ], id="dash-editor", className="card dash-editor", hidden=True)
    board = [
        html.Div([html.Div(id="dash-asof", className="dash-asof"),
                  html.Div([html.Label("As of year", className="field-label", htmlFor="dash-year"),
                            dcc.Dropdown(id="dash-year", clearable=False, searchable=False, className="dash-year"),
                            html.Button("✎ Customise", id="dash-customise", n_clicks=0, className="btn btn-ghost btn-small dash-customise",
                                        title="Add, move, resize or remove cards")], className="dash-year-field")],
                 className="dash-toolbar"),
        editor,
        html.Div(id="dash-grid", className="dash-grid"),
        html.Div(id="dash-sources"),
        html.Div(id="dash-linked"),
        dcc.Store(id="dash-focus"),
        dcc.Store(id="dash-editing", data=False),
        dcc.Store(id="dash-selected"),
        dcc.Store(id="dash-rev", data=0),
    ]
    return html.Div(
        [
            page_header(NAME, "Where household mail is heading, every Topics graph, the numbers you follow, and futures you want to explore."),
            subpages("dashboard", [
                Subpage("outlook", "Outlook", outlook_view.tab()),
                Subpage("topics", "Topics", [topic_cards.jump_bar(), html.Div(id="dash-topics", className="topics")]),
                Subpage("mine", "My dashboard", board),
                Subpage("whatif", "What if", whatif_view.tab()) if whatif_view.allowed() else None,
                Subpage("about", "About", _about()),
            ], tab),
        ],
        className="stack dash-page",
    )


def _about() -> list:
    return [
        how_it_works([
            ("The Outlook tab", ["Where every series is heading over the next ten years, if its past pattern continues: a short summary "
                                 "(written by the AI model from the projections, every number checked), the series coming up (green) and "
                                 "those in decline (red) as small cards, and, folded away, the many holding steady. Each card shows the "
                                 "history running into the forecast and its shaded likely range, the change by the last year, and how sure "
                                 "the forecast is. Click a card to see it year by year below, with a link on to Trends or its Topics graph.",
                                 "“Every table” looks at every series in every report; pick “Topics graphs only” to keep to the graphs."]),
            ("The Topics tab", ["Every published graph as a small card, grouped by subject; the links at the top jump to a subject. Click "
                                "a card to open its graph's own page."]),
            ("The What if tab (Analyst accounts and above)", ["Describe a future, such as “What if USPS becomes the main carrier again and "
                                                              "people use the internet less?”, and select Build my scenario. The AI turns it "
                                                              "into assumptions about a few drivers (internet use, online shopping, paying bills "
                                                              "electronically, packages, letters, advertising), shown as sliders you can move. "
                                                              "The dashboard then recalculates every series' ten-year outlook and shows the ones "
                                                              "it lifts and lowers most, with a short story. Download it as a CSV or keep it in "
                                                              "My files."]),
            ("My dashboard: pick a year", ["Use “As of year” at the top right. Every card redraws as of that year; it starts on the latest year any card "
                             "has. Reports skip some years, and the newest report prints fewer series, so each tile says which year its "
                             "number is from."]),
            ("My dashboard: read the tiles", ["Each tile is one headline number: its value, the change since the previous year that was printed (▲ up, "
                                "▼ down; percentage points for shares), the change since the first year, and a small line of its history "
                                "with the chosen year marked. A ring shows a share out of 100. Click a tile to open its Topics graph."]),
            ("My dashboard: charts and lists", ["Charts draw a Topics graph's lines in the style chosen for them; click a class in a mix to "
                                           "pick it out in the other charts, and again to show them all. What changed: three sentences "
                                           "about your headline numbers, picked from the numbers themselves (not by AI). Top insights: "
                                           "the biggest moves Trends found across every table when the newest data arrived. Click any "
                                           "card's title to open it in depth."]),
            ("My dashboard: make it yours", ["Select “✎ Customise”. Add a card picks from every headline number, every Topics graph as a chart, and "
                               "the lists, in the same pop-up picker the other pages use. On each card, ◀ ▶ move it, the size button "
                               "cycles its width, “Edit” opens its lines, style and size above the cards, and ✕ takes it off. "
                               "Reset to the default puts back the layout everyone starts with. Select Done when you're finished.",
                               "Your layout is kept for your account only, so everyone can follow what matters to them."]),
            ("Check the sources", ["The line at the bottom names the printed tables the numbers come from, with a link to open the report "
                                   "at the page. Each Topics graph's Printed & converted tab shows every number as printed beside the "
                                   "value used."]),
        ], page="the Dashboard"),
        about_card("About the Dashboard", [
            "The home page: where household mail is heading (Outlook), every graph of the Household Diary Study's main measures "
            "(Topics), the numbers you follow (My dashboard), and futures you'd like to explore (What if). Trends is where to look "
            "back at what changed.",
            "The Outlook and What if are forecasts and scenarios worked out by the dashboard's own formulas from the printed "
            "numbers; the AI only explains them and turns your questions into assumptions, and every number it writes is checked.",
            "My dashboard: every account starts with the same cards, and each person can change theirs.",
            "Everything here comes from the Topics graphs, which join each measure's printed tables across the reports. A tile that "
            "adds several lines (all mail is the five classes; Marketing Mail is commercial plus nonprofit) counts only the years "
            "every part was printed. Electronic bill payments are the FY2025 report's group: online payments plus automatic bank "
            "deductions and credit card charges.",
            "Mail volumes are shown per household per year, the way the FY2024 and FY2025 reports print them. The FY2025 report "
            "prints only periodicals and packages by class, so the mail totals stop at 2024 while bills and packages reach 2025.",
            "Arrows show direction, not whether a change is good or bad.",
        ]),
        panel("How the 2024 and 2025 figures were put together", html.Div([
            callout(table_links.WARNING, tone="warn"), explainer(list(table_links.EXPLAINED))], className="stack"),
            subtitle="The FY2024 and FY2025 reports redesigned the study. Read this before comparing years on either side of 2024."),
    ]


# --- the Add a card picker ------------------------------------------------------------------------------------------------------


def add_catalog(repo: AnalyticsRepository) -> dict:
    """What can be added: a headline number for every Topics line, a chart of every Topics graph, and the lists."""
    _, _, found = _catalog(repo)
    items = []
    for g in found.values():
        for line in g.shown_lines:
            items.append(hub.item(f"tile|{g.id}|{line.name}", line.name, category="tiles", description=g.title, badges=[g.topic]))
    for g in found.values():
        items.append(hub.item(f"chart|{g.id}", g.title, category="charts", description=g.question, badges=[g.topic]))
    items += [hub.item("movers", dl.KINDS["movers"], category="lists", description="The Topics lines that rose or fell most over five years."),
              hub.item("changes", dl.KINDS["changes"], category="lists", description="Three sentences about your headline numbers."),
              hub.item("insights", dl.KINDS["insights"], category="lists", description="The biggest moves across every table, from Trends.")]
    counts = {k: sum(i["category"] == k for i in items) for k in ("tiles", "charts", "lists")}
    return hub.catalog([hub.category("tiles", "Headline numbers", counts["tiles"]), hub.category("charts", "Charts", counts["charts"]),
                        hub.category("lists", "Lists", counts["lists"])], items)


def card_from_pick(value) -> Optional[dict]:
    """A new card for a picker value ("tile|<graph>|<line>", "chart|<graph>", or a list's kind), or None if it's not one.
    The value comes from the browser: `validate` decides whether the graph and line exist."""
    if not isinstance(value, str) or not value or len(value) > 300:
        return None
    kind, _, rest = value.partition("|")
    if kind == "tile":
        graph, _, line = rest.partition("|")
        return dl.card("tile", graph, [line])
    if kind == "chart":
        return dl.card("chart", rest, size="m")
    if kind in ("movers", "changes", "insights") and not rest:
        return dl.card(kind)
    return None


def editing_title(card: dict, graph) -> str:
    """What the editor calls the card being edited."""
    if card.get("label"):
        return card["label"]
    if card["kind"] == "tile" and len(card["lines"]) == 1:
        return card["lines"][0]
    return graph.title if graph else dl.KINDS[card["kind"]]


# --- the bottom of the page ----------------------------------------------------------------------------------------------------


def linked_note(board: cards_view.Board):
    """The warning at the bottom when any number shown was carried over from an older table (models/table_links.py)."""
    if not any(getattr(view, "linked", False) for view in board.views.values()):
        return None
    return callout(html.Span([table_links.WARNING + " ", dcc.Link("How the figures were put together", href=f"{PATH}?tab=about"),
                              ". Each graph's Printed & converted tab shows the numbers as printed."]), tone="warn")


def _sources(board: cards_view.Board) -> html.Div:
    seen, srcs = set(), []
    for view in board.views.values():
        for s in view.sources:
            if s.table_id not in seen:
                seen.add(s.table_id)
                srcs.append(s)
    return source_line(srcs, source_library().available(), "each graph's Topics page")


def summary(repo: AnalyticsRepository, year: Optional[int] = None) -> str:
    """The Dashboard as plain text (the person's tiles, what changed, the biggest risers and fallers), for the AI pop-up:
    explain mode answers from it and checks its numbers against it. `year` defaults to the latest."""
    try:
        cards = cards_for(repo)
    except RuntimeError:  # outside a request: the default layout
        cards = default_cards(repo)
    board = board_for(repo, cards, year, scan=False)
    if not years_of(cards, board):
        return "The Dashboard has no household mail figures yet."
    out = [f"Dashboard as of {board.year} (each figure names its own year: reports skip some years)."]
    for c in cards:
        if c["kind"] != "tile":
            continue
        graph = board.graph(c["graph"])
        percent = bool(graph and graph.percent)
        t = dm.tile(cards_view.tile_series(board, c), board.year, percent)
        if t.value is None:
            continue
        parts = [f"{dm.compact(t.value, percent)} {cards_view.tile_unit(graph)} in {t.year}"]
        if t.delta is not None:
            parts.append(f"{dm.signed(t.delta, percent)} vs {t.previous_year}")
        if t.since is not None and t.first_year != t.year:
            parts.append(f"{dm.signed(t.since, percent)} since {t.first_year}")
        out.append(f"- {cards_view.card_title(c, board)}: " + "; ".join(parts))
    found = cards_view.change_items(cards, board)
    if found:
        out.append("What changed: " + " ".join(i.text for i in found))
    every = board_for(repo, [dl.card("movers", size="m")], board.year, scan=False).every
    ranked = cards_view.movers(every, board.year)
    describe = lambda m: f"{m.name} ({m.graph_title}) {m.pct:+.0f}% from {m.start_year} to {m.end_year}"  # noqa: E731
    rise = [describe(m) for m in ranked[:cards_view.MOVERS_EACH] if m.pct > 0]
    fall = [describe(m) for m in reversed(ranked[-cards_view.MOVERS_EACH:]) if m.pct < 0]
    if rise or fall:
        out.append(f"Biggest risers over {cards_view.WINDOW} years: {'; '.join(rise) or 'none'}. Biggest fallers: {'; '.join(fall) or 'none'}.")
    return "\n".join(out)


# --- callbacks -------------------------------------------------------------------------------------------------------------------


def warm(repo: AnalyticsRepository, filters: HdsFilters) -> None:
    """Fill the cache with the default Dashboard's graphs (and every graph, for the risers and fallers)."""
    board_for(repo, default_cards(repo), scan=False)


def _selected_card(cards: list[dict], selected) -> Optional[dict]:
    return next((c for c in cards if isinstance(selected, str) and c["id"] == selected), None)


def register_callbacks(app: Dash, repo: AnalyticsRepository) -> None:
    """Callbacks for the year picker, the cards, customising (the editor, each card's buttons, adding, resetting) and the mix."""
    hub.register(app, ADD)
    hub.register(app, LINES)
    outlook_view.register(app, repo)
    whatif_view.register(app, repo)  # each of its callbacks checks the "ai" permission itself

    @app.callback(Output("dash-topics", "children"), *STATE_INPUTS)
    def topics(filter_state, _refresh):
        """Filters or refresh -> the Topics tab: every topic's section, one card per published graph."""
        return topic_cards.sections(repo, HdsFilters.from_state(filter_state))

    @app.callback(Output("dash-year", "options"), Output("dash-year", "value"), Input("dash-rev", "data"), *STATE_INPUTS, State("dash-year", "value"))
    def years(_rev, _filters, _refresh, current):
        """Data refreshed or the layout changed -> the years that can be picked (every year any card has), keeping the current one."""
        cards = cards_for(repo)
        found = years_of(cards, board_for(repo, cards, scan=False))
        picked = current if isinstance(current, int) and current in found else (found[-1] if found else None)
        return [{"label": str(y), "value": y} for y in reversed(found)], picked

    @app.callback(
        Output("dash-asof", "children"),
        Output("dash-grid", "children"),
        Output("dash-sources", "children"),
        Output("dash-linked", "children"),
        Input("dash-year", "value"),
        Input("dash-focus", "data"),
        Input("dash-rev", "data"),
        Input("dash-editing", "data"),
        Input("dash-selected", "data"),
        *STATE_INPUTS,
    )
    def board(year, focus, _rev, editing, selected, _filters, _refresh):
        """Year, a picked class, a layout change, customising or the edited card (or refresh) -> the cards and the page's foot."""
        cards = cards_for(repo)
        if not cards:
            return "No cards yet", [callout("Your Dashboard has no cards. Select “✎ Customise” and add some, or reset to the default.")], None, None
        b = board_for(repo, cards, year if isinstance(year, int) else None, focus=focus if isinstance(focus, str) else None,
                      editing=bool(editing), selected=selected if isinstance(selected, str) else None)
        span = years_of(cards, b)
        if not span:
            return "No data yet", [callout("No household mail figures have been published yet.")], None, None
        asof = [html.Strong(f"As of {b.year}"), f" · {len(span)} years printed, {span[0]}–{span[-1]} · the Household Diary Study"]
        return asof, cards_view.draw(cards, b), _sources(b), linked_note(b)

    @app.callback(
        Output("dash-editing", "data"),
        Output("dash-editor", "hidden"),
        Output("dash-customise", "children"),
        Output("dash-selected", "data", allow_duplicate=True),
        Input("dash-customise", "n_clicks"),
        Input("dash-done", "n_clicks"),
        State("dash-editing", "data"),
        prevent_initial_call=True,
    )
    def customise(_open, _done, editing):
        """Customise or Done -> customising on or off (the editor and the cards' buttons appear or go)."""
        on = not editing if ctx.triggered_id == "dash-customise" else False
        return on, not on, "✓ Customising" if on else "✎ Customise", None

    @app.callback(
        Output("dash-rev", "data", allow_duplicate=True),
        Output("dash-selected", "data", allow_duplicate=True),
        Input({"type": cards_view.ACT, "card": ALL, "act": ALL}, "n_clicks"),
        State("dash-rev", "data"),
        State("dash-selected", "data"),
        prevent_initial_call=True,
    )
    def act(_clicks, rev, selected):
        """A card's button -> it's moved, resized, picked for editing (again: unpicked) or removed."""
        hit = ctx.triggered_id
        if not isinstance(hit, dict) or not (ctx.triggered and ctx.triggered[0].get("value")):
            return no_update, no_update  # a card was redrawn, not clicked
        cards, card_id, action = cards_for(repo), str(hit.get("card")), hit.get("act")
        found = _selected_card(cards, card_id)
        if found is None:
            return (rev or 0) + 1, None
        if action == "edit":
            return no_update, None if selected == card_id else card_id
        try:
            if action in ("left", "right"):
                cards = dl.move(cards, card_id, -1 if action == "left" else 1)
            elif action == "size":
                cards = dl.update(cards, card_id, size=dl.next_size(found))
            elif action == "remove":
                cards = dl.update(cards, card_id, remove=True)
            else:
                return no_update, no_update
        except dl.LayoutError:
            return (rev or 0) + 1, None
        # Ids are positions once saved: the card being edited keeps the selection under its new id (none if it was removed).
        selected = {old: f"c{k + 1}" for k, old in enumerate(c["id"] for c in cards)}.get(selected)
        _save(repo, cards, action)
        return (rev or 0) + 1, selected

    @app.callback(Output(f"{ADD}-catalog", "data"), Input("dash-editing", "data"))
    def add_options(editing):
        """Customising -> what the Add a card picker offers."""
        return add_catalog(repo) if editing else no_update

    @app.callback(
        Output("dash-rev", "data", allow_duplicate=True),
        Output("dash-selected", "data", allow_duplicate=True),
        Input(ADD, "data"),
        State("dash-rev", "data"),
        prevent_initial_call=True,
    )
    def add(value, rev):
        """A pick in Add a card -> that card at the end of the layout, picked for editing."""
        new = card_from_pick(value)
        if new is None:
            return no_update, no_update
        cards = _save(repo, cards_for(repo) + [new], "add")
        return (rev or 0) + 1, cards[-1]["id"] if cards else None

    @app.callback(Output(ADD, "data"), Input("dash-rev", "data"), prevent_initial_call=True)
    def clear_pick(_rev):
        """After a change, clear the picker so the same card can be added again."""
        return None

    @app.callback(
        Output("dash-rev", "data", allow_duplicate=True),
        Output("dash-selected", "data", allow_duplicate=True),
        Input("dash-reset", "n_clicks"),
        State("dash-rev", "data"),
        prevent_initial_call=True,
    )
    def reset(n, rev):
        """Reset to the default -> the person's own layout forgotten; they're back on the layout everyone starts with."""
        user = current_user()
        if not n or user is None:
            return no_update, no_update
        layouts().reset(user)
        audit("customise dashboard", category="ui", target="reset")
        return (rev or 0) + 1, None

    @app.callback(
        Output("dash-card-editor", "hidden"),
        Output("dash-editing-title", "children"),
        Output(f"{LINES}-catalog", "data"),
        Output(LINES, "data"),
        Output("dash-style", "options"),
        Output("dash-style", "value"),
        Output("dash-style-field", "hidden"),
        Output("dash-size", "options"),
        Output("dash-size", "value"),
        Input("dash-selected", "data"),
        Input("dash-rev", "data"),
        State("dash-editing", "data"),
    )
    def editor(selected, _rev, editing):
        """The card being edited (or a layout change) -> its editor: its lines, style and size."""
        found = _selected_card(cards_for(repo), selected) if editing else None
        if found is None:
            return True, None, no_update, no_update, [], None, True, [], None
        _, _, graphs = _catalog(repo)
        graph = graphs.get(found.get("graph") or "")
        title = [html.Span("Editing: ", className="dash-editing-label"), editing_title(found, graph)]
        lines = hub.catalog([], [hub.item(line.name, line.name) for line in graph.shown_lines], multi=True) if graph else hub.catalog([], [])
        styles = [{"label": label, "value": key} for key, label in dl.STYLES.items()] if found["kind"] == "chart" else []
        sizes = [{"label": dl.SIZE_LABELS[s], "value": s} for s in dl.KIND_SIZES[found["kind"]]]
        return (False, title, lines, list(found["lines"]) if graph else None, styles, found.get("style"), found["kind"] != "chart",
                sizes, found["size"])

    @app.callback(
        Output("dash-rev", "data", allow_duplicate=True),
        Input(LINES, "data"),
        Input("dash-style", "value"),
        Input("dash-size", "value"),
        State("dash-selected", "data"),
        State("dash-editing", "data"),
        State("dash-rev", "data"),
        prevent_initial_call=True,
    )
    def change(lines, style, size, selected, editing, rev):
        """The edited card's lines, style or size changed -> that card (nothing happens when nothing really changed)."""
        cards = cards_for(repo)
        found = _selected_card(cards, selected) if editing else None
        if found is None:
            return no_update
        changes = {}
        if ctx.triggered_id == LINES and isinstance(lines, list) and lines and lines != found["lines"]:
            changes["lines"] = [x for x in lines if isinstance(x, str)][:dl.MAX_LINES]
        elif ctx.triggered_id == "dash-style" and style != found.get("style") and dl.known(style, dl.STYLES):
            changes["style"] = style
        elif ctx.triggered_id == "dash-size" and size != found["size"] and dl.known(size, dl.KIND_SIZES[found["kind"]]):
            changes["size"] = size
        if not changes:
            return no_update
        _save(repo, dl.update(cards, found["id"], **changes), next(iter(changes)))
        return (rev or 0) + 1

    @app.callback(Output("dash-focus", "data"), Input({"type": cards_view.GRAPH, "card": ALL, "style": "mix"}, "clickData"),
                  State("dash-focus", "data"), prevent_initial_call=True)
    def pick(_clicks, focus):
        """A class clicked in a mix -> it's picked out in the other charts; clicking it again shows them all."""
        hit = ctx.triggered[0].get("value") if ctx.triggered else None
        try:
            name = hit["points"][0]["customdata"]
        except (TypeError, KeyError, IndexError):
            return no_update
        if not isinstance(name, str):
            return no_update
        return None if name == focus else name
