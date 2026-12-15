# Model specification

The `horus_appraisal` toolkit runs one specification file (YAML or JSON, or several merged) and writes the appraisal's results, exhibits and tables. Same specification and seed, same bytes: every number traces to an `assumptions` id, and every check the standard requires runs on each run.

**When Horus uses this:** when an `analyst` builds or runs a model; when the Principal reads a model or its results; when a shared base model is split into one file per option for parallel work. The standard it serves is `../appraisal-standard.md`; the choice of model is `../impact-simulation.md`; the worked example (fictional, illustrative) ships with the toolkit as `examples/e_invoicing.yaml`.

## Running the toolkit

Run from the engagement folder with the Horus Python: `. ~/.horus/config; HORUS_WORKSPACE="$PWD" "$HORUS_BACKEND_DIR/uvw" run --no-sync python -m horus_appraisal <command>` (written `horus-appraisal` below). The wrapper runs from the backend folder, so relative paths resolve against `HORUS_WORKSPACE`; the toolkit refuses to write outputs inside the backend, which is a public repository.

| Command | Does |
|---|---|
| `horus-appraisal check <spec>... --workspace <engagement>` | Validates and evaluates the central case; prints problems in plain language |
| `horus-appraisal run <spec>... --out <folder> --workspace <engagement> [--runs N] [--lang ar,en]` | Full run: central case, Monte Carlo, sensitivity, switching values, scenarios, exhibits |
| `horus-appraisal example <folder>` | Runs the worked example end to end |
| `horus-appraisal exhibits <results.json> --lang ar --out <file>` | Rebuilds the exhibit specifications from a results file |
| `horus-appraisal schedules` | Lists the named discount schedules with source and status |

Exit status 0 when every check passes or only warns, 1 when a check fails, 2 when the specification cannot be run or the output folder is refused. `--workspace` cross-checks every assumption against the register: a value missing from the file is taken from the register, a value that differs stops the run (`--allow-register-mismatch` turns that into a warning, for exploratory runs only).

## Top-level keys

| Key | Holds |
|---|---|
| `title`, `title_ar`, `question` | What is appraised, and the decision question |
| `illustrative` | `true` for examples; adds the illustrative caveat everywhere |
| `currency`, `unit` | Three-letter code and the reporting unit with scale (`EGP million`) |
| `price_base_year`, `start_year`, `years`, `present_value_year` | Real constant prices of the base year; the horizon; the year discounted to (default the start year, never later) |
| `seed` | Fixes every draw; a run without one warns |
| `appraisal` | `kind`, `pathway`, `methodology`, `proportionality_level`, `standards_applied`, copied into the appraisal blocks |
| `discounting` | A named `schedule`, or `schedule: flat` with `rate` (an assumption name), or `schedule: stepped` with `steps` (`from_year`, `rate`) and `source` |
| `inflation` | `index` (year: level) or `rate` (an assumption name); rebases inputs stated in other years' prices and gives the budget in nominal terms |
| `fiscal` | Optional `gdp` (an assumption name) for the budget as a share of GDP |
| `groups` | `name`, `members`, `labels`, `labels_ar`: the distributional groups; any assumption can be a vector over them |
| `distribution` | `party` whose lines are split by group, `population` and `income` (assumption names), optional `income_label` and household `weights` (`median_income`, `national_median`) |
| `counterfactual`, `options` | The worlds compared (below) |
| `assumptions`, `correlations`, `components`, `lines`, `risks`, `outcomes`, `scenarios` | Lists; several files concatenate them |
| `mca` | Multi-criteria comparison (below) |
| `unmonetised` | Sentences on effects not valued; they become caveats |
| `method` | `monte_carlo: {runs}` (default 10,000; `false` to skip) and `sensitivity: {tornado, switching_values, switching_assumptions}` |

Named schedules: `green_book_2026` (current), `eu_br_toolbox_2025` (current), `omb_a4_2003_7pct` and `omb_a4_2003_3pct` (current; run both), and, for reproducing older work only, `green_book_2022`, `green_book_health_2022`, `dg_regio_cohesion_2014` (superseded) and `omb_a4_2023` (revoked), which warn. An engagement normally uses `flat` or `stepped` with its agreed rate (`../appraisal-standard.md`).

