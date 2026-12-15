"""Command line for the appraisal toolkit.

    python -m horus_appraisal run SPEC [SPEC ...] --out FOLDER [--runs N] [--workspace FOLDER] [--allow-register-mismatch] [--lang ar,en]
    python -m horus_appraisal check SPEC [SPEC ...] [--workspace FOLDER]
    python -m horus_appraisal example FOLDER        the illustrative worked example, end to end (alias: demo)
    python -m horus_appraisal exhibits RESULTS --lang ar --out FILE
    python -m horus_appraisal schedules             the named discount schedules with source and status

Several SPEC files are merged (lists are joined, so each option can sit in its own file). The run
writes results.json, spec.yaml, exhibits.ar.json, exhibits.en.json, summary.md and tables/*.csv.
Relative paths are read against HORUS_WORKSPACE when it is set (the backend's uvw wrapper changes
directory), and outputs are never written inside the backend folder.
Exit status: 0 when every check passes or only warns, 1 when a check fails, 2 when the specification
cannot be run or the output folder is refused.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import discounting, exhibits, model, report

EXAMPLE = Path(__file__).parent / "examples" / "e_invoicing.yaml"
BACKEND = Path(__file__).resolve().parents[2]


def _where(path):
    """A relative path is read against the engagement folder (HORUS_WORKSPACE) when it is set: the
    backend's uvw wrapper changes directory before it runs Python."""
    if path is None:
        return None
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = Path(os.environ.get("HORUS_WORKSPACE") or os.getcwd()) / p
    return str(p)


def _refused(out: str) -> str | None:
    """Engagement outputs never land inside the backend (a public repository); its examples folder excepted."""
    p, examples = Path(out).resolve(), (Path(__file__).resolve().parent / "examples")
    if (p == BACKEND or BACKEND in p.parents) and not (p == examples or examples in p.parents):
        return f"Refusing to write inside the Horus backend folder ({p}): set HORUS_WORKSPACE to the engagement folder or give an absolute path."
    return None


def _print_headline(results: dict) -> None:
    unit = results["conventions"]["unit"]
    print(f"{results['title']}  [{results['status']}]")
    for code, o in results["options"].items():
        u = o.get("uncertainty") or {}
        fig = o.get("display_figures", 3)
        rng = f", P10 to P90 {report._fmt(u.get('p10'), fig)} to {report._fmt(u.get('p90'), fig)}, P(>0) {report.prob(u.get('probability_positive'))}" if u else ""
        print(f"  {code}  NPSV {report._fmt(o['social']['npsv'], fig)} {unit}{rng}  rank {o['social']['rank']}")
    for w in results["warnings"]:
        print(f"  warning: {w}")
    for c in results["checks"]:
        if c["status"] != "pass":
            print(f"  {c['status']}: {c['check']}: {c['detail']}")


def cmd_run(args) -> int:
    try:
        results = model.run_spec(args.spec, args.out, runs=args.runs, workspace=args.workspace, allow_register_mismatch=args.allow_register_mismatch,
                                 langs=tuple(x.strip() for x in args.lang.split(",") if x.strip()))
    except model.SpecError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    _print_headline(results)
    print(f"  written to {args.out}")
    return 1 if results["status"] == "fail" else 0


def cmd_check(args) -> int:
    try:
        spec = model.load(args.spec)
        register = model.load_register(args.workspace) if args.workspace else None
        m = model.Model(spec, register=register, allow_register_mismatch=args.allow_register_mismatch)
        vals = m.central_values(1)
        m.evaluate(vals, 1, record_checks="central")
    except model.SpecError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except model.FormulaError as exc:
        print(f"The model specification cannot be run:\n- {exc}", file=sys.stderr)
        return 2
    print("The specification can be run.")
    for w in m.warnings:
        print(f"  warning: {w}")
    for c in m.checks:
        if c["status"] != "pass":
            print(f"  {c['status']}: {c['check']}: {c['detail']}")
    return 0


def cmd_example(args) -> int:
    args.spec, args.runs, args.workspace, args.allow_register_mismatch = [str(EXAMPLE)], None, None, False
    return cmd_run(args)


def cmd_exhibits(args) -> int:
    results = json.loads(Path(args.results).read_text(encoding="utf-8"))
    items = exhibits.build(results, lang=args.lang)
    problems = exhibits.validate_all(items)
    Path(args.out).write_text(json.dumps(items, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(items)} exhibits written to {args.out}" + (f"; problems: {json.dumps(problems, ensure_ascii=False)}" if problems else ""))
    return 1 if problems else 0


def cmd_schedules(args) -> int:
    for name, s in discounting.SCHEDULES.items():
        steps = ", ".join(f"{r * 100:g}% from year {y}" for y, r in s.steps)
        print(f"{name}  [{s.status}]  {steps}" + (f"; not meaningful beyond year {s.max_year}" if s.max_year else ""))
        print(f"    {s.source}" + (f". {s.note}" if s.note else ""))
    print("aliases: " + ", ".join(f"{a} -> {b}" for a, b in discounting.ALIASES.items()))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m horus_appraisal", description="Run a policy appraisal model specification.")
    sub = parser.add_subparsers(dest="command")
    p = sub.add_parser("run", help="run a specification and write its outputs")
    p.add_argument("spec", nargs="+")
    p.add_argument("--out", required=True)
    p.add_argument("--runs", type=int)
    p.add_argument("--workspace")
    p.add_argument("--allow-register-mismatch", action="store_true")
    p.add_argument("--lang", default="ar,en")
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("check", help="validate a specification without the Monte Carlo")
    p.add_argument("spec", nargs="+")
    p.add_argument("--workspace")
    p.add_argument("--allow-register-mismatch", action="store_true")
    p.set_defaults(func=cmd_check)
    for name in ("example", "demo"):
        p = sub.add_parser(name, help="run the illustrative e-invoicing worked example")
        p.add_argument("out")
        p.add_argument("--lang", default="ar,en")
        p.set_defaults(func=cmd_example)
    p = sub.add_parser("exhibits", help="rebuild the exhibit specs from a results file")
    p.add_argument("results")
    p.add_argument("--lang", default="ar", choices=("ar", "en"))
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_exhibits)
    p = sub.add_parser("schedules", help="list the named discount schedules")
    p.set_defaults(func=cmd_schedules)
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    for name in ("out", "workspace", "results"):
        if getattr(args, name, None):
            setattr(args, name, _where(getattr(args, name)))
    if getattr(args, "spec", None):
        args.spec = [_where(s) for s in args.spec]
    if getattr(args, "out", None) and _refused(args.out):
        print(_refused(args.out), file=sys.stderr)
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
