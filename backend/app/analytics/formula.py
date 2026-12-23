"""Calculated fields: a small, safe formula language.

    SUM(clicks) / SUM(impressions)
    IF([Word count] < 300, "Thin", "OK")
    CASE WHEN score >= 90 THEN "A" WHEN score >= 70 THEN "B" ELSE "C" END

Formulas are parsed into a tree and walked; no Python code is ever evaluated.
A formula that uses SUM, AVG, COUNT... works on groups of rows ("aggregate");
any other formula works on one row at a time.
"""

from __future__ import annotations

import math
import re
import statistics
from datetime import date
from typing import Any, Callable

from app.analytics.types import AGGREGATIONS, AnalyticsError, to_date, to_number

MAX_LENGTH, MAX_DEPTH, MAX_NODES, MAX_TEXT = 1000, 30, 1500, 5000

_TOKEN = re.compile(r"""
    (?P<space>\s+)
  | (?P<number>\d+(?:\.\d+)?|\.\d+)
  | (?P<string>"[^"]*"|'[^']*')
  | (?P<field>\[[^\]]+\])
  | (?P<word>[^\W\d]\w*)
  | (?P<op><=|>=|<>|!=|==|[-+*/%()=<>,])
""", re.X)


def aggregate(agg: str, values: list[Any]) -> Any:
    """Aggregate a list of values. Empty cells are ignored."""
    values = [v for v in values if v is not None]
    if agg == "count":
        return len(values)
    if agg == "count_distinct":
        return len(set(values))
    if agg in ("min", "max"):
        if not values:
            return None
        pick = min if agg == "min" else max
        try:
            return pick(values)
        except TypeError:
            return pick(values, key=str)
    numbers = [n for n in (to_number(v) for v in values) if n is not None]
    if not numbers:
        return None
    if agg == "sum":
        total = math.fsum(numbers)
        return int(total) if all(isinstance(n, int) for n in numbers) else total
    if agg == "avg":
        return math.fsum(numbers) / len(numbers)
    if agg == "median":
        return statistics.median(numbers)
    raise AnalyticsError(f"Unknown aggregation: {agg}")


def _math(fn: Callable) -> Callable:
    def run(*args):
        numbers = [to_number(a) for a in args]
        if any(n is None for n in numbers):
            return None
        try:
            return fn(*numbers)
        except (ValueError, OverflowError, ZeroDivisionError):
            return None
    return run


def _text(value: Any) -> str:
    if value is None:
        return ""
    return ("true" if value else "false") if isinstance(value, bool) else str(value)


def _part(position: int) -> Callable:
    def run(value):
        iso = to_date(value)
        return int(iso[:10].split("-")[position]) if iso else None
    return run


def _days_between(a, b):
    a, b = to_date(a), to_date(b)
    return (date.fromisoformat(a[:10]) - date.fromisoformat(b[:10])).days if a and b else None


def _substr(value, start, count):
    begin = max(0, int(to_number(start) or 1) - 1)
    return _text(value)[begin:begin + max(0, int(to_number(count) or 0))]


