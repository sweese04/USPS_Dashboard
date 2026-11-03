"""Trend formulas for projecting a yearly HDS series forward.

The series are short (4-20 yearly points) and often gappy (1987, then 2002 on),
so the formulas are deliberately simple and each one is scored on the series'
own recent past before it is trusted:

- every formula is fitted on the series minus its last few known years and
  asked to forecast them (`evaluate`); "auto" picks the lowest error. How many
  years are hidden grows with the series (`holdout_years`), so a long series is
  judged on more of its recent past than a short one;
- every fitted number (slopes, growth rates, the damped trend's smoothing and
  damping) is estimated from the series itself each time it is forecast, so
  publishing new data changes the forecasts with nothing to update in the code;
- the likely-range band comes from that formula's one-step-ahead errors over
  the history, widened with the square root of the horizon;
- percentages stay inside 0-100 and volumes never go negative.

Pure numpy, no dashboard code: pages call `forecast`, `evaluate` and
`summarize_trend` with plain lists.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Optional, Sequence

import numpy as np

MIN_POINTS = 4          # fewer known years than this: show history only
MIN_FIT_POINTS = 3      # smallest training set used while back-testing
HOLDOUT_SHARE = 0.25    # share of a series' known years hidden from each formula when scoring it (see `holdout_years`)
MAX_HOLDOUT = 6         # ...but never more than this many years
BAND_Z = 1.2816         # 80% likely range (normal quantile)
RECENT_WINDOW = 3       # points averaged by "recent average"
MAX_HORIZON = 20        # years ahead; the pages offer 1-10. The horizon arrives from the browser, so it's capped
                        # here: an unchecked value would size the np.arange below and could exhaust server memory.

# Bounds of a series, from its unit and values.
PERCENT, NON_NEGATIVE, UNBOUNDED = "percent", "non_negative", "unbounded"

Predictor = Callable[[np.ndarray], np.ndarray]


class Fit:
    """A fitted formula: callable like a predictor, and able to show its working.

    `equation` is the formula with its fitted numbers filled in; `params` lists
    (name, value, what it means) for the "How the forecast is calculated" panels.
    """

    def __init__(self, predict: Predictor, equation: str, params: list[tuple[str, float, str]]):
        self._predict = predict
        self.equation = equation
        self.params = [(name, float(value), meaning) for name, value, meaning in params]

    def __call__(self, t: np.ndarray) -> np.ndarray:
        return self._predict(t)


def num(value: float) -> str:
    """Readable number for equations: 3 significant figures, thousands separators, no '-0'."""
    if value == 0 or not math.isfinite(value):
        return "0" if value == 0 else str(value)
    digits = max(0, 2 - int(math.floor(math.log10(abs(value)))))
    text = f"{value:,.{digits}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


@dataclass(frozen=True)
class Formula:
    """A forecasting formula: its key, label, a one-line description, and its fitting function."""
    key: str
    label: str
    description: str
    fit: Callable[[np.ndarray, np.ndarray], Optional[Predictor]]  # None: not applicable to this series


@dataclass(frozen=True)
class Score:
    """How well one formula forecast the series' last known years."""

    key: str
    label: str
    mae: Optional[float]           # mean absolute error, in the series' units
    error_pct: Optional[float]     # MAE as a percentage of the average level
    holdout_years: int


@dataclass
class ForecastResult:
    """A forecast and everything needed to show and explain it. `ok` is False when there's no forecast (see `note`)."""
    key: str                       # formula actually used
    label: str
    history_years: list[int]
    history_values: list[float]
    years: list[int] = field(default_factory=list)
    values: list[float] = field(default_factory=list)
    lower: list[float] = field(default_factory=list)
    upper: list[float] = field(default_factory=list)
    scores: list[Score] = field(default_factory=list)
    note: Optional[str] = None     # why there is no forecast, or a caution
    # The working, for "How the forecast is calculated":
    equation: str = ""             # the chosen formula with its fitted numbers
    params: list[tuple[str, float, str]] = field(default_factory=list)
    step_error: Optional[float] = None  # typical one-year-ahead miss; the band is BAND_Z x this x sqrt(years ahead)
    bounds: str = UNBOUNDED
    auto: bool = False             # the formula was picked by back-test score

    @property
    def ok(self) -> bool:
        """Whether there are forecast years (False: history only, `note` says why)."""
        return bool(self.years)


# -- formulas -----------------------------------------------------------------


