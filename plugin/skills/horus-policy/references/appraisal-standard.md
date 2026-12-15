# Appraisal standard

Every policy choice Horus appraises carries four analyses: cost-benefit, distributional, sensitivity and an impact simulation. Their depth follows the appraisal's `proportionality_level`; their presence does not, and anything left out is justified, recorded and confirmed with the client.

**When Horus uses this:** in Phase 4, when the Principal fixes the appraisal design (a `decisions` record of kind `methodology`), briefs each `analyst` and challenges an `appraisals` record before setting it to `reviewed`. The pathway pack and `appraisal/<kind>.md` add the method for each kind, `impact-simulation.md` the models, `appraisal/model-specification.md` the toolkit format.

## The four analyses

1. **Cost-benefit analysis**, or cost-effectiveness analysis when the main benefit cannot honestly be valued in money: what each option costs and returns to society against the counterfactual, over the horizon, in real prices, discounted, with ranges.
2. **Distributional analysis**: who pays and who gains, by the groups the stakeholder scan names, including the transfers between them.
3. **Sensitivity analysis**: which assumptions drive the result, the values at which they would change the answer (switching values), and whether the ranking survives.
4. **Impact simulation**: a model of how the outcomes the client cares about move over time under each option and under the counterfactual (`impact-simulation.md`).

All four run on one model and one assumptions register, so they never disagree about a number. Appraisals that compare options on criteria (strategy, operating model) still estimate costs in money and still simulate the headline outcome; multi-criteria scoring supplements the four and never replaces them.

## Proportionality

The Principal proposes the level in the methodology decision from the stakes: the money involved relative to the client's budget, how many people and firms are affected and how hard, irreversibility, novelty, the expected public and legal contest, and the time to the decision. `full` when any of these is high; `light` only when all are low and the option can be reversed; `standard` otherwise. The level and its reason go into the decision and `appraisals.proportionality_level`. Thresholds from other governments, such as the UK de minimis line for regulatory scrutiny, can argue proportionality; they are not the client's rules.

| Element | `light` | `standard` | `full` |
|---|---|---|---|
| Counterfactual | Described; headline indicator projected over the horizon | Projected with the simulation model, drivers stated | As standard, plus alternative counterfactuals where the future is contested |
| Cost-benefit | Costs in money; benefits in money where a value exists, otherwise rated; net present value with low and high | All material effects valued or quantified; social, fiscal and party views; transfers separated; unmonetised effects listed | As standard, plus optimism bias, residual values, and cost-effectiveness for outcomes without a value |
| Distributional | Incidence table by the scan's groups, qualitative where unquantified | Quantified incidence per household or firm and as a share of income or turnover; SME test | As standard, plus welfare-weighted value for households, region and gender breakdowns |
| Sensitivity | Switching values on the three inputs that drive the result | One-way sensitivity on every uncertain input, switching values, two or three scenarios | As standard, plus break-even values between the two best options and combined scenarios |
| Risk and uncertainty | Low and high on key inputs; risks described in the register | Monte Carlo on the register's distributions; material risks quantified | As standard, plus correlations, convergence reported, tail risks discussed |
| Impact simulation | One model of the headline outcome | The causal chain (take-up, behaviour, costs), validated against history or a comparator | As standard, plus behavioural response with a range that includes no response, back-test, alternative structures where results depend on them |
| Monitoring | Indicators with baseline, target, source; review date | Plus an evaluation plan (method and timing) | Plus an evaluation design and data collection in place before launch |
| Quality assurance | Toolkit checks pass; Principal review | Plus review by a second analyst | Plus a re-run from the register and a written assurance note |

## Not applicable

The four analyses are never not applicable as a whole. An element within one can be (an impact dimension, a group, the valuation of one effect, a model component such as behavioural response), for one of three reasons only:

1. **No channel**: the option's theory of change (`options.mechanism`) gives no route to that dimension or group, and the stakeholder scan found none.
2. **No difference**: the element is identical under every option and the counterfactual, so it cannot change the ranking; its level is still reported where affordability needs it.
3. **Below materiality**: at `light` or `standard`, an upper estimate shows the element is smaller than the materiality limit the methodology decision set.