# name: (function, fewest arguments, most arguments, result type)
FUNCTIONS: dict[str, tuple[Callable, int, int, str]] = {
    "ABS": (_math(abs), 1, 1, "number"),
    "CEIL": (_math(math.ceil), 1, 1, "number"),
    "FLOOR": (_math(math.floor), 1, 1, "number"),
    "ROUND": (_math(lambda n, d=0: round(n, max(0, min(10, int(d))))), 1, 2, "number"),
    "SQRT": (_math(math.sqrt), 1, 1, "number"),
    "LOG10": (_math(math.log10), 1, 1, "number"),
    "CONCAT": (lambda *a: "".join(_text(x) for x in a), 1, 10, "text"),
    "UPPER": (lambda v: _text(v).upper(), 1, 1, "text"),
    "LOWER": (lambda v: _text(v).lower(), 1, 1, "text"),
    "TRIM": (lambda v: _text(v).strip(), 1, 1, "text"),
    "LENGTH": (lambda v: len(_text(v)), 1, 1, "number"),
    "REPLACE": (lambda v, a, b: _text(v).replace(_text(a), _text(b)) if _text(a) else _text(v), 3, 3, "text"),
    "SUBSTR": (_substr, 3, 3, "text"),
    "CONTAINS": (lambda v, a: _text(a).lower() in _text(v).lower(), 2, 2, "boolean"),
    "STARTS_WITH": (lambda v, a: _text(v).lower().startswith(_text(a).lower()), 2, 2, "boolean"),
    "COALESCE": (lambda *a: next((x for x in a if x is not None), None), 1, 10, "same"),
    "YEAR": (_part(0), 1, 1, "number"),
    "MONTH": (_part(1), 1, 1, "number"),
    "DAY": (_part(2), 1, 1, "number"),
    "DATE_DIFF": (_days_between, 2, 2, "number"),
}
AGG_FUNCTIONS = {a.upper(): a for a in AGGREGATIONS}
_KEYWORDS = {"AND", "OR", "NOT", "CASE", "WHEN", "THEN", "ELSE", "END", "NULL", "TRUE", "FALSE"}


class _Parser:
    def __init__(self, source: str, resolve: Callable[[str], tuple]):
        if len(source) > MAX_LENGTH:
            raise AnalyticsError(f"The formula is longer than {MAX_LENGTH} characters")
        self.resolve = resolve
        self.tokens: list[tuple[str, str]] = []
        position = 0
        while position < len(source):
            m = _TOKEN.match(source, position)
            if not m:
                raise AnalyticsError(f"Unexpected character '{source[position]}' in the formula")
            if m.lastgroup != "space":
                self.tokens.append((m.lastgroup, m.group()))
            position = m.end()
        self.i = 0
        self.depth = 0

    def peek(self) -> tuple[str, str]:
        return self.tokens[self.i] if self.i < len(self.tokens) else ("end", "")

    def is_word(self, *words: str) -> bool:
        kind, value = self.peek()
        return kind == "word" and value.upper() in words

    def take(self, value: str | None = None) -> str:
        kind, got = self.peek()
        if kind == "end":
            raise AnalyticsError(f"The formula is not finished: {value or 'a value'} is missing at the end")
        if value is not None and got.upper() != value:
            raise AnalyticsError(f"Expected {value} but found {got}")
        self.i += 1
        return got

    def parse(self) -> tuple:
        if not self.tokens:
            raise AnalyticsError("Write a formula first")
        node = self.logic()
        if self.peek()[0] != "end":
            raise AnalyticsError(f"Unexpected '{self.peek()[1]}' in the formula")
        return node

    def logic(self) -> tuple:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise AnalyticsError("The formula is nested too deeply")
        node = self.both()
        while self.is_word("OR"):
            self.take()
            node = ("or", node, self.both())
        self.depth -= 1
        return node

    def both(self) -> tuple:
        node = self.negated()
        while self.is_word("AND"):
            self.take()
            node = ("and", node, self.negated())
        return node

    def negated(self) -> tuple:
        flips = 0
        while self.is_word("NOT"):
            self.take()
            flips += 1
        node = self.comparison()
        return ("not", node) if flips % 2 else node

    def comparison(self) -> tuple:
        node = self.addition()
        kind, op = self.peek()
        if kind == "op" and op in ("=", "==", "!=", "<>", "<", ">", "<=", ">="):
            self.take()
            node = ("cmp", {"==": "=", "<>": "!="}.get(op, op), node, self.addition())
        return node

    def addition(self) -> tuple:
        node = self.product()
        while self.peek() in (("op", "+"), ("op", "-")):
            node = ("math", self.take(), node, self.product())
        return node

    def product(self) -> tuple:
        node = self.unary()
        while self.peek() in (("op", "*"), ("op", "/"), ("op", "%")):
            node = ("math", self.take(), node, self.unary())
        return node

    def unary(self) -> tuple:
        negative = False
        while self.peek() in (("op", "-"), ("op", "+")):
            negative ^= self.take() == "-"
        node = self.primary()
        return ("math", "-", ("const", 0), node) if negative else node

    def primary(self) -> tuple:
        kind, value = self.peek()
        if kind == "number":
            self.take()
            return ("const", float(value) if "." in value else int(value))
        if kind == "string":
            self.take()
            return ("const", value[1:-1])
        if kind == "field":
            self.take()
            return self.resolve(value[1:-1].strip())
        if (kind, value) == ("op", "("):
            self.take()
            node = self.logic()
            self.take(")")
            return node
        if kind != "word":
            raise AnalyticsError(f"Expected a value but found {value}" if value else "The formula is not finished")
        self.take()
        word = value.upper()
        if word == "CASE":
            return self.case()
        if word in ("TRUE", "FALSE", "NULL"):
            return ("const", {"TRUE": True, "FALSE": False, "NULL": None}[word])
        if self.peek() == ("op", "("):
            return self.call(word)
        if word in _KEYWORDS:
            raise AnalyticsError(f"Unexpected {word} in the formula")
        return self.resolve(value)

    def case(self) -> tuple:
        branches, otherwise = [], ("const", None)
        while self.is_word("WHEN"):
            self.take()
            condition = self.logic()
            self.take("THEN")
            branches.append((condition, self.logic()))
        if not branches:
            raise AnalyticsError("CASE needs at least one WHEN ... THEN ...")
        if self.is_word("ELSE"):
            self.take()
            otherwise = self.logic()
        self.take("END")
        return ("case", tuple(branches), otherwise)

    def call(self, name: str) -> tuple:
        self.take("(")
        args = []
        if self.peek() == ("op", "*") and name == "COUNT":
            self.take()
            args.append(("const", 1))
        elif self.peek() != ("op", ")"):
            args.append(self.logic())
            while self.peek() == ("op", ","):
                self.take()
                args.append(self.logic())
        self.take(")")
        if name in AGG_FUNCTIONS:
            if len(args) != 1:
                raise AnalyticsError(f"{name} takes one value")
            if uses_aggregation(args[0]):
                raise AnalyticsError(f"{name} cannot contain another SUM, AVG, COUNT...")
            return ("agg", AGG_FUNCTIONS[name], args[0])
        if name == "IF":
            if len(args) != 3:
                raise AnalyticsError("IF takes three values: IF(condition, then, else)")
            return ("case", ((args[0], args[1]),), args[2])
        if name not in FUNCTIONS:
            raise AnalyticsError(f"Unknown function: {name}")
        _, least, most, _ = FUNCTIONS[name]
        if not least <= len(args) <= most:
            raise AnalyticsError(f"{name} has the wrong number of values")
        return ("call", name, tuple(args))


