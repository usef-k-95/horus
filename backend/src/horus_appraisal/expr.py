"""A small, safe formula language for model lines and component parameters.

Formulas are ordinary arithmetic over named quantities: assumptions, component outputs written
`component.output`, and two built-ins, `t` (0 in the first appraisal year) and `year` (the calendar
year). Values are numpy arrays that broadcast over (runs, groups, years), so one formula serves the
central case and ten thousand Monte Carlo runs alike. Every quantity carries a unit (units.py) and
every operation checks it: a formula that adds EGP to firms fails with a sentence, it does not
produce a number. Values are held in base units (EGP, not EGP million); the caller converts the
result into the unit the line declares.

Functions: min, max, clip(x, lo, hi), where(cond, a, b), abs, exp, log, sqrt, sum_groups(x),
cumsum(x), lag(x, n), diff(x, initial), step(start_year), ramp(start_year, years), once(year),
between(first_year, last_year), growth(rate), logistic(k, mid_year), bass(p, q). Comparisons give 1
or 0; `&` and `|` combine them; `a if cond else b` is allowed. Nothing else runs: no attributes
beyond component outputs, no indexing, no imports, no keywords.
"""

from __future__ import annotations

import ast
import difflib
from dataclasses import dataclass

import numpy as np

from .units import ONE, Unit, UnitError


class FormulaError(ValueError):
    """A formula cannot be read or evaluated; the message names the formula and the problem."""


@dataclass
class Q:
    value: object          # float or numpy array, in base units
    unit: Unit
    literal_zero: bool = False

    def arr(self) -> np.ndarray:
        return np.asarray(self.value, dtype=float)


def _same(a: Q, b: Q, what: str) -> Unit:
    if a.literal_zero:
        return b.unit
    if b.literal_zero:
        return a.unit
    if not a.unit.same_dims(b.unit):
        raise UnitError(f"cannot {what} '{a.unit.describe()}' and '{b.unit.describe()}'")
    return a.unit


def _dimensionless(q: Q, fn: str) -> None:
    if not q.unit.dimensionless:
        raise UnitError(f"{fn}() needs a pure number, not '{q.unit.describe()}'")


def _time_axis(x: np.ndarray) -> np.ndarray:
    return np.asarray(x, dtype=float)