Not reasons: lack of time; lack of data, which makes an element unquantified (a caveat with a range or a switching value), not inapplicable; the client not asking; a result that looks obvious.

Record each in three places. In the methodology decision, as a list with reasons, confirmed with the PM. In the appraisal: an impact dimension as an `impacts[]` entry with `quantified: false`, `direction: neutral`, `method: "not applicable"` and the reason and decision id in `notes`; any other element as a `caveats` line: "Not applicable: <element>. Reason: <no channel | no difference | below materiality>, <evidence>. Confirmed in DEC-<n>." In the method annex, under "What was not done and why". The Principal returns an appraisal with an unexplained gap.

## Counterfactual

The counterfactual (`appraisals.baseline`; in Arabic deliverables «الوضع المرجعي») is what happens without the proposal: current policy continued, with trends, committed changes and responses already under way. It is not "nothing happens" and is never set to zero: the toolkit reports its own totals and each option's increments against it. One `baseline` analysis serves every appraisal and the simulation. «خط الأساس» means only the measured starting value of an indicator (`monitoring.indicators[].baseline`).

## From long list to short list

The long list and screen follow `option-design.md`. The short list normally carries about five options: business as usual, a do-minimum that just meets the objectives, the preferred way forward and a more and a less ambitious version of it; a package is an option in its own right. Multi-criteria scoring follows MCDA practice: independent criteria, fixed scales, swing weights agreed in a `criteria_weights` decision, robustness to the weights reported. Simple weighting and scoring never decides between short-listed options whose costs and benefits can be estimated.

## Cost-benefit or cost-effectiveness