def _children(node: tuple) -> list[tuple]:
    kind = node[0]
    if kind == "case":
        return [n for branch in node[1] for n in branch] + [node[2]]
    if kind == "call":
        return list(node[2])
    if kind in ("math", "cmp"):
        return [node[2], node[3]]
    if kind == "agg":
        return [node[2]]
    if kind in ("and", "or"):
        return [node[1], node[2]]
    return [node[1]] if kind == "not" else []


def uses_aggregation(node: tuple) -> bool:
    return node[0] == "agg" or any(uses_aggregation(c) for c in _children(node))


def _size(node: tuple) -> int:
    return 1 + sum(_size(c) for c in _children(node))


def _check_grouped(node: tuple) -> None:
    """In an aggregate formula every field must be inside SUM(), AVG()..."""
    if node[0] == "field":
        raise AnalyticsError(
            f"Put [{node[2]}] inside SUM(), AVG(), MAX()... because the formula already uses one of them"
        )
    if node[0] != "agg":
        for child in _children(node):
            _check_grouped(child)


def result_type(node: tuple) -> str:
    kind = node[0]
    if kind == "const":
        v = node[1]
        return "boolean" if isinstance(v, bool) else "number" if isinstance(v, (int, float)) else "text"
    if kind == "field":
        return node[3]
    if kind == "math":
        return "number"
    if kind in ("cmp", "and", "or", "not"):
        return "boolean"
    if kind == "agg":
        return result_type(node[2]) if node[1] in ("min", "max") else "number"
    if kind == "case":
        kinds = {result_type(n) for n in [b[1] for b in node[1]] + [node[2]] if n != ("const", None)}
        return kinds.pop() if len(kinds) == 1 else "text"
    declared = FUNCTIONS[node[1]][3]
    return result_type(node[2][0]) if declared == "same" else declared


