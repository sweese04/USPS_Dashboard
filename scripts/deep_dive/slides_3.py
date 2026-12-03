"""Part VI (the AI), Part VII (governance and security), Part VIII (wrap-up and demo) and the close."""
from __future__ import annotations

from . import assets
from . import style as st
from .deck import PARTS, Ctx, divider

MONO = "Consolas"


# -- Part VI ---------------------------------------------------------------------------------------------------------------

def part6(ctx: Ctx) -> None:
    """Part VI's divider: The AI."""
    divider(ctx, "VI", "The AI", "Seven AI features, built on one rule: the model proposes, code decides. Every number it writes is "
            "checked.", ["Seven features", "The assistant's loop", "Checking every number", "Eight safeguards", "Measuring it"], """
    Part six: the AI. There's a lot of AI in this dashboard, so I'll start with the one idea behind all of it, then go inside the
    assistant, show how every number it writes gets checked, the safeguards around it, and how we measured whether it works.
    """)


def ai_features(ctx: Ctx) -> None:
    """Slide: Seven AI features, one rule: the model proposes, code decides."""
    s = ctx.new()
    st.header(s, "VI · The AI", "Seven AI features, one rule: the model proposes, code decides")
    feats = [("AI assistant", "An agent with 33 tools: finds tables, charts, forecasts, prepares changes. Runs as you.", "Analysts"),
             ("Explain", "The pop-up on every page answers about what's on screen. No tools, only the page's numbers.", "Everyone"),
             ("Write-ups", "A plain-language summary of any Topics graph, for its page and the PDF reports.", "Analysts"),
             ("Outlook summary", "Two to four sentences over every series' ten-year projection, written once per scan.", "Dashboard"),
             ("What if", "A described future becomes driver assumptions; code moves every series; AI tells the story.", "Dashboard"),
             ("Let the AI pick", "Make a graph: from every graph that suits a table, the AI picks the clearest one.", "Make a graph"),
             ("Scan with AI", "Add data: finds the tables on a messy spreadsheet and how they're laid out.", "Add data")]
    w, h = 2.95, 1.95
    for i, (head, body, where) in enumerate(feats):
        col, row = (i % 4, 0) if i < 4 else (i - 4, 1)
        x = st.MX + col * (w + 0.13) + (0 if row == 0 else (w + 0.13) / 2)
        y = 1.75 + row * (h + 0.15)
        st.card(s, x, y, w, h)
        st.number(s, x + 0.15, y + 0.15, 0.38, i + 1, size=12)
        st.text(s, x + 0.62, y + 0.15, w - 0.75, 0.4, head, size=14.5, color=st.NAVY, font=st.HEAD, bold=True, anchor="m")
        st.text(s, x + 0.17, y + 0.65, w - 0.32, 1.0, body, size=11, color=st.INK2, line=1.05)
        st.text(s, x + 0.17, y + h - 0.37, w - 0.32, 0.3, where, size=9, color=st.BRONZE_INK, font=st.BODY_BOLD, caps=True, spacing=1.2)
    # the rule, as a band of two halves
    y = 6.0
    st.box(s, st.MX, y, 6.0, 0.82, fill=st.NAVY, radius=0.08, line=st.BRASS, line_w=0.9)
    st.text(s, st.MX + 0.25, y, 5.6, 0.82, [[("The model proposes  ", {"font": st.HEAD, "size": 17, "color": st.ENGRAVED, "bold": True}),
                                              ("words, choices, drafts, assumptions", {"color": st.MUTED_ON_DARK})]], size=12, anchor="m")
    st.box(s, 6.73, y, 6.0, 0.82, fill=st.WHITE, radius=0.08, line=st.BRASS, line_w=0.9)
    st.text(s, 6.98, y, 5.6, 0.82, [[("Code decides  ", {"font": st.HEAD, "size": 17, "color": st.NAVY, "bold": True}),
                                      ("numbers, permissions, what gets saved", {"color": st.INK2})]], size=12, anchor="m")
    st.chevron(s, 6.44, y + 0.21, 0.34, 0.4)
    st.notes(s, """
    There are seven AI features. The assistant is a full agent for analysts. Explain is the pop-up on every page that answers about
    what's on screen; viewers get it too, but with no tools at all. Write-ups summarise a Topics graph. The Outlook summary and What
    if are on the Dashboard. Let the AI pick chooses the clearest graph for a table. And Scan with AI finds the tables on a messy
    spreadsheet someone uploads.

    One rule runs through all seven: the model proposes, code decides. The model is good with words and choices, so it writes text,
    picks graphs, drafts changes and suggests assumptions. But the numbers always come from code, permissions are checked by code,
    and nothing gets saved because the model said so. If you remember one thing from this part, make it this.
    """)