def _linear(x: np.ndarray, y: np.ndarray) -> Optional[Predictor]:
    slope, intercept = np.polyfit(x, y, 1)
    ref = int(x[-1])
    at_ref = intercept + slope * ref
    return Fit(
        lambda t: intercept + slope * t,
        f"value = {num(at_ref)} {'+' if slope >= 0 else '−'} {num(abs(slope))} × (year − {ref})",
        [("Fitted value in " + str(ref), at_ref, "where the fitted straight line sits in the last reported year, which is the starting point for the forecast"),
         ("Change per year", slope, "how much the value rises (or falls, if negative) each year: the slope of the line, fitted by least squares to every reported year")],
    )


def _compound(x: np.ndarray, y: np.ndarray) -> Optional[Predictor]:
    if np.any(y <= 0):
        return None  # needs positive values to take logs
    slope, intercept = np.polyfit(x, np.log(y), 1)
    ref = int(x[-1])
    at_ref = math.exp(intercept + slope * ref)
    growth = math.exp(slope) - 1
    return Fit(
        lambda t: np.exp(intercept + slope * t),
        f"value = {num(at_ref)} × (1 {'+' if growth >= 0 else '−'} {num(abs(growth))})^(year − {ref})",
        [("Fitted value in " + str(ref), at_ref, "where the fitted curve sits in the last reported year, which is the starting point for the forecast"),
         ("Growth per year", 100 * growth, "the percentage the value grows (or shrinks, if negative) each year, fitted by least squares on the logarithm of the values")],
    )


_ALPHAS = np.round(np.arange(0.05, 0.96, 0.05), 2)  # level smoothing candidates
_BETAS = np.round(np.arange(0.05, 0.96, 0.05), 2)   # trend smoothing candidates
_PHIS = np.round(np.arange(0.80, 0.991, 0.02), 2)   # damping candidates (below 1, so the trend always levels off)


def _damped(x: np.ndarray, y: np.ndarray) -> Optional[Predictor]:
    """Holt's linear trend with damping, fitted on a yearly grid.

    Internal gaps are filled by linear interpolation for fitting only. The smoothing
    and damping parameters are estimated from the series: every combination on a fine
    grid (_ALPHAS x _BETAS x _PHIS, about 3,600) is run through the history at once,
    and the one with the smallest one-step-ahead squared error is used.
    """
    grid_x = np.arange(x[0], x[-1] + 1)
    grid_y = np.interp(grid_x, x, y)
    # Every (alpha, beta, phi) combination at once: one column per combination, stepped through the years together.
    alpha, beta, phi = (a.ravel() for a in np.meshgrid(_ALPHAS, _BETAS, _PHIS, indexing="ij"))
    level = np.full(alpha.shape, grid_y[0])
    trend = np.full(alpha.shape, grid_y[1] - grid_y[0])
    sse = np.zeros(alpha.shape)
    for obs in grid_y[1:]:
        predicted = level + phi * trend
        sse += (obs - predicted) ** 2
        new_level = alpha * obs + (1 - alpha) * predicted
        trend = beta * (new_level - level) + (1 - beta) * phi * trend
        level = new_level
    best = int(np.argmin(sse))
    level, trend, phi, alpha, beta = (float(v[best]) for v in (level, trend, phi, alpha, beta))
    last = grid_x[-1]

    def predict(t: np.ndarray) -> np.ndarray:
        """Damped-trend values for years `t` (flat before the last fitted year)."""
        steps = np.maximum(np.asarray(t, dtype=float) - last, 0)
        # sum of phi^1..phi^h, continuous in h
        damped_steps = phi * (1 - phi ** steps) / (1 - phi)
        return level + trend * damped_steps

    return Fit(
        predict,
        f"value = {num(level)} {'+' if trend >= 0 else '−'} {num(abs(trend))} × (φ + φ² + … + φʰ), φ = {num(phi)}, h = year − {int(last)}",
        [("Level", level, f"the smoothed value in {int(last)}, which is the starting point for the forecast"),
         ("Trend", trend, "the smoothed change per year at the end of the reported history"),
         ("Damping φ", phi, "each later year keeps this fraction of the previous year's trend, which is what makes the line level off over time"),
         ("Level smoothing α", alpha, "how much weight each new year gets when the level is updated (closer to 1 means recent years count for more)"),
         ("Trend smoothing β", beta, "how much weight each new year gets when the trend is updated (closer to 1 means recent years count for more)")],
    )


