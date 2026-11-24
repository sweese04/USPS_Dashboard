"""A table's cells read as rows × measures × years, so a whole table can be drawn at once (dashboard/table_graphs.py).

The extraction stores each cell with its row (group + label) and its column header (group + label + a printed year when
it recognised one). For about 830 tables the year was left inside the header text instead ("Pieces Per Household Per
Week | 1987 Financial:", "2011 Correspondence"), so those tables look like one column per year and every value gets
the report's own year. `split_column` reads the year back out of the header when reading, without changing the data:

    measure  what a column measures ("Pieces Per Household Per Week"); "Value" when the columns are only years
    year     the year the value describes (the printed year, else one read from the header, else the report's year)

`Shape` is one table (Table Explorer) or every printing of a title across reports (Compare Across Years, Future
Insights). Rows are matched across reports by their label, ignoring case, spacing and a trailing colon; the row group
only counts when a label appears more than once in one printing ("Other" under two groups), because reports filed the
same row under differently named groups ("Credit Card" under "Industry" in one year and "Financial" in another). Where
several reports printed the same row, measure and year, `newest` marks the value from the newest report, which is the
one drawn unless every printing is asked for. Pure Python over Polars; nothing here touches the database.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cached_property
from typing import Optional

import polars as pl

VALUE = "Value"                                      # the measure of a table whose columns are only years
YEAR_RE = re.compile(r"(?<!\d)(19[5-9]\d|20[0-4]\d)(?!\d)")
_HEADING_TAIL = re.compile(r"\s+[A-Za-z][^|:]*:\s*$")  # "1987 Financial:" -> "1987": a row-group heading caught in the header
_TOTAL = re.compile(r"^\s*(grand\s+)?total\b", re.I)
_PERCENT_NAME = re.compile(r"\b(percent|percentage|share)\b|%", re.I)
_COUNT_NAME = re.compile(r"\b(pieces|volume|number|millions?|billions?|dollars|average|per)\b", re.I)
SHARE_TOLERANCE = 3.0                                # rows "add up to 100" within this many points (printed values are rounded)


def split_column(group: Optional[str], label: Optional[str], period_year: Optional[int]) -> tuple[str, Optional[int]]:
    """(measure, year) of a column header; the year is None when the header names none (the report's year applies)."""
    if period_year is not None:
        return (group or "").strip() or VALUE, int(period_year)
    parts = [p.strip() for p in (label or "").split(" | ") if p.strip()]
    for i, part in enumerate(parts):
        core = _HEADING_TAIL.sub("", part).strip()
        years = YEAR_RE.findall(core)
        if len(years) != 1:
            continue
        year = years[0]
        if core.startswith(year):
            rest = core[len(year):].strip(" ,-–")
        elif core.endswith(year):
            rest = core[: -len(year)].strip(" ,-–")
        else:
            continue  # a year in the middle ("Share of 2010 Total") is part of the measure's name
        others = parts[:i] + parts[i + 1:] + ([rest] if rest else [])
        return " | ".join(others) or VALUE, int(year)
    name = (group or "").strip() or (label or "").strip() or VALUE
    return (name[:1].upper() + name[1:]) if name.startswith("column ") else name, None


def is_total(label: Optional[str]) -> bool:
    """Whether a row (or a measure) is a total ("Total", "Total Financial", "Grand total")."""
    return bool(label and _TOTAL.match(label))


@dataclass
class Shape:
    """One table, or every printing of a title, as rows × measures × years.

    `cells` has one row per printed value: report_id, fiscal_year, table_id, row (the `Group › Label` key), label,
    group (the row group used for grouping charts), measure, year, value, unit, total, from_report (the year is the
    report's, not printed), newest (the newest report's value for that row, measure and year).
    """
    title: str
    table_number: str
    units: str
    cells: pl.DataFrame
    rows: list[str] = field(default_factory=list)          # row keys in printed order (the newest report's first)
    names: dict[str, str] = field(default_factory=dict)    # row key -> a short, unique display name
    groups: dict[str, str] = field(default_factory=dict)   # row key -> its chart group ("" when the table has none)
    measures: list[str] = field(default_factory=list)      # in printed order

    @cached_property
    def data(self) -> pl.DataFrame:
        """The values drawn by default: the newest report's value for each row, measure and year."""
        return self.cells.filter(pl.col("newest"))

    @property
    def empty(self) -> bool:
        """Whether there's nothing to draw."""
        return self.cells.is_empty()

    @cached_property
    def group_order(self) -> list[str]:
        """Row groups in printed order (empty when the table has none, or only one)."""
        order = list(dict.fromkeys(g for g in (self.groups[r] for r in self.rows) if g))
        return order if len(order) > 1 else []

    @cached_property
    def reports(self) -> list[str]:
        """The reports that printed this table, newest first."""
        df = self.cells.select("report_id", "fiscal_year").unique().sort("fiscal_year", descending=True)
        return df["report_id"].to_list()

    def years(self, measure: Optional[str] = None) -> list[int]:
        """The years with values (in `measure`, or anywhere), oldest first."""
        df = self.data if measure is None else self.data.filter(pl.col("measure") == measure)
        return sorted(df["year"].unique().to_list())

    def totals(self) -> set[str]:
        """Row keys that are totals."""
        return self._totals

    @cached_property
    def _totals(self) -> set[str]:
        return set(self.cells.filter(pl.col("total"))["row"].unique().to_list())

    def chart_rows(self, measure: str, group: Optional[str] = None, *, with_totals: bool = False) -> list[str]:
        """Rows with values in `measure` (in one row group, if given), in printed order. Totals are left out unless asked for
        or unless they're all there is, because a total drawn beside its parts dwarfs them."""
        present = set(self.data.filter(pl.col("measure") == measure)["row"].to_list())
        rows = [r for r in self.rows if r in present and (group is None or self.groups[r] == group)]
        totals = self._totals
        parts = [r for r in rows if r not in totals]
        return rows if with_totals or not parts else parts

    def frame(self, measure: str, rows: Optional[list[str]] = None, *, newest: bool = True) -> pl.DataFrame:
        """Values of one measure (for `rows`, if given): every printing, or just the newest."""
        df = (self.data if newest else self.cells).filter(pl.col("measure") == measure)
        return df.filter(pl.col("row").is_in(rows)) if rows is not None else df

    def unit(self, measure: str) -> str:
        """'%' or '$' when the measure's values are percentages or dollars, else ''."""
        df = self.data.filter(pl.col("measure") == measure)
        units = df["unit"].drop_nulls().to_list()
        if units and units.count("%") * 2 >= len(units):
            return "%"
        if units and units.count("$") * 2 >= len(units):
            return "$"
        if _PERCENT_NAME.search(measure):
            return "%"
        if _PERCENT_NAME.search(self.units or "") and not _COUNT_NAME.search(measure):
            return "%"  # "Percentage of Pieces" printed above the table covers its columns, unless one is plainly a count
        return ""

    def axis_title(self, measure: str) -> str:
        """The value axis title for a measure: its name, or the table's units for a table whose columns are only years."""
        if measure != VALUE:
            return measure
        units = (self.units or "").strip().strip("()")
        return units[:1].upper() + units[1:] if units else ("Percent" if self.unit(measure) == "%" else "Value")

    def adds_to_100(self, measure: str, rows: list[str]) -> bool:
        """Whether `rows` are shares of a whole in `measure`: percentages adding up to about 100 in every year."""
        if self.unit(measure) != "%" or len(rows) < 2:
            return False
        sums = self.frame(measure, rows).group_by("year").agg(pl.col("value").sum(), pl.len().alias("n"))
        return bool(sums.height) and all(abs(s - 100) <= SHARE_TOLERANCE and n == len(rows) for s, n in sums.select("value", "n").iter_rows())

    def measures_add_to_100(self, measures: list[str]) -> bool:
        """Whether each row's values across `measures` (in its latest year) add up to about 100: the columns split a whole."""
        if len(measures) < 2 or any(self.unit(m) != "%" for m in measures):
            return False
        df = self.data.filter(pl.col("measure").is_in(measures))
        latest = df.group_by("row").agg(pl.col("year").max().alias("latest"))
        df = df.join(latest, on="row").filter(pl.col("year") == pl.col("latest"))
        sums = df.group_by("row").agg(pl.col("value").sum(), pl.col("measure").n_unique().alias("n"))
        full = sums.filter(pl.col("n") == len(measures))
        return full.height >= 2 and all(abs(s - 100) <= SHARE_TOLERANCE for s in full["value"].to_list())


CELL_SCHEMA = {"report_id": pl.Utf8, "fiscal_year": pl.Int64, "table_id": pl.Utf8, "row_idx": pl.Int64, "col_idx": pl.Int64,
               "row_group": pl.Utf8, "row_label": pl.Utf8, "column_group": pl.Utf8, "column_label": pl.Utf8, "period_year": pl.Int64,
               "value": pl.Float64, "unit": pl.Utf8}


def from_cells(cells: pl.DataFrame, *, title: str = "", table_number: str = "", units: str = "") -> Shape:
    """Read cells (CELL_SCHEMA columns, as `AnalyticsRepository.get_chart_cells` returns them) into a Shape."""
    cells = cells.filter(pl.col("value").is_not_null() & pl.col("row_label").is_not_null())
    if cells.is_empty():
        return Shape(title, table_number, units or "", pl.DataFrame(schema={**CELL_SCHEMA, "row": pl.Utf8}))
    cells = _restore_headings(cells)
    headers = cells.select("column_group", "column_label", "period_year").unique()
    split = [split_column(g, l, y) for g, l, y in headers.iter_rows()]
    headers = headers.with_columns(pl.Series("measure", [m for m, _ in split], pl.Utf8), pl.Series("parsed_year", [y for _, y in split], pl.Int64))
    df = cells.join(headers, on=["column_group", "column_label", "period_year"], how="left", join_nulls=True)
    df = df.with_columns(pl.col("measure").replace_strict(_measure_names(df), default=pl.col("measure")))
    df = df.with_columns(
        pl.col("row_label").str.strip_chars().alias("label"),
        _row_key(df),
        pl.coalesce("parsed_year", "fiscal_year").cast(pl.Int64).alias("year"),
        pl.col("parsed_year").is_null().alias("from_report"),
    )
    df = df.with_columns(pl.col("label").map_elements(is_total, return_dtype=pl.Boolean).alias("total"))
    df = df.sort(["fiscal_year", "table_id", "col_idx"], descending=[True, False, False]).with_columns(
        (pl.int_range(pl.len()).over(["row", "measure", "year"]) == 0).alias("newest"))

    # Printed order: the newest report's rows and columns first, then any only older reports had.
    ordered = df.sort(["fiscal_year", "table_id", "row_idx"], descending=[True, False, False])
    rows = list(dict.fromkeys(ordered["row"].to_list()))
    measures = list(dict.fromkeys(df.sort(["fiscal_year", "table_id", "col_idx"], descending=[True, False, False])["measure"].to_list()))
    first = ordered.unique("row", keep="first", maintain_order=True)
    label_of = dict(zip(first["row"].to_list(), first["label"].to_list()))
    raw_group = {r: (g or "").strip().rstrip(":").strip() for r, g in zip(first["row"].to_list(), first["row_group"].to_list())}
    groups = _chart_groups(rows, raw_group, {r for r in rows if is_total(label_of[r])})
    df = df.with_columns(pl.col("row").replace_strict(groups, default="").alias("group"))
    keep = ["report_id", "fiscal_year", "table_id", "row", "label", "group", "measure", "year", "value", "unit", "total", "from_report", "newest"]
    return Shape(title, table_number, units or "", df.select(keep), rows=rows, names=_names(rows, label_of, groups), groups=groups, measures=measures)


def _tidy(col: str) -> pl.Expr:
    """A label for matching: lower case, single spaces, no trailing colon."""
    return (pl.col(col).fill_null("").str.strip_chars().str.strip_chars_end(":").str.strip_chars()
            .str.replace_all(r"\s+", " ").str.to_lowercase())


def _row_key(df: pl.DataFrame) -> pl.Expr:
    """The key that matches a row across printings: its tidied label, plus its group where the label repeats in a printing."""
    tidy = df.with_columns(_tidy("row_label").alias("_l"))
    repeated = (tidy.group_by("table_id", "_l").agg(pl.col("row_idx").n_unique().alias("_n"))
                .filter(pl.col("_n") > 1)["_l"].unique().to_list())
    return (pl.when(_tidy("row_label").is_in(repeated)).then(_tidy("row_group") + " › " + _tidy("row_label"))
            .otherwise(_tidy("row_label")).alias("row"))


def _restore_headings(cells: pl.DataFrame) -> pl.DataFrame:
    """Give back the column headers lost under a row-group heading.

    The extraction reads a group-heading row ("Merchants:") as a new header row, so every cell below it gets that heading
    as its column header (group and label both "Merchants:", no year). Such a cell takes the header of the same column
    (table and column position) from the nearest real header above it.
    """
    group_names = cells.select("table_id", pl.col("row_group").str.strip_chars().str.strip_chars_end(":").str.to_lowercase().alias("g")).unique()
    marked = cells.with_columns(pl.col("column_label").str.strip_chars().str.strip_chars_end(":").str.to_lowercase().alias("g")).join(
        group_names.with_columns(pl.lit(True).alias("is_group")), on=["table_id", "g"], how="left")
    heading = ((pl.col("column_group") == pl.col("column_label")) & pl.col("period_year").is_null()
               & ~pl.col("column_label").str.contains(r"(19[5-9]|20[0-4])\d")
               & (pl.col("is_group").fill_null(False) | pl.col("column_label").str.strip_chars().str.ends_with(":")))
    marked = marked.with_columns(heading.fill_null(False).alias("heading"))
    if not marked["heading"].any():
        return cells
    real = (marked.filter(~pl.col("heading")).sort("row_idx")
            .group_by("table_id", "col_idx", maintain_order=True)
            .agg(pl.col("column_group").first().alias("rg"), pl.col("column_label").first().alias("rl"), pl.col("period_year").first().alias("ry")))
    out = marked.join(real, on=["table_id", "col_idx"], how="left").with_columns(
        pl.when(pl.col("heading") & pl.col("rl").is_not_null()).then(pl.col("rg")).otherwise(pl.col("column_group")).alias("column_group"),
        pl.when(pl.col("heading") & pl.col("rl").is_not_null()).then(pl.col("rl")).otherwise(pl.col("column_label")).alias("column_label"),
        pl.when(pl.col("heading") & pl.col("rl").is_not_null()).then(pl.col("ry")).otherwise(pl.col("period_year")).alias("period_year"),
    )
    return out.select(cells.columns)


def _measure_key(name: str) -> str:
    """Two spellings of one measure match: case, spacing and line breaks in the header are ignored."""
    return re.sub(r"[^a-z0-9%$]", "", name.lower())


def _measure_names(df: pl.DataFrame) -> dict[str, str]:
    """Every spelling of a measure -> the newest report's spelling ("Pieces Per Household | Per Week" ->
    "Pieces Per Household Per Week"). Header lines are joined into one name first."""
    spellings = df.sort("fiscal_year", descending=True)["measure"].unique(maintain_order=True).to_list()
    tidy = {m: re.sub(r"-\s+\|\s+", "-", m).replace(" | ", " ") if " | " in m and not _distinct_levels(m) else m for m in spellings}
    first: dict[str, str] = {}
    for m in spellings:
        first.setdefault(_measure_key(tidy[m]), tidy[m])
    return {m: first[_measure_key(tidy[m])] for m in spellings}


def _distinct_levels(name: str) -> bool:
    """Whether "A | B" is two header levels (each a few words, the first not ending mid-phrase) rather than one header
    wrapped over lines ("Percent of Non- | Household Mail")."""
    parts = name.split(" | ")
    wrapped = any(p.endswith(("-", " of", " per", " Per", " to", " and", " by", " in", " the", " for")) or p[:1].islower() for p in parts[1:] + parts[:-1])
    return not wrapped and all(len(p.split()) >= 1 for p in parts) and len(parts) == 2 and not parts[1][:1].islower()


def _chart_groups(rows: list[str], raw: dict[str, str], totals: set[str]) -> dict[str, str]:
    """Row groups for charts. The extraction sometimes files a group's total under a group of its own, named after the row
    above it ("Total Financial" in group "Other financial"); a group holding nothing but totals joins the group before it."""
    members: dict[str, list[str]] = {}
    for r in rows:
        members.setdefault(raw[r], []).append(r)
    out, previous = {}, ""
    for r in rows:
        g = raw[r]
        if g and all(m in totals for m in members[g]) and previous:
            g = previous
        out[r] = g
        if g and r not in totals:
            previous = g
    return out


def _names(rows: list[str], label_of: dict[str, str], groups: dict[str, str]) -> dict[str, str]:
    """Display names: the row label, with its group added where two rows share a label."""
    counts: dict[str, int] = {}
    for r in rows:
        counts[label_of[r]] = counts.get(label_of[r], 0) + 1
    names, used = {}, set()
    for r in rows:
        name = f"{label_of[r]} ({groups[r]})" if counts[label_of[r]] > 1 and groups[r] else label_of[r]
        base, n = name, 2
        while name in used:  # the same label twice in one group: number the repeats so chart categories stay apart
            name, n = f"{base} ({n})", n + 1
        names[r] = name
        used.add(name)
    return names
