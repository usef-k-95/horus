# Regulatory impact assessment

The Horus RIA method: the OECD basic steps, the Commission's impact-assessment report structure and the UK template folded into one appraisal of kind `ria`, proportionate to the stakes, with Standard Cost Model compliance costs and sensitivity run by the analyst with `horus_appraisal`.

When Horus uses this: regulatory pathway, phase P4, for every shortlisted option against the same baseline and assumptions register; also for the regulatory component of a hybrid engagement.

## The eight steps and where they land

The OECD basic steps (Best Practice Principles, 2020) are the spine: consultation; problem definition; objectives; description of the proposal; alternatives; analysis of benefits and costs; preferred solution; monitoring and evaluation. The first five precede the analyst brief, and the appraisal must still point to them: the reaction matrix and interview `evidence`, the `baseline` and `diagnostic` analyses, `brief.objectives`, the `options` records with `mechanism` and `design_parameters`, and the `options_screening` analysis with `do_nothing`. Steps six to eight are the appraisal itself: `impacts`, `summary`, `distributional` and `sensitivity`; `option_comparison` and the `preferred_option` decision; `monitoring` and `regulatory.review_clause`. The OECD also expects an enforcement and compliance strategy in every RIA, hence `regulatory.enforcement_strategy`.

## Report structure

The Tier 2 RIA report (at most 40 pages before annexes) follows the Commission's order: context; the problem and why it is a problem; why intervene at this level; SMART objectives; options with theory of change; impacts and who is affected; comparison; preferred option with proportionality, SME test and competition check; monitoring and evaluation; annexes (procedural information, consultation synopsis by group, who-is-affected table, methods and assumptions, sensitivity, competitiveness). From the UK template Horus adds the price-base and present-value base year up front, net present social value as a range, the equivalent annual net direct cost to business (EANDCB), a directional scorecard for the preferred option and a section on minimising compliance costs. A client jurisdiction's own form is the outer skeleton; record the mapping in `method_notes`.

## Proportionality

`proportionality_level` follows `../appraisal-standard.md`, which sets what each level requires and how a "not applicable" is recorded; the level and its reason sit in the methodology decision. RIA defaults, overridable with a reason:

- `light`: direct costs well below the jurisdiction's de minimis line (the UK exempts regulatory provisions under plus or minus £10 million EANDCB from scrutiny), no SME, competition or distributional concern, low salience. Order-of-magnitude costs by size class, benefits rated −3 to +3 where no value exists, switching values on the main inputs, a projection of the headline outcome; `methodology: mixed`.
- `standard`: measurable compliance costs and identifiable affected groups. Adds Standard Cost Model costs by size class, valued benefits where credible, the SME test, the competition check, the incidence table and scenarios.
- `full`: large costs, a novel instrument, contested evidence, high salience or litigation risk. Adds the full social cost-benefit analysis with ranges, Monte Carlo, switching and break-even values, the consultation synopsis and the competitiveness check.

Proportionality cuts analysis, never steps: even a light RIA states the baseline, the alternatives and the enforcement strategy.

## Impact dimensions and who bears them

Every impact row names a `dimension` from the schema's enumeration, a direction, affected groups, method and evidence. The enumeration covers the economic, fiscal, social, environmental and institutional impacts the three standards require, including `competition`, `sme`, `distributional_equity`, `gender_and_inclusion` and `international_obligations`. The who-is-affected annex is generated from `impacts[].affected_groups` and `distributional.incidence`: businesses by size class, citizens by income group, the administration, third parties. Transfers (fees, fines, taxes) net to zero in the social NPV; show them in the fiscal rows, never as a social benefit.

## SME test and competition check

**SME test** (Commission Toolbox; UK small and micro business assessment). Four steps: identify affected businesses by size class; consult SME representatives (interview or consultation evidence); measure the impact, normally compliance cost per firm and as a share of turnover, from the Standard Cost Model by size class; assess mitigation (micro-enterprise exemptions, thresholds, phased or simplified obligations, free tooling, longer transition). Record `regulatory.sme_test {applicable, finding, evidence}`; `applicable: false` needs a reason.

**Competition check** (OECD Competition Assessment Toolkit; Commission competition tool). Four questions: does the option limit the number or range of suppliers; limit their ability to compete; reduce their incentive to compete; limit the choices and information available to consumers. Any yes triggers a look at market structure, entry barriers and less restrictive alternatives. Record `regulatory.competition_check {applicable, finding, evidence}`.

## Compliance costs with the Standard Cost Model

Direct compliance costs split into administrative burdens (information obligations), substantive compliance costs and charges (fees and levies). The Standard Cost Model prices each obligation as population × frequency × time × tariff plus out-of-pocket items, one-off or recurring, with an overhead on the tariff when it is a wage; costs firms would incur anyway are excluded and noted. In the model specification the `compliance` component does this by size class, fed by take-up from the `adoption` component (`model-specification.md`), so the SME test, the incidence table and the cost-benefit lines share the numbers. For a long inventory of information obligations, `scm.standard_cost_model` over one `scm.Obligation` per obligation gives one-off, recurring and per-obligation totals, which enter the specification as assumptions. Population, time and tariff are `assumptions` records; the result lands in `regulatory.compliance_cost_scm` and in the `business_compliance_cost` and `administrative_burden` rows.