def _recent_average(x: np.ndarray, y: np.ndarray) -> Optional[Predictor]:
    window = y[-RECENT_WINDOW:]
    mean = float(np.mean(window))
    terms = " + ".join(num(v) for v in window)
    years = ", ".join(str(int(v)) for v in x[-RECENT_WINDOW:])
    return Fit(
        lambda t: np.full(np.shape(t), mean),
        f"value = ({terms}) ÷ {len(window)} = {num(mean)}",
        [("Average", mean, f"the average of the values for {years}")],
    )


def _last_value(x: np.ndarray, y: np.ndarray) -> Optional[Predictor]:
    last = float(y[-1])
    return Fit(
        lambda t: np.full(np.shape(t), last),
        f"value = {num(last)} (the {int(x[-1])} value, held flat)",
        [("Last reported value", last, f"the value for {int(x[-1])}")],
    )


FORMULAS: dict[str, Formula] = {
    f.key: f
    for f in (
        Formula("linear", "Linear trend", "Assumes the value changes by the same amount every year.", _linear),
        Formula("compound", "Compound growth", "Assumes the value changes by the same percentage every year.", _compound),
        Formula("damped", "Damped trend", "Assumes the recent trend continues but gradually levels off.", _damped),
        Formula("average", "Recent average", f"Assumes the coming years will look like the average of the last {RECENT_WINDOW} reported years.", _recent_average),
        Formula("last", "Last value", "Assumes no change from the latest year. This is the baseline the other formulas must beat.", _last_value),
    )
}
AUTO = "auto"
AUTO_LABEL = "Auto (the best fit on recent years)"
# Tie-break order for "auto": simpler formulas win ties.
_PREFERENCE = ("last", "average", "linear", "damped", "compound")


# -- public API ---------------------------------------------------------------


def classify_bounds(values: Sequence[float], unit: Optional[str] = None) -> str:
    """Percent series stay within 0-100; series that were never negative stay >= 0."""
    arr = np.asarray(values, dtype=float)
    if unit == "%" and arr.size and arr.min() >= 0 and arr.max() <= 100:
        return PERCENT
    if arr.size and arr.min() >= 0:
        return NON_NEGATIVE
    return UNBOUNDED


def holdout_years(points: int) -> int:
    """How many of a series' last known years to hide when back-testing: about a quarter of them (at least 1, at most
    MAX_HOLDOUT), always leaving MIN_FIT_POINTS to fit on. 0 means the series is too short to back-test."""
    return max(0, min(max(1, round(points * HOLDOUT_SHARE)), MAX_HOLDOUT, points - MIN_FIT_POINTS))


def evaluate(years: Sequence[int], values: Sequence[float], *, bounds: str = UNBOUNDED) -> list[Score]:
    """Score every formula by hiding the last known years (`holdout_years` of them) and forecasting them."""
    x, y = _clean(years, values)
    holdout = holdout_years(len(x))
    scores = []
    for f in FORMULAS.values():
        mae = error_pct = None
        if holdout >= 1:
            predictor = f.fit(x[:-holdout], y[:-holdout])
            if predictor is not None:
                predicted = _bound(predictor(x[-holdout:]), bounds)
                mae = float(np.mean(np.abs(predicted - y[-holdout:])))
                level = float(np.mean(np.abs(y[-holdout:])))
                error_pct = 100 * mae / level if level else None
        scores.append(Score(f.key, f.label, mae, error_pct, max(holdout, 0)))
    return scores


