"""Command hub: a HUD-style picker that replaces long dropdowns (also opened with Ctrl/Cmd+K).

Python owns the data; `assets/command_hub.js` owns the overlay. Each hub is a
trigger button plus three stores:

- `<hub_id>`          the committed value (a list for multi-select hubs), kept for the browser
                      session unless `persist=False`. Page callbacks read it as
                      `Input(hub_id, "data")` where they used a dropdown's value.
- `<hub_id>-catalog`  what the overlay shows, built with `catalog()`: categories for the
                      left panel and item cards for the right-hand grid.
- `<hub_id>-browse`   the category the user opened in the overlay. Only lazy hubs (one
                      category's items at a time) listen to it, to refill the catalog.

The overlay is a single element the script builds on <body>, shared by every hub and
kept outside Dash's React tree. Confirming a card writes the value with
`dash_clientside.set_props`, which fires the page's callbacks like a dropdown change.
"""
from __future__ import annotations

from typing import Any, Iterable, Optional

from dash import ClientsideFunction, Dash, Input, Output, State, dcc, html


def command_hub(
    hub_id: str,
    label: str,
    *,
    title: str,
    placeholder: str = "Search",
    nav_label: str = "Categories",
    shortcut: bool = False,
    persist: bool = True,
    value: Any = None,
    contents: Optional[dict] = None,
    class_name: str = "",
) -> html.Div:
    """Labelled trigger button and the hub's stores. `shortcut` shows the Ctrl+K hint (one hub per page).

    Hubs whose choices never change (the forecast formulas) pass `contents` and a
    starting `value` here instead of filling them from a callback.
    """
    keys = [html.Kbd("Ctrl", className="hub-key-mod"), html.Kbd("K")] if shortcut else [html.Span("Browse", className="hub-trigger-cta")]
    return html.Div(
        [
            html.Label(label, className="field-label", htmlFor=f"{hub_id}-trigger"),
            html.Button(
                [
                    html.Span("◈", className="hub-trigger-icon", **{"aria-hidden": "true"}),
                    html.Span(
                        [
                            html.Span("Loading…", id=f"{hub_id}-label", className="hub-trigger-title"),
                            html.Span(id=f"{hub_id}-meta", className="hub-trigger-meta"),
                        ],
                        className="hub-trigger-text",
                    ),
                    html.Span(keys, className="hub-trigger-keys"),
                ],
                id=f"{hub_id}-trigger",
                type="button",
                className="hub-trigger",
                **{
                    "data-hub": hub_id,
                    "data-hub-title": title,
                    "data-hub-placeholder": placeholder,
                    "data-hub-nav": nav_label,
                    "data-hub-shortcut": "true" if shortcut else "false",
                    "aria-haspopup": "dialog",
                },
            ),
            dcc.Store(id=hub_id, storage_type="session" if persist else "memory", data=value),
            dcc.Store(id=f"{hub_id}-catalog", data=contents),
            dcc.Store(id=f"{hub_id}-browse"),
        ],
        className=f"hub-field {class_name}".strip(),
    )


def catalog(
    categories: Iterable[dict], items: Iterable[dict], *, category: Optional[str] = None, lazy: bool = False, multi: bool = False
) -> dict:
    """The overlay's contents.

    `lazy` hubs hold only `category`'s items; picking another category writes
    `<hub_id>-browse` and the page's callback answers with that category's catalog.
    Other hubs hold every item, and the overlay adds an "All" category in front
    (with fewer than two categories the category list is hidden).
    `multi` hubs toggle cards on and off and commit a list of values.
    """
    return {"categories": list(categories), "items": list(items), "category": category, "lazy": lazy, "multi": multi}


def category(category_id: str, label: str, count: Optional[int] = None) -> dict:
    """One entry in the hub's left-hand category list."""
    return {"id": category_id, "label": label, "count": count}


def item(
    value: Any,
    title: str,
    *,
    category: Optional[str] = None,
    number: Optional[str] = None,
    page: Optional[int] = None,
    description: Optional[str] = None,
    badges: Iterable[Any] = (),
) -> dict:
    """One card. A badge is text, or `{"text": ..., "tone": "warn"}` to flag it."""
    return {
        "value": value, "title": title, "category": category, "number": number, "page": page,
        "description": description, "badges": [b for b in badges if b],
    }


def grouped(values: Iterable[str], other: str = "Other rows", badges: Optional[dict] = None, *, multi: bool = False) -> dict:
    """Catalog of 'Group › Row' keys: groups down the side, each row a card titled with just the row."""
    items, counts = [], {}
    for key in values:
        group, sep, row = key.partition(" › ")
        group, row = (group, row) if sep else (other, key)
        counts[group] = counts.get(group, 0) + 1
        items.append(item(key, row, category=group, badges=(badges or {}).get(key, ())))
    contents = catalog([category(g, g, n) for g, n in counts.items()], items, multi=multi)
    contents["other"] = other  # the fallback group isn't named in the trigger's summary
    return contents


def register(app: Dash, hub_id: str) -> None:
    """Keep the trigger's label in step with the value, in the browser (no server round trip)."""
    app.clientside_callback(
        ClientsideFunction("commandHub", "sync"),
        Output(f"{hub_id}-label", "children"),
        Output(f"{hub_id}-meta", "children"),
        Input(f"{hub_id}-catalog", "data"),
        Input(hub_id, "data"),
        State(hub_id, "id"),
    )
