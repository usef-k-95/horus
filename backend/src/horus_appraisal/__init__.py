"""horus_appraisal: the quantitative toolkit for policy appraisal.

One entry point runs a model specification (YAML or JSON) and writes a results file:
`python -m horus_appraisal run spec.yaml --out <folder>` or `model.run_spec(...)`. Underneath are
small, tested modules: units and price bases, discount schedules, a unit-checked formula language,
uncertainty (distributions, correlated draws, convergence), cost-benefit and cost-effectiveness
metrics, distributional incidence, impact simulations (adoption, compliance cost, stock and flow,
behavioural response, tax and transfer incidence, input-output multipliers as context only), risk
quantification, multi-criteria analysis, Five Case Model helpers, exhibits as chart data and plain
reports. Standard library plus numpy; reproducible from the specification and its seed.
"""

from . import (adoption, behaviour, cba, cea, compliance, discounting, distribution, exhibits, expr, fivecase, mca, model, montecarlo,
               multipliers, report, risk, scenarios, scm, stockflow, taxsim, uncertainty, units)
from .model import SpecError, TOOLKIT_VERSION, load, run_spec

__version__ = TOOLKIT_VERSION
__all__ = ["adoption", "behaviour", "cba", "cea", "compliance", "discounting", "distribution", "exhibits", "expr", "fivecase", "mca", "model",
           "montecarlo", "multipliers", "report", "risk", "scenarios", "scm", "stockflow", "taxsim", "uncertainty", "units",
           "SpecError", "TOOLKIT_VERSION", "load", "run_spec"]
