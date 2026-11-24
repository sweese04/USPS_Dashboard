"""Safe arithmetic for the assistant's calculate tool: percent changes, differences, ratios and sums from the data.

The model writes an expression ("(0.74 - 1.06) / 1.06 * 100"); `evaluate` parses it into a syntax tree and walks
it, allowing only numbers, + - * / ** %, brackets, and round / abs / min / max / sqrt / sum. Nothing is ever passed to
eval(), names and attributes are refused, and sizes are capped, so an expression can't run code or hang the server.
Arithmetic done this way lands in a tool result, so the number check (ai/verify.py) can trace it back to the data.
"""
from __future__ import annotations

import ast
import math
import operator

MAX_LENGTH = 300
MAX_POWER = 10
_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
           ast.Pow: operator.pow, ast.Mod: operator.mod}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCTIONS = {"round": round, "abs": abs, "min": min, "max": max, "sqrt": math.sqrt, "sum": lambda *xs: sum(xs)}


class CalcError(ValueError):
    """The expression isn't plain arithmetic, or can't be worked out (the message says why)."""


def evaluate(expression: str) -> float:
    """The value of a plain arithmetic expression. Thousands separators ("41,687") are read as part of the number."""
    text = str(expression or "").strip()
    if not text:
        raise CalcError("Give an expression, e.g. (0.74 - 1.06) / 1.06 * 100.")
    if len(text) > MAX_LENGTH:
        raise CalcError(f"Keep the expression under {MAX_LENGTH} characters.")
    text = _strip_separators(text).replace("×", "*").replace("÷", "/").replace("^", "**")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise CalcError(f"That isn't an arithmetic expression: {exc.msg}.") from None
    value = _walk(tree.body)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise CalcError("The result isn't a finite number.")
    return float(value)


def _strip_separators(text: str) -> str:
    """"41,687" -> "41687", leaving the commas that separate function arguments ("max(1, 2)") alone."""
    import re
    return re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)


def _walk(node: ast.AST):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        left, right = _walk(node.left), _walk(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > MAX_POWER:
            raise CalcError(f"Powers above {MAX_POWER} aren't allowed.")
        try:
            return _BINARY[type(node.op)](left, right)
        except ZeroDivisionError:
            raise CalcError("That divides by zero.") from None
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_walk(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCTIONS and not node.keywords:
        args = [_walk(a) for a in node.args]
        if not args or len(args) > 50:
            raise CalcError(f"{node.func.id} needs between 1 and 50 numbers.")
        try:
            return _FUNCTIONS[node.func.id](*args)
        except (TypeError, ValueError) as exc:
            raise CalcError(f"{node.func.id}: {exc}") from None
    raise CalcError("Only numbers, + - * / ** %, brackets and round, abs, min, max, sqrt and sum are allowed.")


def describe(expression: str, value: float) -> str:
    """The result as the tool reports it: the expression, the full value, and sensibly rounded forms."""
    return f"{expression.strip()} = {value:.6g} (rounded: {value:.2f}; {value:.1f}; {round(value):.0f})"