class Evaluator:
    """Evaluates formulas against an environment of quantities.

    `env` maps names to Q; `components` maps component name to {output: Q}; `t` and `year` are
    arrays shaped (1, 1, T).
    """

    FUNCS = ("min", "max", "clip", "where", "abs", "exp", "log", "sqrt", "sum_groups", "cumsum", "lag", "diff",
             "step", "ramp", "once", "between", "growth", "logistic", "bass")

    def __init__(self, env: dict[str, Q], components: dict[str, dict[str, Q]], t: np.ndarray, year: np.ndarray, never: set[str] | None = None):
        self.env = env
        self.components = components
        self.t = Q(t, ONE)
        self.year = Q(year, ONE)
        self.never = set(never or ())  # calendar-year names where +infinity means "never"

    # ------------------------------------------------------------------ entry point
    def evaluate(self, formula, where: str = "formula") -> Q:
        if isinstance(formula, (int, float)) and not isinstance(formula, bool):
            return Q(float(formula), ONE, literal_zero=(float(formula) == 0.0))
        text = str(formula).strip()
        try:
            tree = ast.parse(text, mode="eval")
        except SyntaxError as exc:
            raise FormulaError(f"{where}: '{text}' is not a valid formula ({exc.msg}).") from None
        try:
            out = self._node(tree.body)
        except UnitError as exc:
            raise FormulaError(f"{where}: '{text}': units do not match: {exc}.") from None
        except FormulaError as exc:
            raise FormulaError(f"{where}: '{text}': {exc}") from None
        arr = out.arr()
        if not np.all(np.isfinite(arr)):
            if text in self.never and not np.any(np.isnan(arr)) and not np.any(arr == -np.inf):
                return out  # a year that never comes: comparisons with it are simply false
            raise FormulaError(f"{where}: '{text}' gives a value that is not a finite number (a division by zero, the log of zero, or an unset year).")
        return out

    # ------------------------------------------------------------------ nodes
    def _node(self, node) -> Q:
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise FormulaError(f"only numbers may appear as constants, not {node.value!r}")
            return Q(float(node.value), ONE, literal_zero=(float(node.value) == 0.0))
        if isinstance(node, ast.Name):
            return self._name(node.id)
        if isinstance(node, ast.Attribute):
            if not isinstance(node.value, ast.Name):
                raise FormulaError("only component outputs may be written with a dot (component.output)")
            comp, out = node.value.id, node.attr
            if comp not in self.components:
                hint = difflib.get_close_matches(comp, list(self.components), n=1)
                raise FormulaError(f"there is no component '{comp}'" + (f"; did you mean '{hint[0]}'?" if hint else ""))
            if out not in self.components[comp]:
                raise FormulaError(f"component '{comp}' has no output '{out}'; it has {', '.join(sorted(self.components[comp]))}")
            return self.components[comp][out]
        if isinstance(node, ast.UnaryOp):
            q = self._node(node.operand)
            if isinstance(node.op, ast.USub):
                return Q(-q.arr(), q.unit, q.literal_zero)
            if isinstance(node.op, ast.UAdd):
                return q
            raise FormulaError("only + and - may come before a value")
        if isinstance(node, ast.BinOp):
            return self._binop(node)
        if isinstance(node, ast.Compare):
            return self._compare(node)
        if isinstance(node, ast.IfExp):
            cond = self._node(node.test)
            _dimensionless(cond, "if")
            a, b = self._node(node.body), self._node(node.orelse)
            unit = _same(a, b, "choose between")
            return Q(np.where(cond.arr() != 0, a.arr(), b.arr()), unit)
        if isinstance(node, ast.Call):
            return self._call(node)
        raise FormulaError(f"'{ast.unparse(node)}' is not allowed in a formula")

    def _name(self, name: str) -> Q:
        if name == "t":
            return self.t
        if name == "year":
            return self.year
        if name in self.env:
            return self.env[name]
        if name in self.components:
            raise FormulaError(f"'{name}' is a component: name one of its outputs, for example {name}.{sorted(self.components[name])[0]}")
        hint = difflib.get_close_matches(name, list(self.env) + ["t", "year"], n=1)
        raise FormulaError(f"'{name}' is not an assumption, a component output or a built-in (t, year)" + (f"; did you mean '{hint[0]}'?" if hint else ""))

    def _binop(self, node: ast.BinOp) -> Q:
        a, b = self._node(node.left), self._node(node.right)
        op = node.op
        if isinstance(op, (ast.Add, ast.Sub)):
            unit = _same(a, b, "add" if isinstance(op, ast.Add) else "subtract")
            val = a.arr() + b.arr() if isinstance(op, ast.Add) else a.arr() - b.arr()
            return Q(val, unit, a.literal_zero and b.literal_zero)
        if isinstance(op, ast.Mult):
            return Q(a.arr() * b.arr(), a.unit * b.unit, a.literal_zero or b.literal_zero)
        if isinstance(op, ast.Div):
            denom = b.arr()
            if np.any(denom == 0):
                raise FormulaError("division by zero")
            return Q(a.arr() / denom, a.unit / b.unit)
        if isinstance(op, ast.Pow):
            _dimensionless(b, "a power")
            if a.unit.dimensionless:
                return Q(np.power(a.arr(), b.arr()), ONE)
            exps = np.unique(b.arr())
            if exps.size != 1:
                raise FormulaError("a quantity with a unit can only be raised to one fixed power")
            return Q(np.power(a.arr(), float(exps[0])), a.unit.power(float(exps[0])))
        if isinstance(op, (ast.BitAnd, ast.BitOr)):
            _dimensionless(a, "&" if isinstance(op, ast.BitAnd) else "|")
            _dimensionless(b, "&" if isinstance(op, ast.BitAnd) else "|")
            x, y = a.arr() != 0, b.arr() != 0
            return Q((x & y if isinstance(op, ast.BitAnd) else x | y).astype(float), ONE)
        raise FormulaError(f"the operator in '{ast.unparse(node)}' is not allowed (use + - * / ** & |)")

    def _compare(self, node: ast.Compare) -> Q:
        left = self._node(node.left)
        result = None
        for op, comp in zip(node.ops, node.comparators):
            right = self._node(comp)
            _same(left, right, "compare")
            x, y = left.arr(), right.arr()
            if isinstance(op, ast.Lt):
                r = x < y
            elif isinstance(op, ast.LtE):
                r = x <= y
            elif isinstance(op, ast.Gt):
                r = x > y
            elif isinstance(op, ast.GtE):
                r = x >= y
            elif isinstance(op, ast.Eq):
                r = np.isclose(x, y)
            elif isinstance(op, ast.NotEq):
                r = ~np.isclose(x, y)
            else:
                raise FormulaError("only < <= > >= == != may compare values")
            result = r if result is None else (result & r)
            left = right
        return Q(np.asarray(result, dtype=float), ONE)

    # ------------------------------------------------------------------ functions
    def _call(self, node: ast.Call) -> Q:
        if not isinstance(node.func, ast.Name) or node.func.id not in self.FUNCS:
            name = ast.unparse(node.func)
            hint = difflib.get_close_matches(name, self.FUNCS, n=1)
            raise FormulaError(f"'{name}' is not an allowed function" + (f"; did you mean '{hint[0]}'?" if hint else "") + f" (allowed: {', '.join(self.FUNCS)})")
        if node.keywords:
            raise FormulaError(f"{node.func.id}() takes its arguments in order, without names")
        fn = node.func.id
        args = [self._node(a) for a in node.args]

        def need(n_min, n_max=None):
            n_max = n_min if n_max is None else n_max
            if not n_min <= len(args) <= n_max:
                raise FormulaError(f"{fn}() takes {n_min if n_min == n_max else f'{n_min} to {n_max}'} arguments, not {len(args)}")

        year = self.year.arr()
        t = self.t.arr()
        if fn in ("min", "max"):
            if len(args) < 2:
                raise FormulaError(f"{fn}() needs at least two values")
            unit = args[0].unit
            for other in args[1:]:
                unit = _same(Q(None, unit, False), other, f"take the {fn} of")
            func = np.minimum if fn == "min" else np.maximum
            val = args[0].arr()
            for other in args[1:]:
                val = func(val, other.arr())
            return Q(val, unit)
        if fn == "clip":
            need(3)
            unit = _same(args[0], args[1], "clip")
            _same(args[0], args[2], "clip")
            return Q(np.clip(args[0].arr(), args[1].arr(), args[2].arr()), unit)
        if fn == "where":
            need(3)
            _dimensionless(args[0], "where")
            unit = _same(args[1], args[2], "choose between")
            return Q(np.where(args[0].arr() != 0, args[1].arr(), args[2].arr()), unit)
        if fn == "abs":
            need(1)
            return Q(np.abs(args[0].arr()), args[0].unit)
        if fn in ("exp", "log"):
            need(1)
            _dimensionless(args[0], fn)
            x = args[0].arr()
            if fn == "log" and np.any(x <= 0):
                raise FormulaError("log() of zero or a negative number")
            return Q(np.exp(x) if fn == "exp" else np.log(x), ONE)
        if fn == "sqrt":
            need(1)
            x = args[0].arr()
            if np.any(x < 0):
                raise FormulaError("sqrt() of a negative number")
            return Q(np.sqrt(x), args[0].unit.power(0.5))
        if fn == "sum_groups":
            need(1)
            x = args[0].arr()
            if x.ndim < 3:
                return args[0]
            return Q(x.sum(axis=1, keepdims=True), args[0].unit)
        if fn == "cumsum":
            need(1)
            x = np.broadcast_to(args[0].arr(), np.broadcast_shapes(np.shape(args[0].arr()), t.shape))
            return Q(np.cumsum(x, axis=-1), args[0].unit)
        if fn == "lag":
            need(1, 2)
            n = 1 if len(args) == 1 else int(round(float(np.unique(args[1].arr())[0])))
            x = np.broadcast_to(args[0].arr(), np.broadcast_shapes(np.shape(args[0].arr()), t.shape)).copy()
            out = np.zeros_like(x)
            if n < x.shape[-1]:
                out[..., n:] = x[..., : x.shape[-1] - n]
            return Q(out, args[0].unit)
        if fn == "diff":
            need(1, 2)
            x = np.broadcast_to(args[0].arr(), np.broadcast_shapes(np.shape(args[0].arr()), t.shape)).copy()
            first = np.zeros(x.shape[:-1] + (1,))
            if len(args) == 2:
                _same(args[0], args[1], "difference")
                first = np.broadcast_to(args[1].arr(), np.broadcast_shapes(np.shape(args[1].arr()), x[..., :1].shape))
            prev = np.concatenate([first, x[..., :-1]], axis=-1)
            return Q(x - prev, args[0].unit)
        if fn == "step":
            need(1)
            return Q((year >= args[0].arr()).astype(float), ONE)
        if fn == "once":
            need(1)
            return Q(np.isclose(year, args[0].arr()).astype(float), ONE)
        if fn == "between":
            need(2)
            return Q(((year >= args[0].arr()) & (year <= args[1].arr())).astype(float), ONE)
        if fn == "ramp":
            need(2)
            start, n = args[0].arr(), np.maximum(args[1].arr(), 1e-9)
            with np.errstate(invalid="ignore"):
                frac = np.where(np.isfinite(start), (year - start + 1.0) / n, 0.0)
            return Q(np.clip(frac, 0.0, 1.0), ONE)
        if fn == "growth":
            need(1)
            _dimensionless(args[0], "growth")
            return Q(np.power(1.0 + args[0].arr(), t), ONE)
        if fn == "logistic":
            need(2)
            _dimensionless(args[0], "logistic")
            return Q(1.0 / (1.0 + np.exp(-args[0].arr() * (year - args[1].arr()))), ONE)
        if fn == "bass":
            need(2)
            p, q = args[0].arr(), args[1].arr()
            _dimensionless(args[0], "bass")
            _dimensionless(args[1], "bass")
            return Q(bass_cdf(t + 1.0, p, q), ONE)
        raise FormulaError(f"{fn}() is not implemented")  # pragma: no cover


def bass_cdf(tau, p, q):
    """Cumulative Bass adoption share after `tau` years for innovation p and imitation q (Bass 1969)."""
    tau, p, q = np.asarray(tau, float), np.asarray(p, float), np.asarray(q, float)
    if np.any(p <= 0):
        raise FormulaError("bass() needs an innovation coefficient p above zero")
    e = np.exp(-(p + q) * tau)
    return (1.0 - e) / (1.0 + (q / p) * e)


def names_in(formula) -> set[str]:
    """Plain names a formula refers to (assumptions or built-ins), for dependency and usage checks."""
    if isinstance(formula, (int, float)):
        return set()
    try:
        tree = ast.parse(str(formula), mode="eval")
    except SyntaxError:
        return set()
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            out.add(node.id)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            out.add(f"{node.value.id}.{node.attr}")
    return out - set(Evaluator.FUNCS)