## Discounting by jurisdiction

The rate is one `assumptions` record referenced from `appraisals.discount_rate`, never a literal. Where the jurisdiction publishes none, as in Egypt, the client agrees it (`../appraisal-standard.md`) and the specification uses `discounting: {schedule: flat, rate: discount_rate}`. Named schedules (`horus-appraisal schedules`) are references and serve jurisdictions that adopt them: `green_book_2026` (3.00 per cent real for years 1 to 30, 2.50 for 31 to 75, 2.25 from 76; health values are uprated by 2 per cent a year instead of a lower health rate), `eu_br_toolbox_2025` (3 per cent real, Tool #64) and `omb_a4_2003_7pct` with `omb_a4_2003_3pct` (Circular A-4 of 2003, reinstated in 2025, which asks for both). Superseded and revoked schedules warn and only reproduce earlier work. The EANDCB annualises the business party's net direct cost (`cba.equivalent_annual(pv, rate, years)`).

## Sensitivity

Required for every quantified appraisal (gate AP4), at the depth `../appraisal-standard.md` sets. The run works from the register's ranges: one-way sensitivity on every uncertain input (the tornado), switching values verified by a sign change, break-even values between the two best options, the `scenarios` block, and a Monte Carlo giving `probability_positive` and `probability_best` (`method` in `model-specification.md`). `sensitivity.robustness` follows the standard's rule, which the toolkit applies: `fragile` when `probability_positive` lies between 0.3 and 0.7, `sensitive_to` the inputs whose switching value falls inside their range, `robust` otherwise.

## The `regulatory` block

`sme_test` and `competition_check` as above; `compliance_cost_scm`, the `SCMResult.as_dict()` output by size class with present value and artefact path; `enforcement_strategy`, who enforces with what powers and resources, the compliance model (information, assistance, inspection, sanctions), the expected compliance rate with its evidence, the enforcer's cost as `fiscal_cost`; `review_clause`, when the regulation is reviewed (UK convention: a post-implementation review within five years of commencement), by whom, against which `monitoring` indicators, and the sunset or revision trigger.

## Worked skeleton (illustrative figures)

From the fictional worked example (`horus-appraisal example <folder>`), option B, as `appraisal_blocks.B` completed by the analyst. Nothing here is evidence about any jurisdiction.

```yaml
kind: ria
pathway: regulatory
options: [OPT-B]
baseline: {description: "Voluntary e-invoicing continues at the current slow pace, with commercial software", analysis: ANA-006}
standards_applied: [OECD-RIA-2020, EU-BR-Toolbox-2025, HMT-Green-Book-2026]
methodology: mixed
proportionality_level: full
time_horizon: {start_year: 2027, years: 10}
discount_rate: ASM-001   # flat engagement rate agreed with the client
summary: {npv: {central: 4150, low: 1870, high: 6310}, bcr: 2.4, rank: 1, verdict: "Best of three options in 98% of runs"}   # EGP million, 2026 prices, P10 to P90
regulatory:
  sme_test: {applicable: true, finding: "Disproportionate: micro firms bear 0.16% of turnover against 0.05% for medium firms; phased dates and the free tool mitigate", evidence: []}
  competition_check: {applicable: true, finding: "A free public tool could crowd out invoicing software vendors; keep an open standard", evidence: []}
  compliance_cost_scm: {present_value: 1640, by_size_class: "options.B.distribution.rows", artefact: analysis/models/e-invoicing/results.json}
  enforcement_strategy: "Tax authority; assistance first, then penalties; phased-mandate compliance from ASM-050"
  review_clause: "Post-implementation review within five years of commencement, against uptake and cost per firm"
sensitivity: {method: monte_carlo, parameters: [ASM-001, ASM-012, ASM-015], results_path: results.json, robustness: robust}
```

## Pitfalls

Transfers counted as benefits; a nominal rate on real flows; asymmetric optimism between the preferred option and the baseline; an SME test that never measures cost per firm; weak benefits monetised to inflate the BCR; no enforcement strategy.

Proposed schema additions: a fixed shape for `regulatory.compliance_cost_scm`, `{by_size_class[] {size_class, one_off, recurring_per_year}, present_value, artefact}`.

Source: OECD, Regulatory Impact Assessment, OECD Best Practice Principles for Regulatory Policy (2020), and the 2012 Recommendation of the Council on Regulatory Policy and Governance; European Commission, Better Regulation Handbook, SWD(2026) 354 (replacing the 2021 Guidelines), and Better regulation toolbox (December 2025 edition), Tools #23 (SME test), #24 (competition), #58 (Standard Cost Model), #64 (discount factors) and #65 (uncertainty); UK Better Regulation Framework guidance (September 2023); HM Treasury, The Green Book (2026; updated October 2026); US OMB Circular A-4 (2003), reinstated in 2025; OECD Competition Assessment Toolkit (version 4.0, 2019).