def compile_formula(source: str, fields: list[dict], path: tuple = ()) -> tuple:
    """Parse a formula against a field list. Formulas may use other calculated fields."""
    by_name: dict[str, dict] = {}
    for key in ("name", "id"):  # a display name wins over an internal id
        for f in fields:
            by_name.setdefault(f[key].lower(), f)

    used = 0

    def resolve(name: str) -> tuple:
        nonlocal used
        target = by_name.get(name.lower())
        if not target:
            raise AnalyticsError(f"There is no field called '{name}'")
        if not target.get("formula"):
            return ("field", target["id"], target["name"], target["type"])
        if target["id"] in path or len(path) > 10:
            raise AnalyticsError(f"The field '{target['name']}' ends up using itself")
        inner = compile_formula(target["formula"], fields, path + (target["id"],))
        used += _size(inner)  # checked while parsing, so formulas cannot double in size forever
        if used > MAX_NODES:
            raise AnalyticsError("The formula is too large")
        return inner

    node = _Parser(str(source or ""), resolve).parse()
    if _size(node) > MAX_NODES:
        raise AnalyticsError("The formula is too large")
    if uses_aggregation(node):
        _check_grouped(node)
    return node


def _compare(op: str, a: Any, b: Any) -> bool | None:
    if a is None or b is None:
        return (a is b) if op == "=" else (a is not b) if op == "!=" else None
    if isinstance(a, (int, float)) or isinstance(b, (int, float)):
        x, y = to_number(a), to_number(b)
        if x is None or y is None:
            return {"=": False, "!=": True}.get(op)
        a, b = x, y
    else:
        a, b = _text(a), _text(b)
    return {"=": a == b, "!=": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]


def _arithmetic(op: str, a: Any, b: Any) -> Any:
    a, b = to_number(a), to_number(b)
    if a is None or b is None or (b == 0 and op in "/%"):
        return None
    try:
        if op == "+":
            value = a + b
        elif op == "-":
            value = a - b
        elif op == "*":
            value = a * b
        else:
            value = a / b if op == "/" else math.fmod(a, b)
        return value if math.isfinite(value) else None
    except OverflowError:
        return None


def evaluate(node: tuple, row: dict | None, rows: list[dict] | None = None) -> Any:
    """Value of a formula for one row, or for a group of rows when it aggregates."""
    kind = node[0]
    if kind == "const":
        return node[1]
    if kind == "field":
        return row.get(node[1])
    if kind == "agg":
        return aggregate(node[1], [evaluate(node[2], r) for r in rows or []])
    if kind == "math":
        return _arithmetic(node[1], evaluate(node[2], row, rows), evaluate(node[3], row, rows))
    if kind == "cmp":
        return _compare(node[1], evaluate(node[2], row, rows), evaluate(node[3], row, rows))
    if kind == "and":
        return bool(evaluate(node[1], row, rows)) and bool(evaluate(node[2], row, rows))
    if kind == "or":
        return bool(evaluate(node[1], row, rows)) or bool(evaluate(node[2], row, rows))
    if kind == "not":
        return not evaluate(node[1], row, rows)
    if kind == "case":
        for condition, then in node[1]:
            if evaluate(condition, row, rows):
                return evaluate(then, row, rows)
        return evaluate(node[2], row, rows)
    value = FUNCTIONS[node[1]][0](*[evaluate(a, row, rows) for a in node[2]])
    return value[:MAX_TEXT] if isinstance(value, str) else value