def forecast(
    years: Sequence[int],
    values: Sequence[float],
    *,
    formula: str = AUTO,
    horizon: int = 5,
    bounds: str = UNBOUNDED,
    start_year: Optional[int] = None,
) -> ForecastResult:
    """Project a yearly series forward for `horizon` years.

    The forecast starts the year after the series' last known year, or at
    `start_year` if that is later: a row whose data stops in 2023 is still
    projected from 2026 when the dataset already reports 2025.

    `formula` and `horizon` may come straight from a browser callback: an unknown
    formula falls back to auto, and the horizon is clamped to 1..MAX_HORIZON.
    """
    if formula != AUTO and formula not in FORMULAS:
        formula = AUTO
    try:
        horizon = min(max(int(horizon), 1), MAX_HORIZON)
    except (TypeError, ValueError):
        horizon = 5
    x, y = _clean(years, values)
    label = AUTO_LABEL if formula == AUTO else FORMULAS[formula].label
    result = ForecastResult(formula, label, [int(v) for v in x], [float(v) for v in y])
    if len(x) < MIN_POINTS:
        result.note = f"A forecast needs at least {MIN_POINTS} years of reported data to be meaningful, and this line has only {len(x)}, so none is drawn."
        return result

    result.scores = evaluate(x, y, bounds=bounds)
    key = _pick(result.scores) if formula == AUTO else formula
    predictor = FORMULAS[key].fit(x, y)
    if predictor is None:
        result.note = f"{FORMULAS[key].label} only works when every value is above zero, which isn't true for this line, so {FORMULAS['linear'].label} is shown instead."
        key = "linear"
        predictor = FORMULAS[key].fit(x, y)

    first = max(int(x[-1]) + 1, start_year or 0)
    future = np.arange(first, first + horizon)
    centre = _bound(predictor(future), bounds)
    step_error = _step_error(x, y, key, bounds)
    spread = BAND_Z * step_error * np.sqrt(future - x[-1])
    result.equation, result.params = predictor.equation, predictor.params
    result.step_error, result.bounds, result.auto = step_error, bounds, formula == AUTO
    result.key, result.label = key, FORMULAS[key].label
    result.years = [int(v) for v in future]
    result.values = [float(v) for v in centre]
    result.lower = [float(v) for v in _bound(centre - spread, bounds)]
    result.upper = [float(v) for v in _bound(centre + spread, bounds)]
    if formula == AUTO:
        result.label = f"{FORMULAS[key].label} (auto)"
    return result


@dataclass(frozen=True)
class Trend:
    """Summary of one series for the category tracker."""

    first_year: int
    last_year: int
    last_value: float
    yearly_change: Optional[float]   # % per year (compound) for levels, points per year for percents
    change_kind: str                 # 'pct' or 'points'


def summarize_trend(years: Sequence[int], values: Sequence[float], *, bounds: str = UNBOUNDED) -> Trend:
    """First and last points of a series and its average yearly change (compound %, or points for shares)."""
    x, y = _clean(years, values)
    span = float(x[-1] - x[0]) if len(x) > 1 else 0.0
    if span == 0:
        change, kind = None, "pct"
    elif bounds == PERCENT or y[0] <= 0 or y[-1] <= 0:
        change, kind = float((y[-1] - y[0]) / span), "points"
    else:
        change, kind = float(100 * ((y[-1] / y[0]) ** (1 / span) - 1)), "pct"
    return Trend(int(x[0]), int(x[-1]), float(y[-1]), change, kind)


# -- helpers ------------------------------------------------------------------


def _clean(years: Sequence[int], values: Sequence[float]) -> tuple[np.ndarray, np.ndarray]:
    """Sorted, de-duplicated, finite (year, value) pairs."""
    pairs = {int(t): float(v) for t, v in zip(years, values) if v is not None and math.isfinite(v)}
    x = np.array(sorted(pairs), dtype=float)
    y = np.array([pairs[int(t)] for t in x], dtype=float)
    return x, y


def _bound(values: np.ndarray, bounds: str) -> np.ndarray:
    if bounds == PERCENT:
        return np.clip(values, 0, 100)
    if bounds == NON_NEGATIVE:
        return np.maximum(values, 0)
    return values


def _pick(scores: list[Score]) -> str:
    scored = [s for s in scores if s.mae is not None]
    if not scored:
        return "linear"
    best = min(s.mae for s in scored)
    tied = {s.key for s in scored if s.mae <= best * 1.0001 + 1e-12}
    return next(k for k in _PREFERENCE if k in tied)


def _step_error(x: np.ndarray, y: np.ndarray, key: str, bounds: str) -> float:
    """RMSE of one-step-ahead forecasts made from each point of the history onward."""
    errors = []
    for k in range(MIN_FIT_POINTS, len(x)):
        predictor = FORMULAS[key].fit(x[:k], y[:k])
        if predictor is None:
            continue
        step = x[k] - x[k - 1]  # a gap of several years counts as that many steps
        predicted = _bound(predictor(x[k:k + 1]), bounds)[0]
        errors.append((predicted - y[k]) / math.sqrt(step))
    if len(errors) >= 2:
        return float(np.sqrt(np.mean(np.square(errors))))
    # Too little history for one-step errors: fall back to the spread around a straight line.
    residuals = y - (np.polyval(np.polyfit(x, y, 1), x))
    return float(np.std(residuals, ddof=1)) if len(y) > 2 else float(abs(y[-1]) * 0.1)