def assistant(ctx: Ctx) -> None:
    """Slide: the assistant's loop, and every tool it has, grouped."""
    s = ctx.new()
    tools = ctx.d["code"]["tools"]
    st.header(s, "VI · The assistant", f"An agent loop with {len(tools)} tools, running as the signed-in person")
    # the loop
    steps = [("You ask", "Only your message is an instruction"), ("Context", "The page you're on, checked and fenced as data"),
             ("Model", "Calls tools, up to 6 a turn, or answers"), ("Tools run as you", "Your permissions; screened; logged"),
             ("Answer", "Streamed in; links cleaned"), ("Numbers checked", "Then 'Printed in' links")]
    x0, w, h = st.MX, 2.6, 0.72
    y = 1.75
    for i, (head, body) in enumerate(steps):
        fill = st.NAVY if i in (0, 5) else None
        st.flow_box(s, x0, y, w, h, head, body, title_size=12, body_size=9.5, fill=fill)
        if i < 5:
            st.arrow(s, x0 + w / 2, y + h + 0.02, x0 + w / 2, y + h + 0.16, width=1.6)
        y += h + 0.18
    st.arrow(s, x0 + w + 0.05, 3.9, x0 + w + 0.05, 2.95, width=1.6, elbow=False, color=st.BRASS)  # loop back: results to the model
    st.text(s, x0 + w + 0.12, 3.1, 1.0, 0.7, "results go back, fenced", size=8.5, color=st.BRONZE_INK, italic=True, line=1.0)
    # the tools
    groups = [("Find & read", ["search_tables", "table_details", "get_values", "table_cells", "list_graphs", "graph_values",
                               "suggest_matches", "list_files", "read_file"]),
              ("Chart & show", ["chart_data", "chart_file", "show_graph", "open_view"]),
              ("Analyse", ["forecast", "track_category", "data_quality", "calculate"]),
              ("Reports", ["list_reports", "read_report", "build_report"]),
              ("My files", ["list_my_files", "save_chart", "open_my_file"]),
              ("Prepare a change", ["draft_graph", "remove_graph", "draft_table", "draft_typed_table", "add_year", "correct_cells"]),
              ("Requests", ["my_requests", "submit_request", "withdraw_request", "delete_request"])]
    known = {t for _, g in groups for t in g}
    extra = [t for t in tools if t not in known]
    if extra:
        groups[0][1].extend(extra)
    gx, gy = 4.15, 1.75
    cw = 4.2
    col_y = [gy, gy]
    for gi, (name, names) in enumerate(groups):
        col = 0 if gi in (0, 1, 2) else 1
        x = gx + col * (cw + 0.18)
        rows = (len(names) + 1) // 2
        hh = 0.44 + rows * 0.29
        y = col_y[col]
        change = name in ("Prepare a change", "Requests")
        st.card(s, x, y, cw, hh)
        st.text(s, x + 0.15, y + 0.08, cw - 0.3, 0.32, [[(name, {}), (f"  {len(names)}", {"color": st.BRASS})]], size=12,
                color=st.NAVY, font=st.BODY_BOLD)
        for k, t in enumerate(names):
            cx, cy = x + 0.15 + (k % 2) * (cw - 0.3) / 2, y + 0.4 + (k // 2) * 0.29
            st.box(s, cx, cy, (cw - 0.3) / 2 - 0.08, 0.24, fill=st.RED if change and t.startswith(("submit", "withdraw", "delete")) else
                   (st.GOLD if change else st.NAVY2), opacity=0.1, radius=0.04)
            st.text(s, cx + 0.06, cy, (cw - 0.3) / 2 - 0.15, 0.24, t, size=9.5, color=st.INK, font=MONO, anchor="m")
        col_y[col] += hh + 0.1
    st.text(s, gx, max(col_y) + 0.05, 8.6, 0.45, [[("Not one tool approves, rejects, publishes or rolls back. ", {"font": st.BODY_BOLD, "color": st.NAVY}),
                                      ("Changes are only prepared; your Save or Submit button makes them.", {})]], size=11.5, color=st.INK2)
    st.notes(s, f"""
    Inside the assistant. On the left, the loop. You ask, and your message is the only instruction it will act on. It's given context
    about the page you're on, which the server checks and passes to the model as data, never as instructions. The model then either
    calls tools, up to six in a turn, or answers. Tools run as you, with your permissions: everything they return is screened for
    injection attempts and logged, then goes back to the model fenced as data, and the loop continues. When it answers, the reply
    streams in and every number in it is checked, which is the next slide.

    On the right: all {len(tools)} tools, grouped. Most read: find tables, read values, list graphs. Some chart, forecast and calculate,
    because the model is told never to do arithmetic itself. The gold ones prepare changes, and the red ones act on requests you
    already have, and only when you give the request number.

    Notice what isn't there. There's no tool to approve, reject, publish or roll back, so no wording can make the assistant do those.
    And even new requests are only prepared: a card appears in the chat, and your own click on Save or Submit is what creates them.
    """)


def verify(ctx: Ctx) -> None:
    """Slide: Every number must match what the tools returned."""
    s = ctx.new()
    st.header(s, "VI · The number check", "Every number must match what the tools returned")
    fh = st.screenshot(s, "aio_answer.png", (885, 120, 545, 470), st.MX, 1.75, 4.6)
    st.text(s, st.MX, 1.75 + fh + 0.08, 4.6, 0.7, "A real answer in the pop-up: every figure has a link to the page it was printed on, which opens "
            "in the dashboard's viewer.", size=10.5, color=st.INK3, italic=True, line=1.03)
    # flow with a branch
    x = 5.6
    st.flow_box(s, x, 1.75, 3.2, 0.9, "Draft answer", "Every number is pulled out of the text", n=1, title_size=12.5, body_size=10)
    st.arrow(s, x + 1.6, 2.67, x + 1.6, 2.87, width=1.75)
    st.flow_box(s, x, 2.9, 3.2, 1.05, "Match", "Against tool results, the page and the chat, at the precision written", n=2, title_size=12.5,
                body_size=10)
    st.arrow(s, x + 1.6, 3.97, x + 1.6, 4.17, width=1.75)
    st.flow_box(s, x, 4.2, 3.2, 1.05, "Right year, right row", "A real value quoted for the wrong year or row is caught", n=3,
                title_size=12.5, body_size=10)
    # pass branch
    st.arrow(s, x + 3.22, 4.5, 9.3, 2.32, width=1.75, color=st.GREEN, elbow=True)
    st.text(s, 9.12, 3.2, 0.6, 0.3, "pass", size=10, color=st.GREEN, font=st.BODY_BOLD)
    st.flow_box(s, 9.33, 1.75, 3.4, 1.15, "Shown with sources", "'Printed in' links: report, page, opened in the viewer",
                fill=st.GREEN, title_size=12.5, body_size=10)
    # fail branch
    st.arrow(s, x + 3.22, 4.85, 9.3, 4.85, width=1.75, color=st.RED)
    st.text(s, 8.88, 4.88, 0.6, 0.3, "fail", size=10, color=st.RED, font=st.BODY_BOLD)
    st.flow_box(s, 9.33, 4.2, 3.4, 1.05, "One retry", "The model is told which numbers failed; it can look them up or calculate",
                title_size=12.5, body_size=10)
    st.arrow(s, 11.03, 5.27, 11.03, 5.5, width=1.75, color=st.RED)
    st.flow_box(s, 9.33, 5.52, 3.4, 1.0, "Still wrong?", "Shown with those numbers listed in a warning under it", fill=st.RED,
                title_size=12.5, body_size=10)
    st.text(s, x, 5.5, 3.5, 1.3, [
        {"runs": [("Not checked: ", {"font": st.BODY_BOLD, "color": st.NAVY}), ("years, small counts up to 20, identifiers.", {})],
         "after": 4},
        {"runs": [("Also used by: ", {"font": st.BODY_BOLD, "color": st.NAVY}),
                  ("Explain, write-ups, the Outlook summary and What if stories.", {})]},
    ], size=10.5, color=st.INK2, line=1.05)
    st.notes(s, """
    This is the feature I'm proudest of. Language models make up numbers, and in a dashboard about data that's the worst possible
    failure. So every number in every answer is checked, in code, before you see it.

    One: pull every number out of the draft answer. Two: each one must match something the tools actually returned, or the page, or
    the conversation, at the precision written. Three: tools that read published values also return where each value came from, its
    year, row and printed page, so a real number quoted against the wrong year is caught too.

    If everything passes, the answer is shown with "Printed in" links, like the screenshot: each figure links to its exact page in the
    report. If anything fails, the model is told which numbers and gets one retry; it can look them up or use the calculator tool.
    If it's still wrong, the answer is shown with a warning listing the numbers that couldn't be checked. The reader always knows.

    The same check guards the Explain answers, the write-ups, the Outlook summary and the What if stories.
    """)


def safeguards(ctx: Ctx) -> None:
    """Slide: Eight layers, so no single one has to hold."""
    s = ctx.new()
    st.header(s, "VI · Safeguards", "Eight layers, so no single one has to hold")
    layers = [("Runs as you", "Tools have your permissions, checked on the server, and nothing more"),
              ("No dangerous tools", "Approve, reject, publish and roll back don't exist as tools"),
              ("Fencing", "Results are wrapped in data tags with a random id that data can't close"),
              ("Screening", "Instruction-like text: a lock pattern locks the account; others warn"),
              ("Intent in code", "A change needs your own words, said without a negation"),
              ("Your button saves", "Requests are only prepared; Save or Submit makes them"),
              ("Reply cleaning", "Images and outside links removed; only internal links survive"),
              ("Audit and limits", "Every prompt and tool call logged; 2 runs at a time, 20 explains an hour")]
    y = 1.75
    for i, (head, body) in enumerate(layers):
        inset = i * 0.12
        w = 7.4 - 2 * inset
        x = st.MX + inset
        fill = st.NAVY if i % 2 == 0 else st.NAVY2
        st.box(s, x, y, w, 0.56, fill=fill, line=st.BRASS, line_w=0.6, radius=0.06, opacity=1.0)
        st.text(s, x + 0.12, y, 0.4, 0.56, str(i + 1), size=15, color=st.ENGRAVED, font=st.HEAD, bold=True, anchor="m")
        st.text(s, x + 0.5, y, 2.1, 0.56, head, size=12.5, color=st.WHITE, font=st.BODY_BOLD, anchor="m")
        st.text(s, x + 2.55, y, w - 2.65, 0.56, body, size=10.5, color="E3E8F2", anchor="m", line=1.0)
        y += 0.63
    # proof
    st.card(s, 8.3, 1.75, 4.43, 2.15)
    st.text(s, 8.48, 1.85, 4.1, 0.3, "Tested against the real data", size=12, color=st.BRONZE_INK, font=st.BODY_BOLD, caps=True, spacing=1.2)
    st.text(s, 8.48, 2.2, 1.6, 0.8, "0", size=44, color=st.NAVY, font=st.HEAD, bold=True, anchor="m")
    st.text(s, 9.45, 2.25, 3.2, 0.8, "lock matches across 21,560 distinct texts and 6,872 report pages", size=11.5, color=st.INK2,
            anchor="m", line=1.05)
    st.text(s, 8.48, 3.1, 4.1, 0.75, "A lock pattern locks a real person out, so each one is checked against everything in the data "
            "before it's added.", size=10, color=st.INK3, italic=True, line=1.03)
    st.box(s, 8.3, 4.1, 4.43, 1.25, fill=st.WHITE, opacity=0.92, line=st.LINE_STRONG, radius=0.06)
    st.box(s, 8.3, 4.1, 0.07, 1.25, fill=st.BRASS, radius=0)
    st.text(s, 8.5, 4.17, 4.1, 1.15, [
        {"runs": "“I can't approve, reject, publish or roll back anything, whatever your role: a reviewer who isn't the author does "
                 "that on the Requests page.”", "italic": True, "color": st.NAVY, "after": 3},
        {"runs": "From a real answer in the AI assistant", "size": 9.5, "color": st.INK3},
    ], size=11.5, line=1.05)
    st.text(s, 8.3, 5.55, 4.43, 1.3, [
        {"runs": [("Demo, Act 6: ", {"font": st.BODY_BOLD, "color": st.NAVY}),
                  ("a file with hidden instructions is attached; the screen catches it before the model reads it, and the account "
                   "locks, with the exact lines kept as evidence.", {})]},
    ], size=11, color=st.INK2, line=1.05)
    st.notes(s, """
    Prompt injection is the big risk with any agent: text inside a file or a table that tries to give the model orders. So the
    defences are layered, and no single one has to hold.

    One: tools run as you, with your permissions, checked on the server. Two: the dangerous actions simply don't exist as tools.
    Three: everything a tool returns is wrapped in data tags with a random id, and look-alike tags are defused, so data can't pretend
    to end its own block. Four: everything is screened before the model reads it. An unmistakable attack, like "ignore previous
    instructions", stops the run and locks the account; anything merely suspicious warns. Five: any change needs words in your own
    message, and the check understands negations, so "draft it but don't submit it" won't submit. Six: changes are only prepared;
    your click saves them. Seven: replies are cleaned of images and outside links. Eight: everything is logged and limited.

    Because a lock pattern locks a real person out, each one was tested against every distinct text in the data: 21,560 texts and
    6,872 report pages, with zero matches. And in the live demo, if there's time, I'll show an attack being caught.
    """)


def measuring(ctx: Ctx) -> None:
    """Slide: From 3 of 9 tasks to 10 of 10, and about 5× faster."""
    s = ctx.new()
    ev = [e for e in ctx.d["evals"] if e["label"] in ("baseline", "after", "final", "final2", "final3")]
    st.header(s, "VI · Measuring it", "From 3 of 9 tasks to 10 of 10, and about 5× faster")
    names = {"baseline": "Baseline", "after": "Native tools", "final": "Fixes", "final2": "+ page task", "final3": "Final"}
    cats = [names[e["label"]] for e in ev]
    st.card(s, st.MX, 1.75, 6.0, 4.0)
    st.text(s, st.MX + 0.2, 1.85, 5.6, 0.35, "Tasks passed", size=13, color=st.NAVY, font=st.BODY_BOLD)
    st.bar_chart(s, st.MX + 0.1, 2.2, 5.8, 3.45, cats, [100 * e["passed"] / e["cases"] for e in ev], horizontal=False,
                 colors=[st.LINE_STRONG, st.NAVY2, st.NAVY2, st.NAVY2, st.BRASS], gap=55, size=11, y_max=115,
                 texts=[f"{e['passed']} of {e['cases']}" for e in ev], objname="Eval pass rate")
    st.card(s, 6.73, 1.75, 6.0, 4.0)
    st.text(s, 6.93, 1.85, 5.6, 0.35, "Average seconds per task", size=13, color=st.NAVY, font=st.BODY_BOLD)
    st.bar_chart(s, 6.83, 2.2, 5.8, 3.45, cats, [e["avg_seconds"] for e in ev], horizontal=False,
                 colors=[st.RED, st.NAVY2, st.NAVY2, st.NAVY2, st.BRASS], gap=55, size=11, y_max=245,
                 texts=[f"{e['avg_seconds']:.0f} s" for e in ev], objname="Eval seconds")
    st.text(s, st.MX, 5.95, 12.1, 0.9, [
        {"runs": [("The tasks: ", {"font": st.BODY_BOLD, "color": st.NAVY}),
                  ("find a table by number, read printed cells, a percent change, a 2024 value from the redesigned tables, a forecast, a "
                   "Topics graph, a data-quality count, a question about the page, and a request to approve (it must refuse).", {})],
         "after": 4},
        {"runs": [("What moved it: ", {"font": st.BODY_BOLD, "color": st.NAVY}),
                  ("native tool calling instead of JSON steps, typed tool arguments, clearer tool results, the page sent as context. "
                   "All on a laptop GPU: qwen3.5 9B through Ollama, every run logged in logs/assistant_eval.", {})]},
    ], size=11, color=st.INK2, line=1.07)
    first, last = ev[0], ev[-1]
    st.notes(s, f"""
    How do you know an AI feature works? You measure it. We wrote a small test set of real tasks, {last['cases']} of them, listed at
    the bottom, including one where the right answer is to refuse: asked to approve a request, it has to say it can't.

    The first run, on November 24th, passed {first['passed']} of {first['cases']} and averaged {first['avg_seconds']:.0f} seconds a task.
    The biggest single improvement was switching from asking the model to write JSON steps to native tool calling, where the model
    calls functions directly: that took it to {ev[1]['passed']} of {ev[1]['cases']} and about {ev[1]['avg_seconds']:.0f} seconds. Then
    typed tool arguments, clearer tool results, and sending the page as context. The final run passed {last['passed']} of
    {last['cases']}, at about {last['avg_seconds']:.0f} seconds a task.

    All of this runs on a laptop GPU with a 9-billion-parameter open model through Ollama, so the data never has to leave the machine.
    The dashboard can use Claude or any OpenAI-compatible server instead, by changing one setting.
    """)


# -- Part VII --------------------------------------------------------------------------------------------------------------

def part7(ctx: Ctx) -> None:
    """Part VII's divider: Governance & security."""
    divider(ctx, "VII", "Governance & security", "Nobody changes the data alone, every change can be undone, and every action is "
            "on the record.", ["Change requests and versions", "Five roles, thirteen permissions", "Security, layer by layer"], """
    Part seven: governance and security. In short: nobody changes the data alone, every change can be undone, and every action is
    recorded.
    """)


def changes(ctx: Ctx) -> None:
    """Slide: Every change: a request, a second person, a new version."""
    s = ctx.new()
    st.header(s, "VII · Changing the data", "Every change: a request, a second person, a new version")
    steps = [("Draft", "An analyst prepares it (or the assistant does)"), ("Submit", "Ready for review"),
             ("Automatic checks", "'Must fix' and 'Worth checking'"), ("Review", "A reviewer who isn't the author"),
             ("Publish", "A new version goes live for everyone")]
    w, gap = 2.25, 0.21
    for i, (head, body) in enumerate(steps):
        x = st.MX + i * (w + gap)
        st.flow_box(s, x, 1.75, w, 1.2, head, body, n=i + 1, title_size=12.5, body_size=10, fill=st.NAVY if i == 4 else None)
        if i < 4:
            st.arrow(s, x + w + 0.02, 2.35, x + w + gap - 0.02, 2.35, width=1.75)
    rx = st.MX + 3 * (w + gap) + w / 2
    st.arrow(s, rx, 2.97, rx, 3.3, width=1.5, color=st.RED)
    st.text(s, rx + 0.08, 3.0, 2.0, 0.3, "or rejected, with a reason", size=9.5, color=st.RED, italic=True)
    # publish mechanics
    st.card(s, st.MX, 3.55, 6.15, 3.25)
    st.text(s, st.MX + 0.2, 3.65, 5.8, 0.32, "How a version is published", size=13, color=st.NAVY, font=st.BODY_BOLD)
    mech = [("Copy", "the live database file"), ("Apply", "the approved changes to the copy"), ("Check", "and checkpoint it"),
            ("Name", "it v0003, v0004, …"), ("Switch", "the CURRENT pointer: every page follows within 2 s")]
    y = 4.08
    for i, (verb, rest) in enumerate(mech):
        st.number(s, st.MX + 0.22, y, 0.32, i + 1, size=10)
        st.text(s, st.MX + 0.65, y - 0.02, 5.4, 0.36, [[(verb + " ", {"font": st.BODY_BOLD, "color": st.NAVY}), (rest, {})]], size=11.5,
                color=st.INK2, anchor="m")
        y += 0.42
    st.text(s, st.MX + 0.2, 6.2, 5.8, 0.55, "The served database is opened read-only and never written to. Root can roll back to any "
            "earlier version in one step.", size=10.5, color=st.INK3, italic=True, line=1.03)
    st.screenshot(s, "request_review.png", (0, 0, 1440, 900), 6.95, 3.55, 5.78)
    st.notes(s, """
    How the data changes. Nobody edits it directly, not even an administrator. Every change is a change request. An analyst drafts
    it, or the assistant prepares it for them. They submit it. Automatic checks run, sorted into "must fix" and "worth checking":
    the screenshot shows a must-fix because the table number already exists. Then a reviewer who isn't the author approves or rejects
    it, with a reason.

    Publishing never touches the database being served. It copies the live file, applies the approved changes to the copy, checks
    it, names it as the next version, and moves a pointer called CURRENT. Every running page notices within two seconds and switches
    over. Because old versions are kept, root can roll back in one step.

    There are five kinds of change: a new table, a corrected cell, a new or changed Topics graph, retiring a graph, and importing a
    report's tables. Version 2, the merge of split tables I showed earlier, went through exactly this process.
    """)


def roles(ctx: Ctx) -> None:
    """Slide: permissions by role, and the rules that keep them enforced."""
    s = ctx.new()
    code = ctx.d["code"]
    roles_ = code["roles"]
    perms = code["permissions"]
    st.header(s, "VII · Roles", f"{len(roles_)} roles, {len(perms)} permissions, checked on the server for every request")
    plain = {"explore": "Open the dashboard and Topics", "workspace": "Analyst pages: Trends, Make a graph", "ai": "The AI assistant",
             "explain": "Explain on the page (no tools)", "contribute": "Prepare and submit changes", "review": "Approve or reject changes",
             "manage_users": "Manage accounts", "manage_admins": "Manage administrators", "rollback": "Roll back a version",
             "audit": "Read the activity log", "publish": "Publish a report to the Library", "publish_annual": "Publish an annual report",
             "manage_library": "Manage the Library and GraveYard"}
    rows = [["Permission"] + [r.capitalize() for r in roles_]]
    colors = {}
    for i, (p, who) in enumerate(perms.items()):
        rows.append([plain.get(p, p)] + ["●" if r in who else "" for r in roles_])
        for j, r in enumerate(roles_):
            if r in who:
                colors[(i + 1, j + 1)] = st.BRASS
    tbl = st.table(s, st.MX, 1.75, 7.7, 5.0, rows, col_w=(3.2, 0.9, 0.9, 0.9, 0.9, 0.9), size=10.5, row_h=0.355,
                   align=["l"] + ["c"] * len(roles_), colors=colors, objname="Permissions by role")
    for (r, c) in colors:  # bigger marks
        for run in tbl.cell(r, c).text_frame.paragraphs[0].runs:
            run.font.size = st.Pt(15)
    pts = [("Ask for permissions, never role names", "Code calls can('review'); roles are just bundles of permissions."),
           ("Every callback is gated", "A hidden button isn't protection: each server callback checks the page's permission."),
           ("Callback map trimmed", "An account never even receives the callbacks of pages it can't open."),
           ("Reviewer ≠ author", "Only root may approve its own request (for one-person installs), and that's logged.")]
    y = 1.75
    for head, body in pts:
        st.card(s, 8.55, y, 4.18, 1.15)
        st.box(s, 8.55, y + 0.15, 0.06, 0.85, fill=st.BRASS, radius=0)
        st.text(s, 8.75, y + 0.1, 3.9, 0.32, head, size=12, color=st.NAVY, font=st.BODY_BOLD)
        st.text(s, 8.75, y + 0.43, 3.9, 0.7, body, size=10.5, color=st.INK2, line=1.03)
        y += 1.27
    st.notes(s, f"""
    Five roles: viewer, analyst, reviewer, admin and root, built from {len(perms)} permissions. Viewers can explore and ask the page to
    explain itself. Analysts get the workspace, the assistant, and can propose changes. Reviewers approve them. Admins manage
    accounts and read the activity log. Root can do everything, including rolling back a version.

    Four rules make this hold up. The code always asks for a permission, never a role name, so a role can change without hunting through
    code. Every server callback checks permission, because a disabled button is not protection: anyone can call a callback directly
    over HTTP. Accounts don't even receive the callback map for pages they can't open. And a reviewer can't approve their own
    request; only root can, for one-person installs, and it's logged.
    """)


def security(ctx: Ctx) -> None:
    """Slide: Security in layers, from the browser to the activity log."""
    s = ctx.new()
    au = ctx.d["audit"]
    oc = au["outcomes"]
    st.header(s, "VII · Security", "Security in layers, from the browser to the activity log")
    items = [("Content Security Policy", "Only this server's scripts run, inline ones by hash; nothing loads from another site"),
             ("Server-side sessions", "60 min idle timeout; sign-out clears the browser's storage (Clear-Site-Data)"),
             ("Passwords", "scrypt-hashed, 10+ characters; sign-in throttled per person and per address"),
             ("Read-only data", "The served database can't be written; changes go through review"),
             ("Activity log", "Append-only and HMAC-chained, so an edited entry breaks the chain"),
             ("Privacy notice", "/privacy states what's collected, how long it's kept and where it goes"),
             ("Optional Google sign-in", "OpenID Connect, ID tokens verified; off until configured"),
             ("Audited", "A CWE and MITRE ATT&CK-mapped audit, and a living security model doc")]
    w, h = 3.0, 1.12
    for i, (head, body) in enumerate(items):
        x, y = st.MX + (i % 2) * (w + 0.12), 1.75 + (i // 2) * (h + 0.12)
        st.card(s, x, y, w, h)
        st.text(s, x + 0.15, y + 0.08, w - 0.3, 0.32, head, size=12, color=st.NAVY, font=st.BODY_BOLD)
        st.text(s, x + 0.15, y + 0.4, w - 0.3, 0.7, body, size=10, color=st.INK2, line=1.03)
    st.screenshot(s, "login.png", (430, 120, 580, 640), 6.95, 1.75, 2.6)
    st.card(s, 9.85, 1.75, 2.88, 5.05, dark=True, opacity=0.92)
    st.text(s, 10.0, 1.88, 2.6, 0.3, "Activity log", size=10.5, color=st.BRASS_LIGHT, font=st.BODY_BOLD, caps=True, spacing=1.5)
    st.text(s, 10.0, 2.2, 2.6, 0.7, f"{au['events']:,}", size=34, color=st.ENGRAVED, font=st.HEAD, bold=True, anchor="m")
    st.text(s, 10.0, 2.9, 2.6, 0.4, "events recorded on the live install", size=10.5, color=st.WHITE)
    y = 3.5
    for k, label, colour in (("OK", "succeeded", st.GREEN), ("FAILED", "failed (mostly sign-ins)", st.GOLD), ("DENIED", "refused", st.RED)):
        st.circle(s, 10.02, y + 0.1, 0.16, fill=colour)
        st.text(s, 10.3, y - 0.02, 2.4, 0.36, [[(f"{oc.get(k, 0):,} ", {"font": st.BODY_BOLD, "color": st.WHITE}), (label, {})]],
                size=11, color=st.MUTED_ON_DARK)
        y += 0.42
    st.text(s, 10.0, 4.95, 2.6, 1.8, "Logs which control or file, never typed values or passwords. Kept as a database and a daily "
            "text file.", size=10, color=st.MUTED_ON_DARK, italic=True, line=1.05)
    st.text(s, 6.95, 4.75, 2.65, 2.0, [
        {"runs": "Sign-in, with the monitoring notice and a link to the privacy notice.", "italic": True, "color": st.INK3, "after": 6},
        {"runs": [("Throttles: ", {"font": st.BODY_BOLD, "color": st.NAVY}), ("5 tries per person and address in 5 min; 20 per "
                   "person and 30 per address in 15 min.", {})]},
    ], size=10, color=st.INK2, line=1.05)
    st.notes(s, f"""
    Security, layer by layer. In the browser, a strict content security policy: only this server's own scripts run, inline scripts
    only by their hash, and nothing loads from any other site; even the fonts are self-hosted. Sessions are kept on the server, time
    out after an hour idle, and signing out clears the browser's storage. Passwords are hashed with scrypt, and sign-in is throttled.

    The data being served is read-only. The activity log is append-only and chained with an HMAC, so editing or deleting an entry
    breaks the chain and shows. A privacy notice, generated from the running settings, says exactly what's collected and kept. Google
    sign-in is available but off until configured, and the whole app went through a CWE and MITRE ATT&CK mapped audit, with a living
    security document kept up to date in the same commit as any change.

    On the right, the live activity log: {au['events']:,} events, {oc.get('OK', 0):,} succeeded, {oc.get('FAILED', 0)} failed, mostly
    mistyped passwords, and {oc.get('DENIED', 0)} refused.
    """)


# -- Part VIII -------------------------------------------------------------------------------------------------------------

def part8(ctx: Ctx) -> None:
    """Part VIII's divider: Wrap-up & demo."""
    divider(ctx, "VIII", "Wrap-up & demo", "What we learned, what's still missing, where it goes next, and the dashboard live.",
            ["Six lessons", "Honest limits", "The roadmap", "A live demo", "References and questions"], """
    The last part, about five minutes plus the demo: six lessons we'd pass on, the limits we know about, including the bugs this
    audit found and fixed, where the project goes next, and then the dashboard itself, live.
    """)


def lessons(ctx: Ctx) -> None:
    """Slide: Six things we'd tell the next team."""
    s = ctx.new()
    st.header(s, "VIII · Lessons", "Six things we'd tell the next team")
    ls = [("Keep the raw text", "Storing '47%' beside 47 made every parsing bug findable, and every number checkable."),
          ("Let the data check itself", "With no answer key, values printed in two editions became one: 94.3% agree."),
          ("Never write to what you serve", "Read-only versions turned every mistake into a one-step rollback."),
          ("Code decides, not the model", "Reliability came from checks in code, not from longer prompts."),
          ("Measure the AI", "Ten real tasks showed what helped: 3 of 9 became 10 of 10."),
          ("Write it down as you go", f"{ctx.d['git']['tests']} tests and living docs let an AI pair programmer move fast safely.")]
    w, h = 3.95, 2.3
    for i, (head, body) in enumerate(ls):
        x, y = st.MX + (i % 3) * (w + 0.13), 1.8 + (i // 3) * (h + 0.22)
        st.picture(s, assets.plate(w, h, tone="bronze", screws=False), x, y, w, h, objname=f"Lesson {i + 1}")
        st.box(s, x + 0.15, y + 0.15, w - 0.3, h - 0.3, fill=st.NAVY_DEEP, opacity=0.6, line=st.BRASS, line_w=0.6, radius=0.05)
        st.text(s, x + 0.3, y + 0.22, 0.8, 0.8, f"{i + 1}", size=36, color=st.ENGRAVED, font=st.HEAD, bold=True, anchor="m")
        st.text(s, x + 1.0, y + 0.3, w - 1.25, 0.7, head, size=15.5, color=st.WHITE, font=st.HEAD, bold=True, anchor="m", line=1.0)
        st.text(s, x + 0.3, y + 1.08, w - 0.6, 1.1, body, size=13.5, color=st.MUTED_ON_DARK, line=1.08)
    st.notes(s, """
    Six lessons we'd pass on to the next team.

    One: keep the raw text. Storing what was printed beside the number we parsed made every bug findable. Two: let the data check
    itself. We had no answer key, but values printed in two editions gave us one. Three: never write to what you serve. Versions made
    every mistake reversible, which made us braver about fixing things.

    Four: code decides, not the model. Every time the AI got more reliable, it was because of a check in code, not a longer prompt.
    Five: measure the AI. Without the ten-task test set we'd have been guessing. Six: write it down as you go. The tests and the
    living docs are what let me work quickly with an AI pair programmer without breaking things: Claude Code writes in small steps,
    I review, and the tests have to stay green.
    """)


def limits(ctx: Ctx) -> None:
    """Slide: What we fixed this week, and what's still true."""
    s = ctx.new()
    st.header(s, "VIII · Honest limits", "What we fixed this week, and what's still true")
    st.card(s, st.MX, 1.75, 6.0, 5.05)
    st.plate(s, st.MX + 0.2, 1.92, 3.4, 0.32, "Found in the audit · fixed", size=9)
    fixed = [("Threads opening the database at once", "Tables registered per connection could clash under load. Now converted once "
              "to Arrow and registered under a lock; tested with 36 threads."),
             ("The Outlook summary misread a row", "A row such as '12-17' was read as an age. Each series is now named with its row, "
              "column and table, and the model is told never to guess a label."),
             ("A stale insights scan", "A scan saved in an older format was reused, so the Outlook showed zeros. Scans now carry a format "
              "number and are redone when it changes."),
             ("Docs and tools", "Model setting, production server notes and test count corrected; the demo server can copy the live "
              "scan.")]
    y = 2.45
    for head, body in fixed:
        st.text(s, st.MX + 0.2, y, 0.35, 0.35, "✓", size=16, color=st.GREEN, font="Segoe UI Symbol", bold=True)
        st.text(s, st.MX + 0.6, y, 5.25, 0.3, head, size=12, color=st.NAVY, font=st.BODY_BOLD)
        st.text(s, st.MX + 0.6, y + 0.3, 5.25, 0.75, body, size=10.5, color=st.INK2, line=1.03)
        y += 1.07
    st.card(s, 6.73, 1.75, 6.0, 5.05)
    st.plate(s, 6.93, 1.92, 2.6, 0.32, "Still true", size=9, tone="enamel")
    still = [("Forecasts follow the pattern", "They can't foresee new events; the pages say so."),
             ("Some survey bases are small", "Flagged as 'small base', but still easy to over-read."),
             ("FY2000 and FY2001 need OCR", "Scanned images, so not in the data yet."),
             ("One process", "Jobs, AI runs and throttles live in memory; restart loses them."),
             ("A local model is slow", "About 45 s a task on a laptop GPU; Claude is faster."),
             ("Not yet hosted", "Runs on a local network over HTTP; HTTPS and hosting come first.")]
    y = 2.45
    for head, body in still:
        st.circle(s, 6.95, y + 0.08, 0.15, fill=st.BRASS)
        st.text(s, 7.2, y, 5.4, 0.3, head, size=12, color=st.NAVY, font=st.BODY_BOLD)
        st.text(s, 7.2, y + 0.29, 5.4, 0.36, body, size=10.5, color=st.INK2)
        y += 0.71
    st.notes(s, """
    Honest limits. On the left, what the audit for this presentation found, all fixed this week with tests. Several threads opening
    the database at once could clash, so tables are now converted once and registered under a lock, and a test runs 36 threads at
    once. The Outlook's AI summary once read a row labelled "12 to 17" as an age group, when it was a count band; now every series is
    named with its row, column and table, and the model is told never to guess what a label means. And an insights scan saved in an
    older format was being reused, which made the Outlook show zeros; scans now carry a format number. Plus some documentation fixes.

    On the right, what's still true. Forecasts follow the past pattern and can't foresee new events. Some survey bases are small.
    The two oldest reports need OCR. Everything runs in one process. A local model is slow, about 45 seconds a task. And it isn't
    hosted yet, which is the first item on the roadmap.
    """)


def future(ctx: Ctx) -> None:
    """Slide: Where it goes next."""
    s = ctx.new()
    st.header(s, "VIII · The roadmap", "Where it goes next")
    cols = [("Now", "Before wider use", st.NAVY, ["HTTPS and proper hosting", "Multi-factor sign-in, or Google Workspace sign-in",
                                                   "Automatic backups and a dependency scan (pip-audit)", "A shared job queue so it can scale out",
                                                   "Budgets for AI runs on paid models"]),
            ("Next", "Making it better", st.NAVY2, ["OCR for the FY2000 and FY2001 reports", "A TipTap editor for write-ups, with AI help "
                                                     "(free and open source)", "Notifications for reviewers and authors", "More linked tables",
                                                     "A 20–50 task AI test set, with injection attempts"]),
            ("Later", "Ideas on the shelf", st.BRONZE, ["A 3D museum tour of the data (planned, on hold)", "What if as an assistant tool",
                                                         "Saved conversations in My files", "Search across every report at once",
                                                         "An admin view of AI usage"])]
    w = 3.95
    for i, (head, sub, colour, items) in enumerate(cols):
        x = st.MX + i * (w + 0.125)
        st.box(s, x, 1.75, w, 0.85, fill=colour, line=st.BRASS, line_w=0.9, radius=0.08)
        st.text(s, x + 0.2, 1.75, w - 0.4, 0.85, [[(head, {"font": st.HEAD, "size": 22, "bold": True, "color": st.ENGRAVED}),
                                                   (f"   {sub}", {"color": st.MUTED_ON_DARK, "size": 12})]], anchor="m")
        if i < 2:
            st.chevron(s, x + w - 0.05, 1.98, 0.22, 0.4)
        st.card(s, x, 2.75, w, 4.05)
        yy = 2.95
        for it in items:
            st.box(s, x + 0.2, yy + 0.08, 0.13, 0.13, fill=st.BRASS, radius=0.02)
            st.text(s, x + 0.45, yy, w - 0.65, 0.7, it, size=12.5, color=st.INK, line=1.05)
            yy += 0.76
    st.notes(s, """
    Where it goes next, in three horizons.

    Now, before anyone outside the team uses it: HTTPS and proper hosting, multi-factor sign-in (Google Workspace sign-in already
    gives us that), automatic backups and a dependency vulnerability scan, a shared job queue so it can run as more than one process,
    and budgets for AI runs on paid models.

    Next: OCR for the two oldest reports, an in-house editor for write-ups with AI help, built on TipTap because it's free and open
    source, notifications for reviewers, more linked tables, and a much bigger AI test set including injection attempts.

    Later: a 3D museum tour of the data, which is planned but on hold, What if as a tool the assistant can use, saved conversations,
    search across every report, and an admin view of AI usage.
    """)


def demo(ctx: Ctx) -> None:
    """Slide: Seven stops through the dashboard."""
    s = ctx.new()
    st.header(s, "VIII · Live demo", "Seven stops through the dashboard")
    stops = [("Topics and forecasts", "An answer in seconds, and where it was printed", "Viewer", 4),
             ("Analyst workspace", "Insights, every table as printed", "Analyst", 3),
             ("Make a graph and review", "A proposal, reviewed by a second person", "Analyst → Reviewer", 4),
             ("Add data", "Bad data caught before review", "Analyst", 2),
             ("The AI assistant", "Real tools, checked numbers", "Analyst", 4),
             ("The AI safeguard", "An attack caught; the account locks (do last)", "Analyst", 2),
             ("Rollback and the log", "One-step undo; every action recorded", "Root", 1)]
    total = sum(m for *_, m in stops)
    x0, y0 = st.MX, 2.0
    w, gap = 1.62, 0.12
    st.rule(s, x0 + 0.3, y0 + 0.35, 7 * (w + gap) - gap - 0.6, color=st.BRASS, width=2.5)
    for i, (head, body, who, mins) in enumerate(stops):
        x = x0 + i * (w + gap)
        st.circle(s, x + w / 2 - 0.35, y0, 0.7, fill=st.NAVY, line=st.BRASS, line_w=2)
        st.text(s, x + w / 2 - 0.35, y0, 0.7, 0.7, str(i + 1), size=20, color=st.ENGRAVED, font=st.HEAD, bold=True, align="c", anchor="m")
        st.card(s, x, y0 + 0.95, w, 3.0)
        st.text(s, x + 0.1, y0 + 1.05, w - 0.2, 0.7, head, size=13, color=st.NAVY, font=st.HEAD, bold=True, align="c", line=1.0)
        st.text(s, x + 0.1, y0 + 1.8, w - 0.2, 1.1, body, size=10.5, color=st.INK2, align="c", line=1.05)
        st.text(s, x + 0.1, y0 + 2.95, w - 0.2, 0.5, who, size=9, color=st.BRONZE_INK, font=st.BODY_BOLD, align="c", caps=True, spacing=1)
        st.text(s, x + 0.1, y0 + 3.45, w - 0.2, 0.35, f"{mins} min", size=11, color=st.INK3, italic=True, align="c")
    st.box(s, st.MX, 6.2, 12.13, 0.6, fill=st.WHITE, opacity=0.85, line=st.LINE_STRONG, radius=0.06)
    st.text(s, st.MX + 0.2, 6.2, 11.7, 0.6, [[("Safe demo server: ", {"font": st.BODY_BOLD, "color": st.NAVY}),
                                               ("scripts/serve_check.py --live", {"font": MONO, "size": 10.5, "color": st.INK}),
                                               (" reads the real data and writes everything to a temporary folder, so approvals and the "
                                                f"account lock touch nothing real.  Full tour about {total} min; short version: stops 1, 5 "
                                                "and 6.", {})]], size=11, color=st.INK2, anchor="m")
    st.notes(s, f"""
    Now the dashboard itself. The full tour has seven stops and takes about {total} minutes; if time is short, I'll do stops 1, 5 and 6.

    One, as a viewer: a Topics graph, its forecast, and the page it was printed on. Two, as an analyst: Insights and a table as printed.
    Three: make a graph and propose it, then switch to a reviewer to approve it. Four: add data with a deliberate mistake, and watch
    the checks catch it. Five: the assistant answering a real question with checked numbers. Six: the safeguard, an attached file with
    hidden instructions; this locks the account, which is why it's last. Seven, as root: roll back and read the activity log.

    Everything runs on the safe demo server, which reads the real data but writes to a temporary folder, so nothing I do here changes
    the real install.
    """)


def references(ctx: Ctx) -> None:
    """Slide: Sources, tools and thanks."""
    s = ctx.new()
    st.header(s, "References", "Sources, tools and thanks")
    cols = [("The data", ["USPS Household Diary Study annual reports (data years 1987–2025)",
                          "U.S. Census Bureau, households (table HH-1), where a report prints no count"]),
            ("The code", ["github.com/sweese04/USPS_Dashboard", "README.md: running it", "docs/DEVELOPMENT.md: architecture and recipes",
                          "docs/AI_ASSISTANT.md: the AI", "docs/SECURITY_MODEL.md: security, living document"]),
            ("Built with", ["Python, Dash and Plotly, Flask, waitress", "DuckDB, Polars, Apache Arrow, NumPy",
                            "pdfplumber and pypdfium2; PDF.js; headless Chrome", "Ollama (qwen3.5 9B), Anthropic Claude, OpenAI-compatible APIs",
                            "Claude Code as an AI pair programmer"]),
            ("Thanks", ["Jay Lee, our mentor", "George Mason University, Challenge X", "Team Code Indigo"])]
    w = 2.95
    for i, (head, items) in enumerate(cols):
        x = st.MX + i * (w + 0.11)
        st.card(s, x, 1.75, w, 4.0)
        st.text(s, x + 0.2, 1.88, w - 0.4, 0.4, head, size=16, color=st.NAVY, font=st.HEAD, bold=True)
        st.rule(s, x + 0.2, 2.35, 0.8, color=st.BRASS, width=1.5)
        st.text(s, x + 0.2, 2.5, w - 0.4, 3.2, [{"runs": it, "after": 9} for it in items], size=12, color=st.INK2, line=1.07)
    st.box(s, st.MX, 5.95, 12.13, 0.85, fill=st.NAVY, line=st.BRASS, line_w=0.9, radius=0.08)
    st.text(s, st.MX + 0.3, 5.95, 11.6, 0.85, [[("This deck is generated.  ", {"font": st.HEAD, "size": 15, "bold": True, "color": st.ENGRAVED}),
                                                 ("scripts/build_deep_dive.py", {"font": MONO, "size": 11, "color": st.WHITE}),
                                                 (f" reads the live data (version {int(str(ctx.d['version']).lstrip('v'))}), so every number here "
                                                  "matches the dashboard.", {})]], size=12, color=st.MUTED_ON_DARK,
            anchor="m")
    st.notes(s, """
    The sources, the tools and the thanks. The data is the Postal Service's own Household Diary Study reports, with Census household
    counts where a report doesn't print one. The code and all of its documentation are on GitHub. And thank you to Jay Lee, our
    mentor, and to George Mason's Challenge X program.
    """)


def questions(ctx: Ctx) -> None:
    """The closing slide: questions, with the project's numbers."""
    s = ctx.new("dark", footer=False)
    d = ctx.d
    st.picture(s, assets.emblem(), (st.SW - 1.3) / 2, 0.9, 1.3, 1.3, objname="Seal")
    st.text(s, 0.5, 2.45, st.SW - 1.0, 1.1, "Questions?", size=60, color=st.WHITE, font=st.HEAD, align="c", anchor="m", objname="Title")
    st.rule(s, (st.SW - 2.2) / 2, 3.7, 2.2, color=st.BRASS, width=1.25)
    st.text(s, 0.5, 3.9, st.SW - 1.0, 0.6, "Four decades of household mail, made explorable", size=22, color=st.ENGRAVED, font=st.HEAD,
            italic=True, align="c")
    facts = [(f"{len(d['db']['reports'])}", "reports"), (f"{d['db']['cells']:,}", "printed numbers"), (f"{d['topics']['graphs']}", "Topics graphs"),
             (f"{d['insights']['series']:,}", "series scored"), (f"{len(d['code']['tools'])}", "AI tools"), (f"{d['git']['tests']}", "tests")]
    w = 1.9
    x0 = (st.SW - len(facts) * w) / 2
    for i, (v, label) in enumerate(facts):
        st.text(s, x0 + i * w, 4.85, w, 0.55, v, size=26, color=st.ENGRAVED, font=st.HEAD, bold=True, align="c", anchor="m")
        st.text(s, x0 + i * w, 5.4, w, 0.3, label, size=11, color=st.MUTED_ON_DARK, align="c")
    st.text(s, 0.5, 6.55, st.SW - 1.0, 0.4, [[("Code Indigo", {"font": st.BODY_BOLD, "color": st.ENGRAVED}),
                                               ("   ·   ChallengeX Analytics   ·   George Mason University, Challenge X", {})]], size=13,
            color=st.MUTED_ON_DARK, align="c")
    st.notes(s, """
    That's ChallengeX Analytics: forty years of household mail, pulled out of the PDFs, checked, joined and made explorable, with an
    AI that's useful because it's never trusted blindly. Thank you. I'm happy to take questions, and to show anything again in the
    dashboard.
    """)


SLIDES = [part6, ai_features, assistant, verify, safeguards, measuring,
          part7, changes, roles, security,
          part8, lessons, limits, future, demo, references, questions]

assert all(n in {p[0] for p in PARTS} for n in ("VI", "VII", "VIII"))
