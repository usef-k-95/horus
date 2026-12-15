"""The model runner: one specification file in, one results file out.

A specification (YAML or JSON; several files merge, so each option can live in its own file) names
the options and the counterfactual, the assumptions with their register ids, the components (impact
simulations), the money lines with who bears them, the method and the seed. `run()` evaluates every
option and the counterfactual on the same draws, then reports the social cost-benefit view, the
fiscal view, the view of each party, distributional incidence, Monte Carlo ranges, one-way
sensitivity, switching values, scenarios, multi-criteria results, validation checks and warnings.
Same specification and seed, same bytes. The format is documented in
plugin/skills/horus-policy/references/appraisal/model-specification.md; a worked example ships in
examples/e_invoicing.yaml.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from . import adoption, behaviour, compliance, discounting, fivecase, stockflow, taxsim
from . import cba as cbam
from . import cea as ceam
from . import distribution as distm
from . import mca as mcam
from .expr import Evaluator, FormulaError, Q, names_in
from .uncertainty import Dist, convergence, draw_inputs, summarise
from .units import ONE, PriceBasisError, Unit, UnitError, conversion_factor, is_money_flow, parse_unit, price_index

TOOLKIT_VERSION = "2.0.0"
SPEC_FORMAT = 1
COMPONENTS = {"adoption": adoption, "compliance": compliance, "stock_flow": stockflow, "behaviour": behaviour, "tax_transfer": taxsim}
LIST_KEYS = ("assumptions", "options", "components", "lines", "outcomes", "risks", "scenarios", "correlations")
IMPACT_DIMENSIONS = {"economic_output", "fiscal_cost", "fiscal_revenue", "business_compliance_cost", "administrative_burden", "consumer_welfare",
                     "competition", "sme", "employment", "distributional_equity", "gender_and_inclusion", "environment", "health_and_safety",
                     "legal_and_institutional", "administrative_feasibility", "political_feasibility", "international_obligations", "innovation", "digital_and_data"}
CF = "CF"


class SpecError(ValueError):
    """The specification cannot be run. `problems` lists every fault in plain language."""

    def __init__(self, problems: list[str]):
        self.problems = list(problems)
        super().__init__("The model specification cannot be run:\n- " + "\n- ".join(self.problems))


# ================================================================================================
# loading
# ================================================================================================

def _read(path: Path) -> dict:
    text = Path(path).read_text(encoding="utf-8")
    if Path(path).suffix.lower() == ".json":
        return json.loads(text)
    import yaml

    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise SpecError([f"{path}: the file does not contain a specification (a mapping of keys)."])
    return data


def merge(specs: list[dict]) -> dict:
    """Merge specification parts: lists are concatenated, mappings combined, scalars must agree."""
    out: dict = {}
    problems = []
    for part in specs:
        for key, value in part.items():
            if key in LIST_KEYS:
                out.setdefault(key, [])
                out[key] = out[key] + list(value or [])
            elif key not in out:
                out[key] = copy.deepcopy(value)
            elif isinstance(value, dict) and isinstance(out[key], dict):
                for k, v in value.items():
                    if k in out[key] and out[key][k] != v:
                        problems.append(f"'{key}.{k}' is set differently in two specification files.")
                    out[key][k] = v
            elif out[key] != value:
                problems.append(f"'{key}' is set differently in two specification files ({out[key]!r} and {value!r}).")
    if problems:
        raise SpecError(problems)
    return out


def load(paths) -> dict:
    paths = [paths] if isinstance(paths, (str, Path)) else list(paths)
    return merge([_read(Path(p)) for p in paths])


def spec_hash(spec: dict) -> str:
    canonical = json.dumps(spec, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256((TOOLKIT_VERSION + canonical).encode("utf-8")).hexdigest()


# ================================================================================================
# helpers
# ================================================================================================

def r6(x):
    """Round floats to 6 significant figures for the results file (stable bytes, no float noise)."""
    if isinstance(x, float):
        if not math.isfinite(x):
            return None
        return float(f"{x:.6g}")
    if isinstance(x, (np.floating,)):
        return r6(float(x))
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, np.ndarray):
        return [r6(v) for v in x.tolist()]
    if isinstance(x, dict):
        return {k: r6(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [r6(v) for v in x]
    return x


def sig(x: float | None, figures: int = 3):
    """Round to significant figures for display."""
    if x is None or not isinstance(x, (int, float)) or not math.isfinite(x):
        return None
    if x == 0:
        return 0.0
    digits = figures - int(math.floor(math.log10(abs(x)))) - 1
    value = round(x, digits)
    return float(value) if digits > 0 else float(int(value))


def figures_for(central: float, p10: float | None, p90: float | None) -> int:
    """Display precision the uncertainty justifies: 2 significant figures when the P10 to P90 range
    is wider than the central value itself, otherwise 3."""
    if p10 is None or p90 is None or central == 0:
        return 3
    return 2 if (p90 - p10) > abs(central) else 3


def _check(checks: list, name: str, ok: bool, detail: str = "", level: str = "fail") -> None:
    checks.append({"check": name, "status": "pass" if ok else level, "detail": "" if ok else detail})


# ================================================================================================
# the model
# ================================================================================================

class Model:
    def __init__(self, spec: dict, register: dict | None = None, allow_register_mismatch: bool = False):
        self.raw = copy.deepcopy(spec)
        self.spec = copy.deepcopy(spec)
        self.register = register or {}
        self.allow_mismatch = allow_register_mismatch
        self.warnings: list[str] = []
        self.checks: list[dict] = []
        self._ungrouped: set[str] = set()
        self.calendar_names: set[str] = set()
        self._validate_and_prepare()

    # ------------------------------------------------------------------------------ validation
    def _validate_and_prepare(self) -> None:
        s, problems = self.spec, []
        for key in ("title", "currency", "unit", "price_base_year", "start_year", "years"):
            if s.get(key) in (None, ""):
                problems.append(f"'{key}' is missing.")
        if problems:
            raise SpecError(problems)
        if not isinstance(s["currency"], str) or not s["currency"].isupper() or len(s["currency"]) != 3:
            problems.append("'currency' must be a three-letter code such as EGP.")
        try:
            self.money_unit = parse_unit(s["unit"])
            if self.money_unit.currency() != s["currency"] or not is_money_flow(self.money_unit, s["currency"]):
                problems.append(f"'unit' must be the currency with a scale, such as '{s['currency']} million' (it is '{s['unit']}').")
        except UnitError as exc:
            problems.append(str(exc))
        self.T = int(s["years"])
        if self.T < 1 or self.T > 200:
            problems.append("'years' must be between 1 and 200.")
        self.start_year = int(s["start_year"])
        self.price_base_year = int(s["price_base_year"])
        self.pv_year = int(s.get("present_value_year", self.start_year))
        if self.pv_year > self.start_year:
            problems.append("'present_value_year' is after the first appraisal year: costs and benefits are not discounted backwards (sunk costs are left out).")
        self.seed = s.get("seed")
        if self.seed is None:
            self.seed = 0
            self.warnings.append("No seed was given; seed 0 was used. State the seed so the run can be reproduced.")
        self.years = np.arange(self.start_year, self.start_year + self.T)
        self.t_arr = np.arange(self.T, dtype=float).reshape(1, 1, -1)
        self.year_arr = self.years.astype(float).reshape(1, 1, -1)

        # groups
        g = s.get("groups") or {}
        self.group_name = g.get("name")
        self.members = list(g.get("members") or [])
        if g and (not self.group_name or len(self.members) < 2):
            problems.append("'groups' needs a 'name' and at least two 'members'.")
        if len(set(self.members)) != len(self.members):
            problems.append("Two group members have the same name.")
        self.G = len(self.members) or 1

        # worlds
        self.options = list(s.get("options") or [])
        cf = s.get("counterfactual")
        if not cf:
            problems.append("'counterfactual' is missing: every appraisal is measured against one counterfactual (do nothing or business as usual).")
            cf = {}
        if not self.options:
            problems.append("'options' is empty: appraise at least one option against the counterfactual.")
        codes = [o.get("code") for o in self.options]
        if any(not c for c in codes) or len(set(codes)) != len(codes) or CF in codes:
            problems.append("Every option needs a unique 'code' (A, B, C...); 'CF' is reserved for the counterfactual.")
        self.worlds = [CF] + codes
        self.world_spec = {CF: {"code": CF, **cf}, **{o.get("code"): o for o in self.options}}

        # assumptions
        self.assumptions: dict[str, dict] = {}
        for a in s.get("assumptions") or []:
            name = a.get("name")
            if not name or not str(name).isidentifier():
                problems.append(f"Assumption {a.get('id') or a} needs a 'name' usable in formulas (letters, digits and underscores).")
                continue
            if name in self.assumptions:
                problems.append(f"Assumption '{name}' is defined twice.")
                continue
            if name in ("t", "year") or name in COMPONENTS:
                problems.append(f"'{name}' is a reserved word and cannot name an assumption.")
                continue
            self.assumptions[name] = a
        self._resolve_register(problems)
        self.dists: dict[str, Dist] = {}
        self.units: dict[str, Unit] = {}
        for name, a in self.assumptions.items():
            self._prepare_assumption(name, a, problems)

        # components and lines
        self.components = list(s.get("components") or [])
        seen = set()
        for c in self.components:
            if c.get("model") not in COMPONENTS:
                problems.append(f"Component '{c.get('name')}' uses model '{c.get('model')}'; known models: {', '.join(COMPONENTS)}.")
            if not c.get("name") or c["name"] in seen or c.get("name") in self.assumptions:
                problems.append(f"Component name '{c.get('name')}' is missing, repeated or the same as an assumption.")
            seen.add(c.get("name"))
        self.lines = list(s.get("lines") or [])
        lnames = set()
        for ln in self.lines:
            self._check_line(ln, lnames, problems)
        self.outcomes = list(s.get("outcomes") or [])
        self.risks = list(s.get("risks") or [])
        for r in self.risks:
            if not r.get("name"):
                problems.append("Every risk needs a 'name'.")
            if r.get("probability") is None and r.get("likelihood") is None:
                problems.append(f"Risk '{r.get('name')}' needs a 'probability' or a 'likelihood' from 1 to 5.")
            for code in r.get("options") or []:
                if code not in self.worlds:
                    problems.append(f"Risk '{r.get('name')}' names option '{code}', which does not exist.")
        for w in self.worlds:
            for key, val in (self.world_spec[w].get("set") or {}).items():
                if key not in self.assumptions:
                    problems.append(f"{'The counterfactual' if w == CF else 'Option ' + w} sets '{key}', which is not an assumption.")
                elif isinstance(val, str) and val not in self.assumptions:
                    problems.append(f"{'The counterfactual' if w == CF else 'Option ' + w} sets '{key}' to '{val}', which is not an assumption.")
        for sc in s.get("scenarios") or []:
            for key in (sc.get("set") or {}):
                if key not in self.assumptions:
                    problems.append(f"Scenario '{sc.get('name')}' sets '{key}', which is not an assumption.")
        self._prepare_discounting(problems)
        self._prepare_inflation(problems)
        self._prepare_correlations(problems)
        if problems:
            raise SpecError(problems)
        self._unused_check()

    @staticmethod
    def _differs(a, b) -> bool:
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
            return not math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-12)
        return a != b

    def _register_record(self, name: str, rid: str, problems: list[str]) -> dict | None:
        rec = self.register.get(rid)
        if rec is None:
            self.warnings.append(f"Assumption '{name}' ({rid}) is not in the register: create it with status proposed, basis and source note.")
            return None
        if rec.get("status") == "superseded":
            problems.append(f"Assumption '{name}' uses {rid}, which is superseded in the register.")
        return rec

    def _reconcile(self, name: str, rid: str, field: str, spec_v, reg_v, problems: list[str]) -> bool:
        """True when the register value should fill a missing specification value."""
        if spec_v is None and reg_v is not None:
            return True
        if spec_v is not None and reg_v is not None and self._differs(spec_v, reg_v):
            msg = f"Assumption '{name}': the specification says {field} {spec_v!r} but the register ({rid}) says {reg_v!r}; change one of them."
            (self.warnings.append if self.allow_mismatch else problems.append)(msg)
        return False

    def _resolve_register(self, problems: list[str]) -> None:
        """Cross-check each assumption with its register record: a value missing from the
        specification is taken from the register; a value that differs stops the run (or warns with
        allow_register_mismatch). A group vector names one record per group: id: {micro: ASM-003, ...}."""
        if not self.register:
            return
        for name, a in self.assumptions.items():
            ids = a.get("id")
            if not ids:
                continue
            if isinstance(ids, dict):
                missing = [m for m in self.members if not ids.get(m)]
                if missing or set(ids) - set(self.members):
                    problems.append(f"Assumption '{name}' gives register ids by group; give one for each of {', '.join(self.members)} and no others.")
                    continue
                for m in self.members:
                    rec = self._register_record(name, ids[m], problems)
                    if rec is None:
                        continue
                    for field in ("value", "low", "high"):
                        current = a.get(field)
                        spec_v = current.get(m) if isinstance(current, dict) else current
                        if self._reconcile(name, ids[m], f"{field} for {m}", spec_v, rec.get(field), problems):
                            if not isinstance(current, dict):
                                a[field] = {g: current for g in self.members}
                            a[field][m] = rec.get(field)
                    for field in ("distribution", "unit"):
                        if self._reconcile(name, ids[m], field, a.get(field), rec.get(field), problems):
                            a[field] = rec.get(field)
                    for field in ("basis", "source_note", "status", "evidence", "category"):
                        if a.get(field) in (None, "", []) and rec.get(field) not in (None, ""):
                            a[field] = rec.get(field)
                continue
            rec = self._register_record(name, ids, problems)
            if rec is None:
                continue
            for field in ("value", "low", "high", "distribution", "unit"):
                if self._reconcile(name, ids, field, a.get(field), rec.get(field), problems):
                    a[field] = rec.get(field)
            for field in ("basis", "source_note", "status", "evidence", "category"):
                if a.get(field) in (None, "", []) and rec.get(field) not in (None, ""):
                    a[field] = rec.get(field)

    def _vector(self, value, name: str, field: str, problems: list[str]):
        """A scalar, or a group vector from a mapping member -> value (null means never: +inf)."""
        if isinstance(value, dict):
            if not self.members:
                problems.append(f"Assumption '{name}' gives {field} by group, but the specification defines no groups.")
                return None
            missing = [m for m in self.members if m not in value]
            extra = [k for k in value if k not in self.members]
            if missing or extra:
                problems.append(f"Assumption '{name}' {field}: groups {missing or ''} missing {extra or ''} unknown; give one value for each of {', '.join(self.members)}.")
                return None
            return np.array([math.inf if value[m] is None else float(value[m]) for m in self.members])
        if value is None:
            return None
        return float(value)

    def _prepare_assumption(self, name: str, a: dict, problems: list[str]) -> None:
        if a.get("series") is not None:
            series = a["series"]
            missing = [y for y in self.years.tolist() if y not in {int(k) for k in series}]
            if missing:
                problems.append(f"Assumption '{name}' gives a series without {', '.join(map(str, missing[:5]))}: give a value for every appraisal year.")
                return
            a["value"] = float(series[str(self.start_year)] if str(self.start_year) in series else series[self.start_year])
            self.series = getattr(self, "series", {})
            self.series[name] = np.array([float(series.get(str(y), series.get(y))) for y in self.years.tolist()])
        if a.get("value") is None and a.get("values") is None:
            if "value" in a and a.get("unit") and "calendar" in str(a.get("unit")):
                a["value"] = math.inf
            else:
                problems.append(f"Assumption '{name}' has no value.")
                return
        try:
            unit = parse_unit(a.get("unit"))
        except UnitError as exc:
            problems.append(f"Assumption '{name}': {exc}")
            return
        unit_text = str(a.get("unit")).lower()
        prices = a.get("prices", "real")
        if prices not in ("real", "nominal"):
            problems.append(f"Assumption '{name}': prices must be 'real' or 'nominal'.")
        if ("nominal" in unit_text or "current prices" in unit_text) and prices == "real":
            problems.append(f"Assumption '{name}': the unit says nominal or current prices but the assumption is marked real; set prices: nominal (and give an inflation index) or correct the unit.")
        if unit.money_exponent() and a.get("price_year") not in (None, self.price_base_year) and not (self.spec.get("inflation")):
            problems.append(f"Assumption '{name}' is in {a.get('price_year')} prices but the model's price base is {self.price_base_year} and no inflation index is given to rebase it.")
        if unit.money_exponent() and prices == "nominal" and not a.get("price_year"):
            problems.append(f"Assumption '{name}' is a nominal amount with no 'price_year': say which year's prices it is in, so it can be rebased to {self.price_base_year} prices.")
        if unit.money_exponent() and unit.currency() not in (None, self.spec.get("currency")):
            problems.append(f"Assumption '{name}' is in {unit.currency()} but the model is in {self.spec.get('currency')}; convert it at a stated exchange rate first.")
        value = self._vector(a.get("value"), name, "value", problems)
        low = self._vector(a.get("low"), name, "low", problems)
        high = self._vector(a.get("high"), name, "high", problems)
        kind = a.get("distribution") or ("point" if low is None or high is None else "triangular")
        if kind != "point" and (low is None or high is None) and kind not in ("normal", "lognormal", "discrete"):
            problems.append(f"Assumption '{name}' has a {kind} distribution but no low and high.")
            return
        scale = unit.scale
        if a.get("price_year") not in (None, self.price_base_year) and unit.money_exponent():
            self._pending_rebase = getattr(self, "_pending_rebase", []) + [name]
        d = Dist(kind, value, low, high, sd=a.get("sd"), interval=float(a.get("interval", 0.9)), values=a.get("values"),
                 probabilities=a.get("probabilities"), bounds=tuple(a["bounds"]) if a.get("bounds") else None)
        if kind == "point" and (low is not None or high is not None):
            pass  # ranges on a point assumption feed the one-way sensitivity only
        probs = d.problems(f"Assumption '{name}'")
        if low is not None and high is not None and kind == "point":
            lo, hi, v = np.atleast_1d(low), np.atleast_1d(high), np.atleast_1d(value)
            if np.any(lo > hi) or np.any(v < lo) or np.any(v > hi):
                probs.append(f"Assumption '{name}': the value must lie between low and high.")
        problems.extend(probs)
        if a.get("basis") not in ("evidence", "expert_judgement", "client", "convention"):
            self.warnings.append(f"Assumption '{name}' has no basis (evidence, expert_judgement, client or convention).")
        if a.get("basis") == "evidence" and not a.get("evidence"):
            self.warnings.append(f"Assumption '{name}' has basis 'evidence' but names no evidence ids.")
        if not a.get("source_note"):
            self.warnings.append(f"Assumption '{name}' has no source note.")
        if not a.get("id"):
            self.warnings.append(f"Assumption '{name}' has no register id: every number in an appraisal is traced to an assumptions record.")
        self.dists[name] = d
        self.units[name] = unit
        if "calendar" in unit_text:
            self.calendar_names.add(name)
        # values are held in base units inside the model
        if scale != 1.0:
            self.dists[name] = Dist(kind, None if value is None else np.asarray(value) * scale, None if low is None else np.asarray(low) * scale,
                                    None if high is None else np.asarray(high) * scale, sd=None if a.get("sd") is None else float(a["sd"]) * scale,
                                    interval=d.interval, values=None if d.values is None else [v * scale for v in d.values], probabilities=d.probabilities,
                                    bounds=None if d.bounds is None else tuple(None if b is None else b * scale for b in d.bounds))

    def _check_line(self, ln: dict, seen: set, problems: list[str]) -> None:
        name = ln.get("name")
        if not name or name in seen:
            problems.append(f"A line has a missing or repeated name ({name!r}).")
            return
        seen.add(name)
        if ln.get("kind") not in ("benefit", "cost"):
            problems.append(f"Line '{name}': kind must be 'benefit' or 'cost'.")
        if not ln.get("bearer"):
            problems.append(f"Line '{name}' needs a 'bearer': who receives the benefit or pays the cost (government, firms, households...).")
        if ln.get("transfer_from") and ln.get("transfer_to"):
            problems.append(f"Line '{name}': give transfer_from or transfer_to, not both.")
        if (ln.get("transfer_from") or ln.get("transfer_to")) == ln.get("bearer") and ln.get("bearer"):
            problems.append(f"Line '{name}': a transfer between a party and itself is not a transfer.")
        if not ln.get("formula") and ln.get("formula") != 0:
            problems.append(f"Line '{name}' has no formula.")
        try:
            u = parse_unit(ln.get("unit", self.spec.get("unit")))
            if not is_money_flow(u, self.spec.get("currency", "")):
                problems.append(f"Line '{name}': its unit '{ln.get('unit')}' is not a money amount in {self.spec.get('currency')}.")
        except UnitError as exc:
            problems.append(f"Line '{name}': {exc}")
        for code in ln.get("worlds") or []:
            if code not in [CF] + [o.get("code") for o in self.spec.get("options") or []]:
                problems.append(f"Line '{name}' names world '{code}', which is neither CF nor an option code.")
        if ln.get("impact_dimension") and ln["impact_dimension"] not in IMPACT_DIMENSIONS:
            problems.append(f"Line '{name}': impact_dimension '{ln['impact_dimension']}' is not in the state schema's list.")
        ob = ln.get("optimism_bias")
        if ob:
            if isinstance(ob, str):
                if ob not in self.assumptions:
                    problems.append(f"Line '{name}': optimism bias '{ob}' is not an assumption.")
                elif ob in self.dists:
                    adj = np.asarray(self.dists[ob].central(), float)
                    if not self.units[ob].dimensionless or np.any(adj < 0) or (ln.get("kind") == "benefit" and np.any(adj >= 1)):
                        problems.append(f"Line '{name}': optimism bias '{ob}' must be a fraction (an uplift on a cost, a reduction below 1 on a benefit).")
            elif ln.get("kind") != "cost":
                problems.append(f"Line '{name}': the Green Book table covers costs and durations only; adjust a benefit with an assumption holding the reduction, from the client's evidence of past forecast errors.")
            elif isinstance(ob, dict) and ob.get("type") not in fivecase.OPTIMISM_BIAS:
                problems.append(f"Line '{name}': optimism bias type '{ob.get('type')}' is not one of {', '.join(fivecase.OPTIMISM_BIAS)}.")

    def _prepare_discounting(self, problems: list[str]) -> None:
        d = self.spec.get("discounting") or {}
        self.rate_name = None
        kind = d.get("schedule", "flat" if d.get("rate") else None)
        if kind is None:
            problems.append("'discounting' is missing: name a schedule (green_book_2026, eu_br_toolbox_2025, omb_a4_2003_7pct...) or a flat 'rate' assumption.")
            return
        if kind == "flat":
            rn = d.get("rate")
            if rn not in self.assumptions:
                problems.append("Flat discounting needs 'rate': the name of the discount-rate assumption.")
                return
            u = self.units.get(rn)
            if u is not None and not u.dimensionless:
                problems.append(f"The discount rate '{rn}' must be a fraction a year, not '{self.assumptions[rn].get('unit')}'.")
            if "nominal" in str(self.assumptions[rn].get("unit", "")).lower():
                problems.append("The discount rate is nominal but the model is in real prices: use a real rate.")
            self.rate_name = rn
            self.schedule = None
            self.schedule_info = {"name": "flat", "rate_assumption": rn, "source": self.assumptions[rn].get("source_note", ""), "status": "engagement assumption"}
        elif kind == "stepped":
            try:
                self.schedule = discounting.stepped_schedule(d.get("steps") or [], d.get("source", "engagement assumption"))
                self.schedule_info = self.schedule.describe()
            except (ValueError, KeyError) as exc:
                problems.append(f"Stepped discounting: {exc}")
        else:
            try:
                self.schedule, warns = discounting.resolve(kind)
                self.warnings.extend(warns)
                self.schedule_info = self.schedule.describe()
            except ValueError as exc:
                problems.append(str(exc))
                return
            last = self.T - 1 + (self.start_year - self.pv_year)
            if self.schedule.max_year and last > self.schedule.max_year:
                self.warnings.append(f"The horizon reaches year {last}; {self.schedule.source} treats discounting beyond year {self.schedule.max_year} as not meaningful: add other analysis for those years.")

    def _prepare_inflation(self, problems: list[str]) -> None:
        infl = self.spec.get("inflation") or {}
        self.inflation = None
        if not infl:
            return
        years = list(range(min(self.price_base_year, self.pv_year), self.start_year + self.T))
        for a in self.assumptions.values():
            if a.get("price_year"):
                years.append(int(a["price_year"]))
        try:
            if infl.get("index"):
                self.inflation = price_index(self.price_base_year, years, index=infl["index"])
            elif infl.get("rate") in self.assumptions:
                rate = self.dists[infl["rate"]].central()
                self.inflation = price_index(self.price_base_year, years, rate=float(np.asarray(rate)))
            else:
                problems.append("'inflation' needs 'index' (year: level) or 'rate' (an assumption name).")
                return
        except PriceBasisError as exc:
            problems.append(str(exc))
            return
        for name in getattr(self, "_pending_rebase", []):
            a = self.assumptions[name]
            factor = self.inflation[self.price_base_year] / self.inflation[int(a["price_year"])]
            d = self.dists[name]
            self.dists[name] = Dist(d.kind, None if d.value is None else np.asarray(d.value) * factor, None if d.low is None else np.asarray(d.low) * factor,
                                    None if d.high is None else np.asarray(d.high) * factor, d.sd, d.interval, d.values, d.probabilities, d.lam, d.bounds)
            self.warnings.append(f"Assumption '{name}' was rebased from {a['price_year']} to {self.price_base_year} prices (factor {factor:.4f}).")

    def _prepare_correlations(self, problems: list[str]) -> None:
        pairs = self.spec.get("correlations") or []
        self.corr = None
        if not pairs:
            return
        names: list[str] = []
        for p in pairs:
            for n in p.get("between") or []:
                if n not in self.assumptions:
                    problems.append(f"A correlation names '{n}', which is not an assumption.")
                elif self.dists.get(n) is not None and self.dists[n].kind == "point":
                    problems.append(f"A correlation names '{n}', which has no distribution (it is a point value).")
                elif n not in names:
                    names.append(n)
        if problems:
            return
        m = np.eye(len(names))
        for p in pairs:
            a, b = p["between"]
            i, j = names.index(a), names.index(b)
            m[i, j] = m[j, i] = float(p.get("rank", p.get("rho")))
        from .uncertainty import check_correlation

        problems.extend(check_correlation(m, names))
        self.corr = {"names": names, "matrix": m.tolist()}

    def _unused_check(self) -> None:
        used = set()
        for ln in self.lines + self.outcomes:
            used |= names_in(ln.get("formula"))
        for c in self.components:
            for v in (c.get("params") or {}).values():
                used |= names_in(v)
        for w in self.worlds:
            for k, v in (self.world_spec[w].get("set") or {}).items():
                used.add(k)
                if isinstance(v, str):
                    used.add(v)
        if self.rate_name:
            used.add(self.rate_name)
        d = self.spec.get("distribution") or {}
        used |= {d.get("population"), d.get("income"), (self.spec.get("inflation") or {}).get("rate")}
        unused = [n for n in self.assumptions if n not in used]
        if unused:
            self.warnings.append("Assumptions defined but not used: " + ", ".join(unused) + ".")

    # ------------------------------------------------------------------------------ values
    def _shape(self, v, R: int) -> np.ndarray:
        """Broadcast a value (scalar, group vector, run draws) to (R, G or 1, 1)."""
        a = np.asarray(v, dtype=float)
        if a.ndim == 0:
            return np.full((R, 1, 1), float(a))
        if a.ndim == 1 and a.shape[0] == self.G and self.members:
            return np.broadcast_to(a.reshape(1, self.G, 1), (R, self.G, 1)).copy()
        if a.ndim == 1 and a.shape[0] == R:
            return a.reshape(R, 1, 1)
        if a.ndim == 2 and a.shape == (R, self.G):
            return a.reshape(R, self.G, 1)
        raise ValueError(f"cannot shape a value of shape {a.shape}")

    def _series_value(self, name: str) -> np.ndarray:
        s = self.series[name] * self.units[name].scale
        if self.assumptions[name].get("prices") == "nominal" and self.units[name].money_exponent():
            if self.inflation is None:
                raise SpecError([f"Assumption '{name}' is a nominal series but no inflation index is given."])
            s = s / np.array([self.inflation[int(y)] for y in self.years.tolist()])
        return s.reshape(1, 1, -1)

    def central_values(self, R: int = 1) -> dict[str, np.ndarray]:
        out = {}
        for name, d in self.dists.items():
            if name in getattr(self, "series", {}):
                out[name] = np.broadcast_to(self._series_value(name), (R, 1, self.T)).copy()
            else:
                out[name] = self._shape(d.central(), R)
        return out

    def drawn_values(self, R: int) -> tuple[dict[str, np.ndarray], dict]:
        draws, report = draw_inputs({k: v for k, v in self.dists.items() if k not in getattr(self, "series", {})}, R, int(self.seed), self.corr)
        out = self.central_values(R)
        for name, arr in draws.items():
            out[name] = self._shape(arr, R)
        return out, report

    # ------------------------------------------------------------------------------ evaluation
    def _unit_of(self, name: str) -> Unit:
        return Unit(self.units[name].dims, 1.0)

    def _world_env(self, world: str, values: dict, R: int) -> dict[str, Q]:
        env = {name: Q(values[name], self._unit_of(name)) for name in values}
        for key, val in (self.world_spec[world].get("set") or {}).items():
            if isinstance(val, str):
                env[key] = Q(values[val], self._unit_of(val))
            else:
                problems: list[str] = []
                vec = self._vector(val, key, f"set by {world}", problems)
                if problems:
                    raise SpecError(problems)
                arr = np.asarray(math.inf if vec is None else vec, float) * (1.0 if vec is None else self.units[key].scale)
                env[key] = Q(self._shape(arr, R), self._unit_of(key))
        return env

    def _component_params(self, comp: dict, module, ev: Evaluator, where: str) -> tuple[dict, dict]:
        model_opt = (comp.get("options") or {}).get("model", "bass") if comp.get("model") == "adoption" else None
        params, units = {}, {}
        given = comp.get("params") or {}
        unknown = [k for k in given if k not in module.PARAMS]
        if unknown:
            raise SpecError([f"{where}: unknown parameter(s) {', '.join(unknown)}; {comp.get('model')} takes {', '.join(module.PARAMS)}."])
        for pname, meta in module.PARAMS.items():
            if meta.get("models") and model_opt not in meta["models"]:
                continue
            formula = given.get(pname, meta["default"])
            if formula is None and meta["default"] is None and pname not in given:
                if pname in ("population", "turnover_per_firm", "capacity"):
                    continue
                raise SpecError([f"{where}: parameter '{pname}' is required ({meta['doc']})."])
            if formula is None:
                continue
            q = ev.evaluate(formula, f"{where} parameter '{pname}'") if not (isinstance(formula, float) and math.isinf(formula)) else Q(math.inf, ONE)
            expected = meta.get("unit")
            if expected and expected not in ("number", "calendar year"):
                exp_unit = parse_unit(expected.replace("money", self.spec["currency"]))
                if not q.unit.same_dims(Unit(exp_unit.dims, 1.0)):
                    raise SpecError([f"{where}: parameter '{pname}' should be in {expected.replace('money', self.spec['currency'])} but its formula gives '{q.unit.describe()}'."])
            elif expected in ("number", "calendar year") and not q.unit.dimensionless:
                raise SpecError([f"{where}: parameter '{pname}' should be a plain number ({expected}) but its formula gives '{q.unit.describe()}'."])
            params[pname] = q.arr()
            units[pname] = q.unit
        return params, units

    def _output_unit(self, text: str, units: dict, comp: dict) -> Unit:
        money = Unit(((self.spec["currency"], 1),), 1.0)
        if text == "money":
            return money
        if text in ("fraction", "number"):
            return ONE
        if text.startswith("same:"):
            return units.get(text[5:], ONE)
        return Unit(parse_unit(text).dims, 1.0)

    def evaluate(self, values: dict, R: int, *, risk_mode: str = "expected", risk_draws: dict | None = None, keep: bool = False, record_checks: str | None = None) -> dict:
        """Evaluate every world. Returns {world: {"lines": {name: (R, G, T)}, "outcomes": {...}, "components": {...}}}."""
        result = {}
        money_scale = self.money_unit.scale
        for world in self.worlds:
            env = self._world_env(world, values, R)
            comps: dict[str, dict[str, Q]] = {}
            ev = Evaluator(env, comps, self.t_arr, self.year_arr, never=self.calendar_names)
            for comp in self.components:
                module = COMPONENTS[comp["model"]]
                where = f"Component '{comp['name']}' ({'counterfactual' if world == CF else 'option ' + world})"
                params, units = self._component_params(comp, module, ev, where)
                opts = dict(comp.get("options") or {})
                outputs, checks = module.component(params, self.t_arr, self.year_arr, opts)
                comps[comp["name"]] = {}
                for oname, (arr, utext) in outputs.items():
                    utext = {"adopters": "same:population", "new_adopters": "same:population", "population": "same:population"}.get(oname, utext) if comp["model"] == "adoption" else utext
                    if comp["model"] == "stock_flow" and oname in ("stock", "end", "served"):
                        utext = "same:arrivals"
                    if comp["model"] == "behaviour" and oname in ("quantity_after", "quantity_change"):
                        utext = "same:quantity"
                    unit = self._output_unit(utext, units, comp)
                    comps[comp["name"]][oname] = Q(np.asarray(arr, float), unit)
                if record_checks:
                    for name, ok, detail in checks["items"]:
                        label = f"{comp['name']}: {name} ({'counterfactual' if world == CF else 'option ' + world})"
                        if record_checks == "central":
                            _check(self.checks, label, ok, detail, level="warn" if "check" in detail or "expect" in detail else "fail")
                        elif not ok:
                            _check(self.checks, label + " in every Monte Carlo run", False, detail + " (in at least one run)", level="warn")
            lines = {}
            for ln in self.lines:
                restricted = ln.get("worlds")
                if restricted and world not in restricted:
                    lines[ln["name"]] = np.zeros((R, 1, self.T))
                    continue
                q = ev.evaluate(ln["formula"], f"Line '{ln['name']}'")
                if not is_money_flow(Unit(q.unit.dims, 1.0), self.spec["currency"]):
                    raise SpecError([f"Line '{ln['name']}': its formula gives '{q.unit.describe()}', not an amount of {self.spec['currency']}. Multiply per-unit amounts by the number of units."])
                arr = np.broadcast_to(q.arr(), np.broadcast_shapes(q.arr().shape, (R, 1, self.T))).astype(float) / money_scale
                if ln.get("prices") == "nominal":
                    if self.inflation is None:
                        raise SpecError([f"Line '{ln['name']}' is in nominal prices but no inflation index is given."])
                    arr = arr / np.array([self.inflation[int(y)] for y in self.years.tolist()]).reshape(1, 1, -1)
                ob = ln.get("optimism_bias")
                if ob:
                    if isinstance(ob, str):   # an uplift on a cost, a reduction on a benefit (Green Book 2026)
                        arr = arr * ((1.0 - env[ob].arr()) if ln.get("kind") == "benefit" else (1.0 + env[ob].arr()))
                    else:
                        arr = arr * (1.0 + fivecase.optimism_bias(ob["type"], float(ob.get("mitigation", 0.0)), ob.get("measure"))["uplift"])
                lines[ln["name"]] = arr
                res = ln.get("residual")
                if res:
                    life = res.get("useful_life")
                    life_v = env[life].arr() if isinstance(life, str) else np.asarray(float(life))
                    used = (self.T - np.arange(self.T)).reshape(1, 1, -1)
                    remaining = np.clip(1.0 - used / life_v, 0.0, 1.0)
                    value = (arr * remaining).sum(axis=2, keepdims=True)
                    rv = np.zeros_like(arr)
                    rv[..., -1:] = value
                    lines[ln["name"] + "__residual"] = rv
            for risk in self.risks:
                rname = "risk__" + risk["name"]
                if risk.get("options") and world not in risk["options"]:
                    lines[rname] = np.zeros((R, 1, self.T))
                    continue
                years = risk.get("years") or [risk.get("year", self.start_year)]
                mask = np.isin(self.years, years).astype(float).reshape(1, 1, -1) / max(1, len(years))
                if risk_mode == "events" and risk_draws is not None:
                    amount = risk_draws[risk["name"]].reshape(R, 1, 1)
                else:
                    from .risk import impact_dist, probability_of

                    amount = np.full((R, 1, 1), probability_of(risk) * float(np.mean(impact_dist(risk).mean())))
                lines[rname] = amount * mask
            outs = {}
            for oc in self.outcomes:
                q = ev.evaluate(oc["formula"], f"Outcome '{oc['name']}'")
                outs[oc["name"]] = np.broadcast_to(q.arr(), np.broadcast_shapes(q.arr().shape, (R, 1, self.T))).astype(float)
            result[world] = {"lines": lines, "outcomes": outs, "components": comps if keep else {}}
        return result

    # ------------------------------------------------------------------------------ metrics
    def line_meta(self) -> dict[str, dict]:
        meta = {}
        for ln in self.lines:
            meta[ln["name"]] = ln
            if ln.get("residual"):
                meta[ln["name"] + "__residual"] = {**ln, "name": ln["name"] + "__residual", "kind": "benefit" if ln["kind"] == "cost" else "cost",
                                                    "label": "Residual value: " + str(ln.get("label", ln["name"])),
                                                    "label_ar": ("القيمة المتبقية: " + ln["label_ar"]) if ln.get("label_ar") else None, "residual": None, "optimism_bias": None}
        for r in self.risks:
            meta["risk__" + r["name"]] = {"name": "risk__" + r["name"], "kind": "cost", "bearer": r.get("bearer", "government"), "label": "Risk: " + str(r.get("label", r["name"])),
                                          "label_ar": ("مخاطر: " + r["label_ar"]) if r.get("label_ar") else None, "impact_dimension": r.get("impact_dimension")}
        return meta

    def discount_factors(self, values: dict, R: int) -> np.ndarray:
        k = self.start_year - self.pv_year
        n = self.T + k
        if self.rate_name:
            rate = values[self.rate_name].reshape(R, -1)[:, :1]
            df = discounting.factors_from_rates(np.broadcast_to(rate, (R, n)))
        else:
            df = discounting.factors(n, self.schedule).reshape(1, -1)
        return df[:, k:]

    def metrics(self, worlds: dict, df: np.ndarray, R: int) -> dict:
        meta = self.line_meta()
        out = {}
        dist = self.spec.get("distribution") or {}
        dparty = dist.get("party")
        for code in self.worlds[1:]:
            social = np.zeros(R)
            pvb = np.zeros(R)
            pvc = np.zeros(R)
            net_flow = np.zeros((R, self.T))
            parties: dict[str, np.ndarray] = {}
            party_flows: dict[str, np.ndarray] = {}
            lines = {}
            group_net = np.zeros((R, self.G))
            group_cost = np.zeros((R, self.G))
            group_benefit = np.zeros((R, self.G))
            for name, m in meta.items():
                inc = worlds[code]["lines"][name] - worlds[CF]["lines"][name]
                if inc.shape[1] == 1 and self.G > 1:
                    group_detail = False
                else:
                    group_detail = inc.shape[1] == self.G and self.G > 1
                flow = inc.sum(axis=1)
                pv = (flow * df).sum(axis=1)
                sign = 1.0 if m["kind"] == "benefit" else -1.0
                transfer = bool(m.get("transfer_from") or m.get("transfer_to"))
                lines[name] = {"pv": pv, "flow": flow, "signed_pv": sign * pv, "transfer": transfer}
                if not transfer:
                    social += sign * pv
                    net_flow += sign * flow
                    if sign > 0:
                        pvb += pv
                    else:
                        pvc += pv
                bearer = m["bearer"]
                parties[bearer] = parties.get(bearer, 0.0) + sign * pv
                party_flows[bearer] = party_flows.get(bearer, 0.0) + sign * flow
                counter = m.get("transfer_from") or m.get("transfer_to")
                if counter:
                    parties[counter] = parties.get(counter, 0.0) - sign * pv
                    party_flows[counter] = party_flows.get(counter, 0.0) - sign * flow
                if dparty and not group_detail and dparty in (bearer, counter) and self.G > 1 and np.any(np.abs(pv) > 0):
                    self._ungrouped.add(name)
                if dparty and group_detail:
                    pvg = (inc * df[:, None, :]).sum(axis=2)
                    if bearer == dparty:
                        group_net += sign * pvg
                        if sign > 0:
                            group_benefit += pvg
                        else:
                            group_cost += pvg
                    if counter == dparty:
                        group_net -= sign * pvg
                        if sign > 0:
                            group_cost += pvg
                        else:
                            group_benefit += pvg
            entry = {"npsv": social, "pv_benefits": pvb, "pv_costs": pvc, "net_flow": net_flow, "df": df, "parties": parties, "party_flows": party_flows,
                     "lines": lines, "group_net": group_net, "group_cost": group_cost, "group_benefit": group_benefit}
            if self.outcomes:
                entry["outcomes"] = {oc["name"]: ((worlds[code]["outcomes"][oc["name"]] - worlds[CF]["outcomes"][oc["name"]]).sum(axis=1) * (df if oc.get("discount", True) else 1.0)).sum(axis=1) for oc in self.outcomes}
            out[code] = entry
        return out

    # ------------------------------------------------------------------------------ sensitivity machinery
    def _uncertain(self) -> list[str]:
        out = []
        for name, d in self.dists.items():
            if name in getattr(self, "series", {}):
                continue
            if d.low is not None and d.high is not None and not np.allclose(np.asarray(d.low, float), np.asarray(d.high, float)):
                out.append(name)
            elif d.kind in ("normal", "lognormal", "discrete"):
                out.append(name)
        return out

    def _range(self, name: str) -> tuple[np.ndarray, np.ndarray]:
        d = self.dists[name]
        if d.low is not None and d.high is not None:
            return np.asarray(d.low, float), np.asarray(d.high, float)
        if d.kind == "discrete":
            return np.asarray(min(d.values), float), np.asarray(max(d.values), float)
        v = np.asarray(d.value, float)
        sd = d._sd(v, None, None, d.kind == "lognormal") if d.sd is not None else None
        if d.kind == "normal" and sd is not None:
            return v - 1.645 * sd, v + 1.645 * sd
        if d.kind == "lognormal" and sd is not None:
            return v * np.exp(-1.645 * sd), v * np.exp(1.645 * sd)
        return v, v

    def _batch(self, settings: list[dict]) -> dict:
        """Deterministic evaluation of len(settings) cases at once; each setting maps assumption -> value
        (base units; scalar or group vector). Returns metrics with arrays of length R."""
        R = len(settings)
        vals = self.central_values(R)
        for i, st in enumerate(settings):
            for name, v in st.items():
                arr = np.asarray(v, float)
                vals[name][i] = arr.reshape(-1, 1) if arr.ndim == 1 else arr
        worlds = self.evaluate(vals, R)
        return self.metrics(worlds, self.discount_factors(vals, R), R)

    def _tornado(self, base: dict) -> dict:
        names = self._uncertain()
        if not names:
            return {}
        settings = []
        for n in names:
            lo, hi = self._range(n)
            settings += [{n: lo}, {n: hi}]
        m = self._batch(settings)
        out = {}
        for code in self.worlds[1:]:
            rows = []
            for i, n in enumerate(names):
                lo_v, hi_v = float(m[code]["npsv"][2 * i]), float(m[code]["npsv"][2 * i + 1])
                rows.append({"assumption": n, "id": self.assumptions[n].get("id"), "label": self.assumptions[n].get("label", n),
                             "label_ar": self.assumptions[n].get("label_ar"), "low_input": self._display_input(n, "low"), "high_input": self._display_input(n, "high"),
                             "central_input": self.assumptions[n].get("value"), "unit": self.assumptions[n].get("unit"),
                             "npsv_at_low": lo_v, "npsv_at_high": hi_v, "swing": abs(hi_v - lo_v), "base": float(base[code]["npsv"][0])})
            rows.sort(key=lambda r: -r["swing"])
            out[code] = rows
        return out

    def _display_input(self, name: str, which: str):
        a = self.assumptions[name]
        v = a.get(which if which in ("low", "high") else "value")
        if v is None and self.dists[name].kind in ("normal", "lognormal"):
            lo, hi = self._range(name)
            v = (lo if which == "low" else hi) / self.units[name].scale
            v = v.tolist() if isinstance(v, np.ndarray) and v.ndim else float(v)
        return v

    def _settings(self, name: str, xs, central, group: bool) -> list[dict]:
        return [{name: (central * x) if group else x} for x in xs]

    def _search_grid(self, name: str, central, group: bool, ranges: list[tuple[float, float]]):
        """Evaluate a grid of 81 values over the first range that the model can evaluate everywhere."""
        last = None
        for a, b in ranges:
            if not (np.isfinite(a) and np.isfinite(b)) or b <= a:
                continue
            xs = np.linspace(a, b, 81)
            try:
                return xs, self._batch(self._settings(name, xs, central, group)), (a, b)
            except (FormulaError, ValueError, FloatingPointError) as exc:
                last = exc
        return None, None, last

    def _refine(self, name: str, f, central, group: bool, xs, ys, ref: float) -> dict | None:
        """Bisect the sign change nearest the central value; verify that it really changes sign."""
        crossings = [i for i in range(len(xs) - 1) if ys[i] == 0 or ys[i] * ys[i + 1] < 0]
        if not crossings:
            return None
        i = min(crossings, key=lambda j: abs(xs[j] - ref))
        a, b = float(xs[i]), float(xs[i + 1])
        fa, fb = float(ys[i]), float(ys[i + 1])
        for _ in range(3):
            fine = np.linspace(a, b, 41)
            fy = f(self._batch(self._settings(name, fine, central, group)))
            j = next((k for k in range(len(fine) - 1) if fy[k] == 0 or fy[k] * fy[k + 1] < 0), None)
            if j is None:
                break
            a, b, fa, fb = float(fine[j]), float(fine[j + 1]), float(fy[j]), float(fy[j + 1])
        verified = fa == 0 or fb == 0 or fa * fb < 0
        return {"value": 0.5 * (a + b), "bracket": [a, b], "values_at_bracket": [fa, fb], "verified_sign_change": bool(verified)}

    def _switching(self, central_metrics: dict) -> dict:
        names = self._uncertain()
        extra = ((self.spec.get("method") or {}).get("sensitivity") or {}).get("switching_assumptions") or []
        names += [n for n in extra if n in self.assumptions and n not in names]
        out: dict = {code: [] for code in self.worlds[1:]}
        order = sorted(self.worlds[1:], key=lambda c: -float(central_metrics[c]["npsv"][0]))
        best, second = (order + [None])[:2]
        out["break_even"] = []
        for n in names:
            d = self.dists[n]
            central = np.asarray(d.central(), float)
            group = central.ndim == 1 and central.size > 1
            lo, hi = self._range(n)
            if group:
                with np.errstate(divide="ignore", invalid="ignore"):
                    ratios = np.concatenate([np.atleast_1d(lo / central), np.atleast_1d(hi / central)])
                ratios = ratios[np.isfinite(ratios)]
                span_lo, span_hi = (float(ratios.min()), float(ratios.max())) if ratios.size else (0.5, 1.5)
                c0 = 1.0
            else:
                span_lo, span_hi, c0 = float(np.min(lo)), float(np.max(hi)), float(central)
            width = max(span_hi - span_lo, abs(c0) * 0.5, 1e-9)
            unit = self.units[n]
            positive = group or (span_lo >= 0 and c0 >= 0)
            fraction = unit.dimensionless and not group and span_lo >= 0 and span_hi <= 1
            wide_lo = span_lo - 2 * width
            if positive:
                wide_lo = max(wide_lo, 0.0 if not fraction else 0.0)
            wide_hi = span_hi + 2 * width
            if fraction:
                wide_hi = min(wide_hi, 1.0)
            if d.bounds:
                if d.bounds[0] is not None:
                    wide_lo = max(wide_lo, d.bounds[0])
                if d.bounds[1] is not None:
                    wide_hi = min(wide_hi, d.bounds[1])
            mid_lo = max(span_lo - 0.5 * width, span_lo * 0.25 if positive and span_lo > 0 else span_lo - 0.5 * width)
            ranges = [(wide_lo, wide_hi), (mid_lo, span_hi + 0.5 * width), (span_lo, span_hi)]
            xs, grid, used = self._search_grid(n, central, group, ranges)
            scale = 1.0 if group else unit.scale
            if xs is None:
                for code in self.worlds[1:]:
                    out[code].append({"assumption": n, "id": self.assumptions[n].get("id"), "label": self.assumptions[n].get("label", n),
                                      "label_ar": self.assumptions[n].get("label_ar"), "switching_value": None,
                                      "note": f"Not searched: the model cannot be evaluated across the range ({used})."})
                continue
            a, b = used
            for code in self.worlds[1:]:
                f = (lambda m, c=code: m[c]["npsv"])
                root = self._refine(n, f, central, group, xs, f(grid), c0)
                row = {"assumption": n, "id": self.assumptions[n].get("id"), "label": self.assumptions[n].get("label", n), "label_ar": self.assumptions[n].get("label_ar"),
                       "searched": [a / scale, b / scale], "as": "multiplier on every group" if group else "value"}
                if root is None:
                    row.update({"switching_value": None, "note": "The net present value keeps its sign over the whole range searched."})
                else:
                    sv = root["value"] / scale
                    row.update({"switching_value": sv, "verified_sign_change": root["verified_sign_change"],
                                "within_stated_range": bool(span_lo <= root["value"] <= span_hi),
                                "change_from_central": (root["value"] - c0) / c0 if c0 else None})
                out[code].append(row)
            if best and second:
                f = (lambda m: m[best]["npsv"] - m[second]["npsv"])
                root = self._refine(n, f, central, group, xs, f(grid), c0)
                if root is not None:
                    out["break_even"].append({"assumption": n, "id": self.assumptions[n].get("id"), "label": self.assumptions[n].get("label", n),
                                              "label_ar": self.assumptions[n].get("label_ar"), "between": [best, second], "value": root["value"] / scale,
                                              "as": "multiplier on every group" if group else "value", "verified_sign_change": root["verified_sign_change"],
                                              "within_stated_range": bool(span_lo <= root["value"] <= span_hi)})
        # lines: the proportional change in one line's present value that sets the net present value to zero
        for code in self.worlds[1:]:
            npsv = float(central_metrics[code]["npsv"][0])
            rows = []
            for name, ln in central_metrics[code]["lines"].items():
                if ln["transfer"]:
                    continue
                spv = float(ln["signed_pv"][0])
                if spv == 0:
                    continue
                rows.append({"line": name, "signed_pv": spv, "proportional_change_to_switch": cbam.switching_value_of_line(npsv, spv)})
            rows.sort(key=lambda r: abs(r["proportional_change_to_switch"]) if r["proportional_change_to_switch"] is not None else math.inf)
            out.setdefault("lines", {})[code] = rows
        return out

    def _scenarios(self) -> list[dict]:
        scs = self.spec.get("scenarios") or []
        if not scs:
            return []
        settings = []
        for sc in scs:
            st = {}
            for key, val in (sc.get("set") or {}).items():
                problems: list[str] = []
                vec = self._vector(val, key, f"scenario {sc.get('name')}", problems)
                if problems:
                    raise SpecError(problems)
                st[key] = np.asarray(vec, float) * self.units[key].scale
            settings.append(st)
        m = self._batch(settings)
        out = []
        for i, sc in enumerate(scs):
            npsv = {code: float(m[code]["npsv"][i]) for code in self.worlds[1:]}
            ranking = sorted(npsv, key=lambda c: -npsv[c])
            out.append({"name": sc.get("name"), "label": sc.get("label", sc.get("name")), "label_ar": sc.get("label_ar"), "set": sc.get("set"), "npsv": npsv, "ranking": ranking})
        return out

    def _risk_draws(self, R: int) -> dict:
        from .risk import impact_dist, probability_of
        from .uncertainty import stream

        out = {}
        for r in self.risks:
            rng = stream(int(self.seed), "risk:" + r["name"])
            happens = rng.random(R) < probability_of(r)
            out[r["name"]] = happens * impact_dist(r).sample(R, rng)
        return out

    # ------------------------------------------------------------------------------ the run
    def run(self, runs: int | None = None) -> dict:
        method = self.spec.get("method") or {}
        mc_cfg = method.get("monte_carlo", {"runs": 10000})
        meta = self.line_meta()
        vals = self.central_values(1)
        worlds = self.evaluate(vals, 1, keep=True, record_checks="central")
        df = self.discount_factors(vals, 1)
        cen = self.metrics(worlds, df, 1)
        for code, m in cen.items():
            total = sum(float(np.asarray(v)[0]) for v in m["parties"].values())
            ok = abs(total - float(m["npsv"][0])) <= 1e-6 * max(1.0, abs(float(m["npsv"][0])))
            _check(self.checks, f"parties add up to the social net present value (option {code})", ok,
                   f"the parties' net present values sum to {total:.6g}, the social total is {float(m['npsv'][0]):.6g}: a transfer is not balanced")
        for name in sorted(self._ungrouped):
            self.warnings.append(f"Line '{name}' falls on the distribution party but is not split by group, so it is left out of the incidence by group.")
        self._horizon_check(cen)

        mc = None
        if mc_cfg:
            R = int(runs or mc_cfg.get("runs", 10000))
            mvals, draw_report = self.drawn_values(R)
            mworlds = self.evaluate(mvals, R, risk_mode="events", risk_draws=self._risk_draws(R), record_checks="mc")
            mm = self.metrics(mworlds, self.discount_factors(mvals, R), R)
            mc = {"runs": R, "seed": int(self.seed), "draws": {k: v for k, v in draw_report.items() if k not in ("seed", "runs")}, "options": {}}
            stack = np.vstack([mm[c]["npsv"] for c in self.worlds[1:]])
            best_idx = np.argmax(stack, axis=0)
            for i, code in enumerate(self.worlds[1:]):
                y = mm[code]["npsv"]
                summ = summarise(y)
                summ["convergence"] = convergence(y)
                summ["probability_best"] = float(np.mean(best_idx == i))
                cum = np.cumsum(mm[code]["net_flow"] * self.discount_factors(mvals, R), axis=1)
                summ["cumulative_bands"] = {f"p{p}": np.percentile(cum, p, axis=0).tolist() for p in (10, 25, 50, 75, 90)}
                summ["histogram"] = self._histogram(y)
                summ["fiscal"] = summarise(np.asarray(mm[code]["parties"].get("government", np.zeros(R)), float)) if "government" in mm[code]["parties"] else None
                summ["parties"] = {p: {k: v for k, v in summarise(np.asarray(v, float) * np.ones(R)).items() if k in ("mean", "p10", "p50", "p90")} for p, v in mm[code]["parties"].items()}
                summ["lines"] = {n: {k: v for k, v in summarise(l["signed_pv"]).items() if k in ("p10", "p50", "p90")} for n, l in mm[code]["lines"].items()}
                if self.G > 1 and (self.spec.get("distribution") or {}).get("party"):
                    summ["group_net"] = {self.members[g]: {k: float(np.percentile(mm[code]["group_net"][:, g], int(k[1:]))) for k in ("p10", "p50", "p90")} for g in range(self.G)}
                if not summ["convergence"]["converged"]:
                    self.warnings.append(f"Monte Carlo for option {code} has not converged at {R} runs: {summ['convergence'].get('reason') or 'run about ' + str(summ['convergence'].get('suggested_runs')) + ' runs'}.")
                mc["options"][code] = summ
            if draw_report.get("clipped"):
                for k, share in draw_report["clipped"].items():
                    self.warnings.append(f"{share:.1%} of the draws of '{k}' fell outside its bounds and were clipped; a bounded distribution (PERT, triangular) would represent it better.")
            if self.corr and draw_report.get("achieved_rank_correlation"):
                target = np.asarray(self.corr["matrix"])
                got = np.asarray(draw_report["achieved_rank_correlation"])
                _check(self.checks, "correlations achieved within 0.05 of their targets", bool(np.all(np.abs(target - got) <= 0.05)), "achieved rank correlations differ from the targets by more than 0.05")
            for code in self.worlds[1:]:
                if mc["options"][code]["convergence"]["converged"]:
                    _check(self.checks, f"Monte Carlo converged (option {code})", True)
                else:
                    _check(self.checks, f"Monte Carlo converged (option {code})", False, "standard errors above the limits; increase runs", level="warn")
        sens = method.get("sensitivity", {"tornado": True, "switching_values": True})
        tornado = self._tornado(cen) if sens.get("tornado", True) else {}
        switching = self._switching(cen) if sens.get("switching_values", True) else {}
        scenarios = self._scenarios()
        results = self._assemble(worlds, cen, mc, tornado, switching, scenarios, df, meta)
        return results

    @staticmethod
    def _thin(y: np.ndarray, keep: int = 2000) -> list[float]:
        ys = np.sort(np.asarray(y, float))
        if ys.size > keep:
            ys = ys[np.round(np.linspace(0, ys.size - 1, keep)).astype(int)]
        return [float(f"{v:.4g}") for v in ys]

    @staticmethod
    def _histogram(y: np.ndarray, bins: int = 30) -> dict:
        """Counts over 30 equal bins from the 0.5th to the 99.5th percentile; the outer bins hold the tails."""
        lo, hi = (float(v) for v in np.percentile(y, [0.5, 99.5]))
        if hi <= lo:
            lo, hi = lo - 0.5 * max(abs(lo), 1.0), hi + 0.5 * max(abs(hi), 1.0)
        edges = np.linspace(lo, hi, bins + 1)
        counts, _ = np.histogram(np.clip(y, lo, hi), bins=edges)
        return {"edges": edges.tolist(), "counts": counts.astype(int).tolist(), "note": "the outer bins include the 0.5 per cent of runs beyond each end"}

    def _horizon_check(self, cen: dict) -> None:
        for code, m in cen.items():
            flow = m["net_flow"][0]
            peak = float(np.max(np.abs(flow))) or 1.0
            if abs(float(flow[-1])) > 0.5 * peak and self.T < 60:
                self.warnings.append(f"Option {code}: the net flow in the last year is still {abs(float(flow[-1])) / peak:.0%} of its peak; effects continue past the horizon, so consider a residual value or a longer horizon, and say so.")

    # ------------------------------------------------------------------------------ results
    def _label(self, obj: dict, lang: str = "en") -> str:
        if lang == "ar":
            return obj.get("label_ar") or obj.get("name_ar") or obj.get("label") or obj.get("name") or ""
        return obj.get("label") or obj.get("name") or ""

    def _ids_for(self, names: set[str]) -> list[str]:
        ids = []
        for n in sorted(names):
            a = self.assumptions.get(n)
            if not a:
                continue
            i = a.get("id")
            if isinstance(i, dict):
                ids += [v for v in i.values() if v]
            elif i:
                ids.append(i)
        return sorted(set(ids))

    def _line_assumptions(self, ln: dict) -> set[str]:
        names = set()
        todo = list(names_in(ln.get("formula")))
        comp_by = {c["name"]: c for c in self.components}
        seen = set()
        while todo:
            n = todo.pop()
            if n in seen:
                continue
            seen.add(n)
            if "." in n:
                cname = n.split(".")[0]
                for v in (comp_by.get(cname, {}).get("params") or {}).values():
                    todo += list(names_in(v))
            elif n in self.assumptions:
                names.add(n)
        return names

    def _assemble(self, worlds, cen, mc, tornado, switching, scenarios, df, meta) -> dict:
        s = self.spec
        unit = s["unit"]
        dist = s.get("distribution") or {}
        options_out = {}
        npsv_c = {c: float(cen[c]["npsv"][0]) for c in self.worlds[1:]}
        ranking = sorted(npsv_c, key=lambda c: -npsv_c[c])
        pop = income = None
        if dist.get("population") in self.dists:
            pop = np.asarray(self.dists[dist["population"]].central(), float)
        if dist.get("income") in self.dists:
            income = np.asarray(self.dists[dist["income"]].central(), float) / self.money_unit.scale
        for code in self.worlds[1:]:
            m = cen[code]
            o = self.world_spec[code]
            net = m["net_flow"][0]
            irr = cbam.irr(net)
            pb = cbam.payback(net * df[0])
            lines_out = []
            for name, ln in m["lines"].items():
                lm = meta[name]
                lines_out.append({"name": name, "label": self._label(lm), "label_ar": lm.get("label_ar"), "kind": lm["kind"], "bearer": lm["bearer"],
                                  "transfer_with": lm.get("transfer_from") or lm.get("transfer_to"), "in_social_total": not ln["transfer"],
                                  "pv": float(ln["pv"][0]), "signed_pv": float(ln["signed_pv"][0]), "flow": ln["flow"][0].tolist(),
                                  "impact_dimension": lm.get("impact_dimension")})
            pvc = float(m["pv_costs"][0])
            entry = {"code": code, "name": self._label(o), "name_ar": o.get("label_ar") or o.get("name_ar"), "record": o.get("record"),
                     "social": {"npsv": npsv_c[code], "pv_benefits": float(m["pv_benefits"][0]), "pv_costs": pvc,
                                "bcr": cbam.bcr(float(m["pv_benefits"][0]), pvc), "irr": irr["irr"], "irr_note": irr["note"],
                                "discounted_payback_year": None if pb is None else int(self.years[pb]),
                                "eav": npsv_c[code] / float(df[0].sum()), "rank": ranking.index(code) + 1,
                                "net_flow": net.tolist()},
                     "parties": {p: float(np.asarray(v)[0]) for p, v in m["parties"].items()},
                     "lines": lines_out}
            gov = m["party_flows"].get("government")
            if gov is not None:
                real = np.asarray(gov)[0]
                fiscal = {"npv": float(np.asarray(m["parties"]["government"])[0]), "annual_real": real.tolist(), "cumulative_real": np.cumsum(real).tolist()}
                if self.inflation:
                    nominal = real * np.array([self.inflation[int(y)] for y in self.years.tolist()])
                    fiscal["annual_nominal"] = nominal.tolist()
                    fiscal["cumulative_nominal"] = np.cumsum(nominal).tolist()
                gdp = (s.get("fiscal") or {}).get("gdp")
                if gdp in self.dists:
                    g = self._series_value(gdp)[0, 0] / self.money_unit.scale if gdp in getattr(self, "series", {}) else np.full(self.T, float(np.asarray(self.dists[gdp].central())) / self.money_unit.scale)
                    fiscal["annual_share_of_gdp"] = (real / g).tolist()
                entry["fiscal"] = fiscal
            if self.G > 1 and dist.get("party"):
                pv_income = None if income is None else income * float(df[0].sum())
                households = dist["party"] in ("households", "people", "individuals", "consumers")
                tab = distm.incidence_table(self.members, m["group_net"][0], population=pop, income=pv_income, cost=m["group_cost"][0], benefit=m["group_benefit"][0],
                                            income_word=dist.get("income_label") or ("income" if households else "turnover"), households=households,
                                            labels={k: (v[:1].lower() + v[1:]) if isinstance(v, str) and v[1:2].islower() else v for k, v in ((s.get("groups") or {}).get("labels") or {}).items()})
                tab["party"] = dist["party"]
                per_unit = f"{self.spec['currency']} per {self.units[dist['population']].describe().rstrip('s')}" if pop is not None else None
                for row in tab["rows"]:
                    for key in ("net_per_unit", "cost_per_unit", "income_per_unit"):
                        if row.get(key) is not None:
                            row[key] = row[key] * self.money_unit.scale
                tab["per_unit_unit"] = per_unit
                tab["income_basis"] = "present value of income per unit over the horizon" if pv_income is not None else None
                w = dist.get("weights")
                if w and w.get("median_income") in self.dists and w.get("national_median") in self.dists:
                    if dist["party"] != "households":
                        self.warnings.append("Distributional weights are for households; they were not applied to another party.")
                    else:
                        weights = distm.welfare_weights(np.asarray(self.dists[w["median_income"]].central(), float), float(np.asarray(self.dists[w["national_median"]].central())))
                        grouped = m["group_net"][0]
                        tab["welfare_weights"] = weights.tolist()
                        tab["weighted_npsv"] = npsv_c[code] - float(grouped.sum()) + float((weights * grouped).sum())
                        tab["weights_method"] = "Green Book (2026) weights (national median / group median) ^ 1.25 applied to the households' net benefit by group; shown next to the unweighted value"
                entry["distribution"] = tab
            if self.outcomes:
                rows = {oc["name"]: float(m["outcomes"][oc["name"]][0]) for oc in self.outcomes}
                entry["outcomes"] = rows
            if mc:
                summ = mc["options"][code]
                fig = figures_for(npsv_c[code], summ["p10"], summ["p90"])
                entry["uncertainty"] = {k: summ[k] for k in ("mean", "sd", "p5", "p10", "p25", "p50", "p75", "p90", "p95", "probability_positive", "probability_best")}
                entry["display_figures"] = fig
            options_out[code] = entry
        cea_out = None
        if self.outcomes:
            oc = self.outcomes[0]
            cea_out = ceam.analyse({c: {"cost": options_out[c]["social"]["pv_costs"] * self.money_unit.scale, "outcome": options_out[c]["outcomes"][oc["name"]]} for c in options_out}, oc.get("unit", "outcome"))
            cea_out["cost_unit"] = f"{self.spec['currency']} (present value of costs)"
            cea_out["ratio_unit"] = f"{self.spec['currency']} per {oc.get('unit', 'unit of outcome')}"
            cea_out["outcome"] = {"name": oc["name"], "label": oc.get("label"), "label_ar": oc.get("label_ar"), "discounted": bool(oc.get("discount", True))}
        mca_out = self._mca(options_out, mc)
        risk_out = self._risk_summary()
        results = {
            "horus_appraisal": TOOLKIT_VERSION, "spec_format": SPEC_FORMAT,
            "title": s["title"], "question": s.get("question"), "illustrative": bool(s.get("illustrative")),
            "inputs_hash": spec_hash(self.raw), "seed": int(self.seed),
            "conventions": {"currency": s["currency"], "unit": unit, "prices": f"real, constant {self.price_base_year} prices", "price_base_year": self.price_base_year,
                            "present_value_year": self.pv_year, "horizon": {"start_year": self.start_year, "years": self.T, "end_year": int(self.years[-1])},
                            "discounting": self.schedule_info, "discount_factors": df[0].tolist(), "flows": "end-of-year flows; the first appraisal year is year 0 unless the present value year is earlier",
                            "groups": {"name": self.group_name, "members": self.members} if self.members else None},
            "group_labels": {"en": (s.get("groups") or {}).get("labels") or {}, "ar": (s.get("groups") or {}).get("labels_ar") or {}},
            "counterfactual": {"name": self._label(self.world_spec[CF]), "name_ar": self.world_spec[CF].get("label_ar"), "description": self.world_spec[CF].get("description"),
                               "analysis": self.world_spec[CF].get("analysis"), "totals": self._world_totals(worlds[CF], df)},
            "options": options_out, "ranking": ranking,
            "monte_carlo": None if mc is None else {"runs": mc["runs"], "seed": mc["seed"], "draws": mc["draws"],
                                                    "options": {c: {k: v for k, v in mc["options"][c].items()} for c in mc["options"]}},
            "tornado": tornado, "switching_values": switching, "scenarios": scenarios, "cea": cea_out, "mca": mca_out, "risks": risk_out,
            "simulations": self._simulations(worlds),
            "assumptions": self._assumption_table(),
            "checks": self.checks, "warnings": self.warnings,
        }
        results["status"] = "fail" if any(c["status"] == "fail" for c in self.checks) else ("warn" if any(c["status"] == "warn" for c in self.checks) or self.warnings else "pass")
        results["appraisal_blocks"] = self._appraisal_blocks(results)
        results["caveats"] = self._caveats(results)
        return r6(results)

    def _world_totals(self, world: dict, df: np.ndarray) -> dict:
        meta = self.line_meta()
        return {n: float((world["lines"][n].sum(axis=1) * df).sum()) * (1 if meta[n]["kind"] == "benefit" else -1) for n in world["lines"]}

    def _simulations(self, worlds: dict) -> dict:
        out = {}
        for comp in self.components:
            module = COMPONENTS[comp["model"]]
            describe = module.describe(**({"model": (comp.get("options") or {}).get("model", "bass")} if comp["model"] == "adoption" else
                                          {"form": (comp.get("options") or {}).get("form", "queue")} if comp["model"] == "stock_flow" else {}))
            series = {}
            for w in self.worlds:
                for oname, q in worlds[w]["components"].get(comp["name"], {}).items():
                    arr = np.asarray(q.value, float)
                    arr = np.broadcast_to(arr, np.broadcast_shapes(arr.shape, (1, 1, self.T)))[0]
                    series.setdefault(oname, {})[w] = {self.members[g] if self.members and arr.shape[0] == self.G else "all": arr[g].tolist() for g in range(arr.shape[0])}
            out[comp["name"]] = {"model": comp["model"], "label": comp.get("label"), "label_ar": comp.get("label_ar"), "describe": describe, "series": series,
                                 "params": comp.get("params")}
        return out

    def _assumption_table(self) -> list[dict]:
        rows = []
        for name, a in self.assumptions.items():
            rows.append({"name": name, "id": a.get("id"), "label": a.get("label", name), "label_ar": a.get("label_ar"), "value": a.get("value") if a.get("series") is None else a.get("series"),
                         "low": a.get("low"), "high": a.get("high"), "distribution": self.dists[name].kind if name in self.dists else a.get("distribution"),
                         "unit": a.get("unit"), "basis": a.get("basis"), "status": a.get("status"), "source_note": a.get("source_note"), "evidence": a.get("evidence")})
        return rows

    def _mca(self, options_out: dict, mc) -> dict | None:
        cfg = self.spec.get("mca")
        if not cfg:
            return None
        crit, raw = [], {c: {} for c in options_out}
        for c in cfg.get("criteria") or []:
            crit.append(mcam.Criterion(c["name"], float(c["weight"]), bool(c.get("higher_is_better", True)), tuple(c["scale"]) if c.get("scale") else None))
            src = c.get("from")
            for code in options_out:
                if src == "npsv":
                    v = options_out[code]["social"]["npsv"]
                elif src == "fiscal":
                    v = options_out[code].get("fiscal", {}).get("npv", 0.0)
                elif src == "probability_positive":
                    v = (options_out[code].get("uncertainty") or {}).get("probability_positive", 0.0)
                elif src and src.startswith("group_cost_per_unit:"):
                    g = src.split(":", 1)[1]
                    rows = {r["group"]: r for r in options_out[code]["distribution"]["rows"]}
                    v = rows[g].get("cost_per_unit") or 0.0
                else:
                    v = (c.get("scores") or {}).get(code)
                    if v is None:
                        raise SpecError([f"MCA criterion '{c['name']}' has no score for option {code}."])
                raw[code][c["name"]] = float(v)
        res = mcam.mca(raw, crit, seed=int(self.seed))
        return {"criteria": cfg.get("criteria"), "raw": raw, "scores": res.scores, "ranking": res.ranking, "normalised": res.normalised,
                "robustness_first": res.robustness, "weight_sensitivity": mcam.weight_sensitivity(raw, crit),
                "rank_acceptability": mcam.rank_acceptability(raw, crit, seed=int(self.seed)), "weights_source": cfg.get("weights_source")}

    def _risk_summary(self):
        if not self.risks:
            return None
        from .risk import quantify

        out = {}
        for code in self.worlds[1:]:
            applicable = [r for r in self.risks if not r.get("options") or code in r["options"]]
            out[code] = quantify(applicable, runs=10000, seed=int(self.seed)) if applicable else None
        return {"unit": self.spec["unit"] + " (undiscounted, real)", "options": out}

    def _robustness(self, code: str, results: dict) -> str:
        u = results["options"][code].get("uncertainty") or {}
        p = u.get("probability_positive")
        within = [r["assumption"] for r in (results.get("switching_values") or {}).get(code, []) if r.get("switching_value") is not None and r.get("within_stated_range")]
        if p is not None and 0.3 <= p <= 0.7:
            return "fragile"
        if within:
            return "sensitive_to: " + ", ".join(within)
        return "robust"

    def _appraisal_blocks(self, results: dict) -> dict:
        ap = self.spec.get("appraisal") or {}
        rate_id = self.assumptions.get(self.rate_name, {}).get("id") if self.rate_name else None
        uncertain_ids = self._ids_for(set(self._uncertain()))
        blocks = {}
        for code, o in results["options"].items():
            u = o.get("uncertainty") or {}
            impacts = []
            for ln in o["lines"]:
                if not ln.get("impact_dimension"):
                    continue
                spec_line = next((x for x in self.lines if x["name"] == ln["name"]), {})
                mcl = ((results.get("monte_carlo") or {}).get("options", {}).get(code, {}).get("lines", {}).get(ln["name"], {}))
                signed = ln["signed_pv"]
                impacts.append({"dimension": ln["impact_dimension"], "direction": "positive" if signed > 0 else ("negative" if signed < 0 else "neutral"), "quantified": True,
                                "estimate": {"central": sig(abs(signed)), "low": sig(min(abs(mcl.get("p10", signed)), abs(mcl.get("p90", signed)))) if mcl else None,
                                             "high": sig(max(abs(mcl.get("p10", signed)), abs(mcl.get("p90", signed)))) if mcl else None, "unit": self.spec["unit"], "present_value": True},
                                "affected_groups": [g for g in (ln["bearer"], ln.get("transfer_with")) if g], "assumptions": self._ids_for(self._line_assumptions(spec_line)),
                                "evidence": spec_line.get("evidence") or [],
                                "method": (f"quantified risk '{ln['name'][6:]}': probability x impact, drawn as an event in the Monte Carlo" if ln["name"].startswith("risk__")
                                           else "horus_appraisal model line '" + ln["name"] + "'" + (" (transfer; outside the social total)" if not ln["in_social_total"] else "")),
                                "confidence": spec_line.get("confidence", "medium")})
            dist = o.get("distribution")
            blocks[code] = {
                "options": [o["record"]] if o.get("record") else [], "kind": ap.get("kind"), "pathway": ap.get("pathway"), "standards_applied": ap.get("standards_applied", []),
                "methodology": ap.get("methodology", "cba"), "proportionality_level": ap.get("proportionality_level", "standard"),
                "baseline": {"description": results["counterfactual"].get("description") or results["counterfactual"]["name"], "analysis": results["counterfactual"].get("analysis")},
                "time_horizon": {"start_year": self.start_year, "years": self.T}, "discount_rate": rate_id, "impacts": impacts,
                "summary": {"npv": {"central": sig(o["social"]["npsv"]), "low": sig(u.get("p10")), "high": sig(u.get("p90"))}, "bcr": sig(o["social"]["bcr"], 2) if o["social"]["bcr"] is not None else None,
                            "rank": o["social"]["rank"], "verdict": None},
                "distributional": {"groups": self.members, "incidence": [{k: (sig(v) if isinstance(v, float) else v) for k, v in r.items()} for r in (dist or {}).get("rows", [])],
                                   "equity_note": (dist or {}).get("verdict")},
                "sensitivity": {"method": "monte_carlo" if u else "switching_values", "parameters": uncertain_ids, "results_path": "results.json", "robustness": self._robustness(code, results)},
                "artefacts": [{"path": "spec.yaml", "kind": "model", "inputs_hash": results["inputs_hash"]}, {"path": "results.json", "kind": "data", "inputs_hash": results["inputs_hash"]},
                              {"path": "exhibits.ar.json", "kind": "chart", "inputs_hash": results["inputs_hash"]}, {"path": "exhibits.en.json", "kind": "chart", "inputs_hash": results["inputs_hash"]},
                              {"path": "summary.md", "kind": "report", "inputs_hash": results["inputs_hash"]}],
            }
        return blocks

    def _caveats(self, results: dict) -> list[str]:
        out = []
        if results["illustrative"]:
            out.append("Illustrative: the numbers are fictional and demonstrate the method; they are evidence of nothing.")
        proposed = []
        for n, a in self.assumptions.items():
            if a.get("status", "proposed") == "proposed":
                ids = a.get("id") or n
                proposed.extend([i for i in ids.values() if i] if isinstance(ids, dict) else [ids])
        if proposed:
            out.append("Assumptions not yet agreed with the client: " + ", ".join(map(str, proposed[:12])) + (" and others" if len(proposed) > 12 else "") + ".")
        for c in self.checks:
            if c["status"] != "pass":
                out.append(f"Check {c['status']}: {c['check']}: {c['detail']}")
        out += list(self.spec.get("unmonetised") or [])
        return out


# ================================================================================================
# entry point
# ================================================================================================

def load_register(workspace) -> dict:
    """The engagement's assumptions register as {id: record}, read-only."""
    from horus_state.service import Service

    return {r["id"]: r for r in Service(Path(workspace)).list("assumptions", limit=100000)}


def run_spec(paths, out_dir=None, *, runs: int | None = None, workspace=None, allow_register_mismatch: bool = False, langs=("ar", "en")) -> dict:
    """Load, validate and run a specification (one file or several parts); write every output to
    out_dir when given. Raises SpecError with every problem when the specification cannot be run."""
    spec = load(paths)
    register = load_register(workspace) if workspace else None
    m = Model(spec, register=register, allow_register_mismatch=allow_register_mismatch)
    results = m.run(runs=runs)
    if out_dir is not None:
        from . import report

        report.write_all(results, Path(out_dir), spec=m.spec, langs=langs)
    return results