## Assumptions

One entry per register record: `id` (an `ASM` id, or one per group as `{micro: ASM-003, small: ASM-004, ...}`), `name` (used in formulas: letters, digits, underscores), `label`, `label_ar`, and either the values or nothing more, in which case the register fills them. Values: `value`, `low`, `high` (numbers, or one per group), or `series` (a value for every appraisal year); `unit` from the controlled vocabulary (`EGP per firm a year`, `fraction a year`, `hours per invoice`, `calendar year`); `prices` `real` (default) or `nominal` with `price_year`; `distribution` `point`, `uniform`, `triangular`, `pert`, `normal`, `lognormal` or `discrete` (`values`, `probabilities`); `sd`, `interval` (the share of a normal or lognormal distribution between low and high, default 0.9) and `bounds`; `basis`, `evidence`, `source_note`, `status`.

The central case uses the stated value (the mode of a triangular or PERT range, the median of a lognormal); the Monte Carlo mean is reported beside it. A point assumption with a range enters the one-way sensitivity but is not drawn. A calendar-year assumption with `value: null` means never (no mandate). The register's `distribution` field does not yet list `pert` or `discrete`: leave it empty there and set it in the file.

`correlations`: `{between: [name, name], rank: 0.5}`; the run reports the rank correlations achieved.

## Options and the counterfactual

