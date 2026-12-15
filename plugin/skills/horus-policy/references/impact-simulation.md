# Impact simulation

The impact simulation shows how the outcomes in the brief move over time under each option and under the counterfactual, through the mechanism each option relies on. Horus uses the simplest model that answers the decision's question, calibrates it to data, validates it against history, states the behavioural response with its range, and can explain the result to a minister in two sentences.

**When Horus uses this:** when the appraisal design names the simulation's outcomes and horizon (Phase 4, step 1; the skeleton is built in Phase 1), when the simulation `analyst` builds the shared model, and when the Principal turns its result into an exhibit and a spoken line. The depth required at each `proportionality_level` is in `appraisal-standard.md`; the file format is in `appraisal/model-specification.md`.

## Which simulation answers which question

| Question | Model | Toolkit | Typical data | Exhibit |
|---|---|---|---|---|
| How many will take up a service, technology or obligation, and how fast? | Diffusion (Bass or logistic) with a mandate floor and a compliance ramp | `adoption` component | Registers, uptake to date, comparator trajectories | Share over time by option, counterfactual dashed |
| What does an obligation cost those who comply, by size? | Standard Cost Model: price times time times quantity, one-off and recurring | `compliance` component | Firms by size class, time per obligation, wages | Cost per firm and as a share of turnover |
| How do caseloads, queues, backlogs or stocks evolve? | Stock and flow, or a queue with capacity | `stock_flow` component | Arrivals, capacity, exit rates, backlog | Backlog and waiting time over time |
| How do buyers respond to a price, tax or fee change? | Constant-elasticity demand with pass-through | `behaviour` component | Elasticities from the evidence ledger, prices, quantities | Revenue change, static against behavioural |
| Who pays a tax or receives a transfer, by household group? | Static incidence by group, optionally with a consumption response | `tax_transfer` component | Household survey income and spending by quintile or decile | Net change as a share of income |
| What happens to sector output and imports? | Input-output multipliers (Leontief), context only | `multipliers` module | Input-output or supply-use tables | Table; never a social benefit |
| How do results look in different futures? | Scenarios over the drivers | `scenarios` block | Fiscal and macro projections, the Phase 2 `scenario_analysis` | Value by option and scenario |
| How sure are we? | Monte Carlo over the register | `method.monte_carlo` | Ranges, distributions, correlations | Fan chart; histogram with the probability above zero |

Components chain: the output of one (`uptake.share`) is the input of the next and of the money lines, so take-up, cost and value come from one causal model. Questions the toolkit does not answer (economy-wide price and wage effects, macro forecasts, general equilibrium) use the client's model or a published one, recorded as `evidence`, with the results that enter the appraisal named. A static model is never presented as an economy-wide one.

## Building the model

- Start from the option's theory of change (`options.mechanism`) and the outcomes in the brief; write the causal chain as components feeding lines and `outcomes`.
- One shared base specification holds the counterfactual, the assumptions, the groups and the components; each option changes only the parameters its mechanism changes (`set`).
- The horizon is the appraisal's `time_horizon` (the Green Book uses ten years for regulations and most proposals, sixty for infrastructure). When the net effect is still rising in the last year the toolkit warns; extend the horizon or explain why not.
- Every parameter is an `assumptions` record. A model the client's analysts can follow beats a cleverer one they cannot.

## Data and sources

Prefer administrative data to surveys, and surveys to expert judgement; record the edition and the vintage in `source_note`. Client data (registers, transactions) are requested with an `actions` record of kind `client_request_data` and stay in the engagement folder. Verified producers, named for the search; retrieve the current edition at use:

- **Egypt.** CAPMAS (الجهاز المركزي للتعبئة العامة والإحصاء): the Household Income, Expenditure and Consumption Survey (latest published bulletin 2019/2020; microdata listed to 2021/2022), the quarterly Labour Force Survey and the Economic Census (latest 2022/2023). The Economic Research Forum's Open Access Micro Data Initiative: harmonised household and labour force surveys and the Egypt Labor Market Panel Survey, under licence. The Ministry of Finance: budget statements, the Citizen's Budget, the Monthly Financial Report and final accounts. The Central Bank of Egypt: time series and the Monthly Statistical Bulletin. The Egyptian Tax Authority for tax law and instructions. MSMEDA and Law 152 of 2020 for firm size classes. The Ministry of Planning and Economic Development for plan and performance documents.
- **Gulf.** Saudi Arabia: the General Authority for Statistics (database and microdata service) and the Ministry of Finance's budget and budget performance reports. UAE: the Federal Competitiveness and Statistics Centre (UAE.STAT), the Bayanat open data portal and the Ministry of Finance's federal budget and government finance statistics. Qatar: the National Planning Council's statistics. Kuwait: the Central Statistical Bureau (household income and expenditure survey 2019/2021). Bahrain: the Bahrain Open Data Portal of the Information and eGovernment Authority. Oman: the National Centre for Statistics and Information and the Ministry of Finance's budget, final accounts and monthly bulletin. Region: GCC-Stat and its Marsa portal.