- Real constant prices of `engagement.price_base_year`; nominal inputs are rebased with a stated index, never mixed with real ones.
- The discount rate is an `assumptions` record referenced by `appraisals.discount_rate`. Egypt publishes no official social discount rate (the planning ministry's plan manual asks for a realistic rate reflecting the cost of capital), and the UAE federal PPP manual discounts at the cost of capital; the rate is agreed with the client and its low and high values are run. The Green Book schedule (3.00 per cent for years 1 to 30, 2.50 per cent for 31 to 75, 2.25 per cent from 76), the European Commission's 3 per cent and the 3 and 7 per cent pair of OMB Circular A-4 (2003) are reference points. A real rate applies only to real flows.
- Transfers (taxes, subsidies, grants, fines, social payments) stay out of the social total and appear in the party views and the distributional analysis; the party views sum to the social total, which the toolkit checks.
- Not counted: sunk costs, changes in GDP or value added, Keynesian multipliers, and jobs as such (full displacement unless local labour-market evidence shows otherwise).
- Optimism bias is adjusted explicitly at the outset: the client's own forecast errors first, the generic Green Book ranges otherwise, reduced only for risks actually mitigated.
- Summary: net present social value, benefit-cost ratio (with what sits in the numerator), the fiscal view, the discounted payback year; for public spending, the return on public sector cost, worked from the lines by bearer. No ratio threshold decides; unmonetised effects stand next to the number.
- Cost-effectiveness: cost per unit of outcome, dominated options marked, incremental ratios between the rest; `summary.verdict` says why this method.

## Distributional analysis

Groups come from the stakeholder scan (`analyses` of kind `stakeholder_scan`) and are fixed in the design: households by income quintile or decile from the household survey, firms by legal size class (in Egypt, Law 152 of 2020), regions, gender and the vulnerable groups named. For each group: the net effect, the effect per household or firm, and the effect as a share of income or turnover, so a regressive burden shows. Firms get the SME test: are micro and small firms hit hardest relative to their size, and what mitigates it. Where household incidence is material, the welfare-weighted value with the Green Book elasticity of 1.25 sits beside the unweighted value, never in its place. Results go to `appraisals.distributional`; the `equity_note` names who is worse off.

## Risk and uncertainty

Uncertainty lives in the register: each uncertain input has `low`, `high` and a `distribution` (bounded ranges for expert judgement, normal or lognormal for statistical estimates), and inputs driven by a common cause are correlated. Policy and implementation risks are `risks` records (`scope` `policy_outcome`, `implementation`, `fiscal`, `legal` or `political`); from `standard` the material ones enter the model as probability times impact, drawn as events in the Monte Carlo (likelihood 1 to 5 read as 2.5, 12.5, 35, 65 and 90 per cent, a Horus convention). Futures that cannot honestly be given probabilities, such as a fiscal crisis or a regional shock, are scenarios and reported as such.

## Sensitivity and switching values

The minimum on every quantified appraisal is switching values for the inputs that drive the preferred option. Then, by level: one-way sensitivity of each uncertain input between its low and high (the tornado), switching values verified by a sign change, break-even values between the two best options, and scenarios. `appraisals.sensitivity.robustness` follows one rule (a Horus convention the toolkit applies): `fragile` when the probability of a positive net present social value lies between 30 and 70 per cent; `sensitive_to` the inputs whose switching value falls inside their stated range; `robust` otherwise.

## Impact simulation

At least one model per appraisal links the option's mechanism to the outcomes in the brief and to the monitoring indicators, under every option and the counterfactual, validated as `impact-simulation.md` requires. Its outputs feed the cost-benefit lines, so the simulation and the money cannot disagree.

## Implementation and monitoring

Each appraisal carries `monitoring.indicators[]` (name, measured baseline, target, source, frequency, owner) tied to the theory of change, and `monitoring.evaluation` (when, and whether a process, impact or value-for-money evaluation); regulatory options add the review clause. Feasibility is rated with evidence (`feasibility-scoring.md`); delivery risks go to the register.

## Model quality checks

Nothing reaches a deliverable until:

- the toolkit's checks pass (units, price base, parties add up, transfers balance, incidence adds up by group, Monte Carlo converged, correlations achieved, switching values verified) and every warning is resolved or carried into `caveats`;
- every input traces to an `assumptions` id and the specification agrees with the register, which the toolkit compares;
- the run reproduces: same specification and seed, same `inputs_hash`, same outputs;
- the model is validated as well as verified: it reproduces observed history or a comparator where one exists, and behaves sensibly at the extremes;
- someone other than its author has reviewed it, as the table sets out.

## Wording the results

- Answer first, then the range, then what the number covers: "a net value to society of about EGP 4.2 billion over ten years, likely between 3.1 and 5.3 billion, in 2026 prices" (illustrative). Two significant figures when the range is wider than the central value, three otherwise.
- Probabilities in plain terms ("in nine runs out of ten"); below 1 per cent and above 99 per cent are written that way, never "certain" or 100 per cent unless every run agrees. In Arabic, in words («أكثر من 99%», «أقل من 1%»), because a mirrored < or > in right-to-left text is misread.
- A modelled result is an estimate: "we estimate", "the model shows", never "will".
- Transfers move money between groups; they are not gains to society.
- The choice is the client's. In Arabic the recommended option is «البديل الموصى به» and the counterfactual «الوضع المرجعي». Horus recommends; the client decides.
- Illustrative or placeholder numbers are labelled as such.

Source: HM Treasury, The Green Book (2026; updated October 2026), with its supplementary guidance on discounting (October 2026) and on optimism bias, the Green Book Discount Rate Review 2026: HM Treasury response (October 2026) and Use of Multi-Criteria Decision Analysis in options appraisal of economic cases (2024); HM Treasury and Evaluation Task Force, Magenta Book (May 2026); Government Analysis Function, The AQuA Book (revised edition, 2025); UK Better Regulation Framework guidance (September 2023); European Commission, Better regulation toolbox (December 2025 edition) and Better Regulation Handbook, SWD(2026) 354; OECD, Regulatory Impact Assessment, OECD Best Practice Principles for Regulatory Policy (2020) and the 2012 Recommendation of the Council on Regulatory Policy and Governance; US OMB Circular A-4 (2003), reinstated by memorandum M-25-15 (2025); Egypt's State General Planning Law (Law 18 of 2022), the planning ministry's Manual for the Preparation of the Annual General Economic and Social Development Plan (2024) and IMF, Arab Republic of Egypt: Technical Assistance Report, Public Investment Management Assessment (2024); UAE Ministry of Finance, federal PPP manual (2024).