`counterfactual`: `label`, `label_ar` («الوضع المرجعي»), `description` and `analysis` (the `baseline` record's summary), and an optional `set`. Each option: `code` (A, B, C; `CF` is reserved), `label`, `label_ar`, `description`, `record` (its `OPT` id) and `set`, which overrides assumptions in that world only: a number, a vector by group, or the name of another assumption (`setup_cost: setup_cost_free_tool`), so the option's uncertainty is drawn from its own register record. Options differ only through `set` and through lines restricted to them.

## Components

Each component is `name`, `model`, `label`, `label_ar`, optional `options` and `params` (each a formula); its outputs are read as `<name>.<output>`.

| Model | Parameters | Outputs |
|---|---|---|
| `adoption` (`options: {model: bass}` or `logistic`) | `start_share`, `ceiling`, `p`, `q` (Bass) or `k`, `mid_year` (logistic), `mandate_year`, `compliance`, `ramp_years`, `population` | `share`, `new`, `adopters`, `new_adopters`, `population` |
| `compliance` (Standard Cost Model) | `firms`, `share`, `new`, `one_off_per_firm`, `recurring_per_firm`, `actions_per_firm`, `hours_saved_per_action`, `tariff`, `overhead`, `turnover_per_firm` | `adopters`, `newcomers`, `one_off`, `recurring`, `cost`, `time_saving`, `burden` |
| `stock_flow` (`options: {form: queue}` or `stock`) | `initial`, `arrivals`, `capacity`, `abandonment`, `exit_rate` | `stock`, `served`, `waiting_years`, `end` |
| `behaviour` | `quantity`, `price`, `tax_change`, `tax_before`, `elasticity`, `pass_through` | `quantity_after`, `quantity_change`, `price_after`, `revenue_change`, `static_revenue_change`, `deadweight_loss` |
| `tax_transfer` | `households`, `income`, `taxed_share`, `tax_rate_change`, `transfer_per_household`, `take_up`, `elasticity` | `tax_change`, `transfer`, `net`, `net_share`, `income_total` |

Parameter units are checked (a share must be a fraction, a cost per firm money per firm). Each component's equations, limits and validation steps are written into `results.json` under `simulations`, for the method annex.

## Lines

Every money flow is a line: `name`, `label`, `label_ar`, `kind` (`benefit` or `cost`), `bearer` (`government`, `firms`, `households` or another party), `formula`, and optionally `transfer_from` or `transfer_to` (a transfer: booked to both parties, outside the social total), `worlds` (the codes where it exists, `CF` included), `prices: nominal` (deflated by the inflation index), `optimism_bias` (on a cost, `{type, mitigation}` with a type from the Green Book table, `standard_building`, `non_standard_building`, `standard_civil_engineering`, `non_standard_civil_engineering`, `equipment_development` or `outsourcing`, or an assumption name holding the uplift; on a benefit, an assumption name holding the reduction), `residual` (`{useful_life}`, a residual value in the last year), `impact_dimension` (the schema's impact dimensions), `evidence` and `confidence`. A formula must give money a year; the toolkit refuses it otherwise. Lines that fall on the distribution party are split by group when their formula carries the group dimension.

## Formulas

Arithmetic over assumption names, component outputs, `t` (0 in the first year) and `year`, on arrays over runs, groups and years. Functions: `min`, `max`, `clip`, `where`, `abs`, `exp`, `log`, `sqrt`, `sum_groups`, `cumsum`, `lag`, `diff`, `step(start_year)`, `ramp(start_year, years)`, `once(year)`, `between(first, last)`, `growth(rate)`, `logistic(k, mid_year)`, `bass(p, q)`; comparisons give 1 or 0 and combine with `&` and `|`. Every operation checks units: adding money to firms is an error with a sentence, not a number.

## Risks, outcomes, scenarios and multi-criteria

- `risks`: `name`, `label`, `label_ar`, `probability` (0 to 1) or `likelihood` (1 to 5), `impact` (a number or `{value, low, high}` in the reporting unit), `years`, `options` (default every world), `bearer`, `impact_dimension`. The central case carries the expected value; the Monte Carlo draws the event.
- `outcomes`: `name`, `label`, `label_ar`, `formula`, `unit`, `discount` (default true). The first outcome drives the cost-effectiveness table (cost per unit, dominance, incremental ratios).
- `scenarios`: `name`, `label`, `label_ar`, `set` (values for named assumptions); each is run for every option.
- `mca`: `weights_source` and `criteria`, each `name`, `label`, `label_ar`, `weight`, `higher_is_better`, and either `from` (`npsv`, `fiscal`, `probability_positive`, `group_cost_per_unit:<group>`) or a fixed `scale` with `scores` by option. The run reports scores, the ranking, the weight at which it changes and rank acceptability under random weights.

## Outputs

`--out` receives `results.json`, `spec.yaml` (the resolved specification), `exhibits.ar.json` and `exhibits.en.json` (chart specifications that pass `horus_render.charts.validate()`, plus tables; `horus-deliverables/references/exhibits.md`), `summary.md` and `tables/*.csv`. In `results.json`:

- `conventions` (prices, discounting and factors, groups) and `counterfactual.totals`;
- per option: `social` (`npsv`, `pv_benefits`, `pv_costs`, `bcr`, `irr`, `discounted_payback_year`, `eav`, `rank`), `parties`, `lines`, `fiscal` (real and nominal, annual and cumulative), `distribution` (rows by group, cost per unit and as a share of income or turnover, verdict, welfare-weighted value where set), `outcomes`, `uncertainty` (percentiles, `probability_positive`, `probability_best`);
- `monte_carlo`, `tornado`, `switching_values` (with `break_even` and line switching values), `scenarios`, `cea`, `mca`, `risks`, `simulations`, `assumptions`;
- `checks` (each `pass`, `warn` or `fail`), `warnings`, `status`, `caveats`;
- `appraisal_blocks` by option: the `appraisals` fields the model can fill (`impacts`, `summary`, `distributional`, `sensitivity`, `artefacts` with `inputs_hash`, `baseline`, `time_horizon`, `discount_rate`, method fields). The analyst completes `feasibility`, `risks`, `monitoring`, the kind's method block and the verdict.

## One file per option

For parallel work, the simulation analyst owns `base.yaml` (settings, counterfactual, groups, shared assumptions, components and lines); each option analyst writes `opt-<code>.yaml` with its option, its own assumptions and any lines restricted to it. Lists concatenate; a setting given differently in two files stops the run. Each analyst checks `base.yaml` with its own file; the comparison run merges them all, so every option is drawn on the same random numbers.

Source: Horus appraisal toolkit (`backend/src/horus_appraisal`, version 2.0.0); HM Treasury, The Green Book (2026; updated October 2026) and Green Book supplementary guidance: optimism bias; European Commission, Better regulation toolbox (December 2025 edition), Tool #58 on the Standard Cost Model; Bass, "A New Product Growth for Model Consumer Durables", Management Science (1969).