## Calibration, validation and back-testing

- **Calibrate** to what is observed: fit the diffusion coefficients to uptake so far (`adoption.fit_bass`), the queue to last year's throughput, the incidence model to survey totals.
- **Back-test**: start the model in an earlier year, project to the latest observed year and report the gap in the method annex. At `full`, hold the latest years out of the calibration.
- **Comparators**: without local history, set trajectories against the comparator jurisdictions in the evidence ledger, with the differences named.
- **Extremes and face validity**: run no take-up, full take-up and no behavioural response, and walk the client's analysts through the causal chain before any number is shown.
- **Verification and validation** are separate: the toolkit checks verify that the model computes what it says; validation asks whether it answers the right question. Both go in the assurance note.

## Behavioural response

- Every option that changes a price, an obligation, an incentive or information carries a response in the model: take-up, compliance, avoidance, substitution or anticipation.
- Parameters come from evaluations and comparators in the evidence ledger, each with a range; expert judgement is recorded as `basis: expert_judgement` with a wide range.
- The range runs from no response to the plausible high end, and the static result is shown next to the behavioural one so the client sees how much behaviour matters.
- A mandate never reaches full compliance by assumption: compliance and its ramp are parameters, and enforcement cost scales with them. Effects the model leaves out, such as firms leaving the formal economy, are named in `caveats`.

## Uncertainty

- The Monte Carlo draws every uncertain input from its distribution, with correlations, using the same draws for every option so comparisons are fair, and runs until the toolkit's convergence check passes.
- Report the median with the 10th and 90th percentiles, the probability that the net value is positive and that each option is best, and fan charts for outcomes over time.
- Doubt about the model's structure is not in the percentiles: run the alternative structure as a scenario and report both.
- Futures that cannot be given probabilities are scenarios, presented side by side.

## Explaining the result to a minister

Two sentences. The first says what happens, against what, with one range; the second says what the result depends on and how far that would have to move to change the answer. No jargon (no net present value, Monte Carlo or elasticity), round numbers, the counterfactual named.

> If we adopt <option>, we expect <outcome> by <year>, against <value> if nothing changes (likely between <low> and <high>). The case holds unless <driver> turns out <switching value>, which <evidence> makes unlikely.

> «إذا اعتمدنا <البديل>، نتوقع أن <النتيجة> بحلول <السنة>، مقابل <القيمة> في الوضع المرجعي (والأرجح بين <أدنى> و<أعلى>). وتظل النتيجة قائمة ما لم <المحرك> <قيمة التحول>، وهو أمر غير مرجح لأن <الدليل>.»

Illustrative, from the fictional e-invoicing worked example (`python -m horus_appraisal example`):

> With a phased mandate and a free tool, we expect nine in ten small firms to issue e-invoices by 2030, against one in ten if nothing changes, a net value to society of about EGP 4.2 billion over ten years (likely between 1.9 and 6.3 billion). The case holds unless the time firms save is less than 40% of our estimate, far below the lowest value in our range.

> «نتوقع مع الإلزام التدريجي والأداة المجانية أن تصدر تسع من كل عشر منشآت صغيرة فواتير إلكترونية بحلول 2030، مقابل واحدة من كل عشر في الوضع المرجعي، بقيمة صافية للمجتمع تقارب 4.2 مليار جنيه على عشر سنوات (والأرجح بين 1.9 و6.3 مليار). وتظل النتيجة قائمة ما لم يقل الوقت الذي توفره المنشآت عن 40% من تقديرنا، وهو أدنى كثيراً من أقل قيمة في نطاقنا.»

Source: HM Treasury, The Green Book (2026; updated October 2026), on time horizons, scenario analysis and Monte Carlo; Government Analysis Function, The AQuA Book (revised edition, 2025), on verification, validation and proportionate assurance; the Uncertainty Toolkit for Analysts in Government (cross-government group); European Commission, Better regulation toolbox (December 2025 edition), Tool #61 on simulation models and Tool #65 on uncertainty and sensitivity analysis; Bass, "A New Product Growth for Model Consumer Durables", Management Science (1969); Leontief, Input-Output Economics (1966); the statistical producers and ministries named above.
