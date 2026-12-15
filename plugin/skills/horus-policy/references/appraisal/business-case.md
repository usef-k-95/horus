# Business case: the Five Case Model

How Horus builds a business case to strategic outline or outline level using HM Treasury's Five Case Model: the strategic, economic, commercial, financial and management cases, the appraisal summary table, optimism bias and affordability.

When Horus uses this: public investment and business case pathway, phase P4 (economic case) and P5 (commercial, financial and management cases to the level the stage requires), appraisal kind `business_case`; also when another pathway's preferred option needs funding approval through a business-case process.

## Stages and what Horus delivers

HM Treasury's combined guidance (2026) runs a strategic assessment (stage 0), then the **strategic outline case** (SOC), which establishes the case for change and the spending objectives and reduces a long list to a short list with indicative costs, the other cases in outline; the **outline business case** (OBC), which identifies the preferred option through full appraisal of the short list, sets the procurement route and confirms affordability and deliverability; and the **full business case**, after procurement and outside a normal Horus engagement. Horus delivers SOC and OBC; `five_case.<case>.status` records how far each case has been developed and `summary` carries its one-paragraph answer. The Tier 2 document follows the Five Case order: executive summary, strategic, economic (with the appraisal summary table), commercial, financial and management cases, recommendation and next approval stage, annexes.

## Strategic case

The case for change: the strategic context and the policies the investment serves; the business-as-usual position and why it is not acceptable (the `strategic_case` analysis and the baseline); the spending objectives, no more than five or six, SMART and traceable to `brief.objectives`; the scope; the main benefits, risks, constraints and dependencies. The strategic case is the test every later option is screened against: an option that does not meet the spending objectives is not an option. Record a summary and status in `five_case.strategic`.

## Economic case

The core of P4, done to `../appraisal-standard.md`. The long list is generated with the options framework filter (scope, solution, delivery, implementation, funding) and screened against the critical success factors to a short list of about five: business as usual (`do_nothing`), a do-minimum, the preferred way forward and a more and a less ambitious version (`option-design.md`). For each shortlisted option, in one model (`model-specification.md`):

- Costs and benefits to society in real terms, transfers (VAT, grants between public bodies) excluded from the social total and shown by party; non-market values where a defensible method exists, from `assumptions` with `basis: evidence`.
- Discounting at the agreed rate; where the client follows the Green Book, `green_book_2026`, with future health values uprated by 2 per cent a year rather than discounted at a lower rate. Net present social value, benefit-cost ratio, the return on public sector cost (from the lines by bearer) and the discounted payback year.
- Optimism bias applied at the outset (below).
- Unmonetised costs and benefits listed and rated, never dropped (`unmonetised` in the specification).
- Sensitivity, switching values and, at `full`, Monte Carlo, from the run.
- Distribution by income group or place from the run's `distribution` block, with the Green Book welfare weights (elasticity 1.25) beside the unweighted value where incidence is material.

Results go in the **appraisal summary table**, one row per option: the summary metrics, unmonetised costs and benefits, the public sector financial impact in nominal terms, how impacts fall across groups and places, and the main risks. The run emits the monetised columns as the `appraisal_summary` table and `tables/options.csv`; the analyst adds the unmonetised effects, the nominal budget impact (`fiscal.annual_nominal`), the distribution verdict and the risks. For options appraised outside the model, `fivecase.appraisal_summary_table` builds the rows. Record the path in `five_case.economic`. The preferred option is the best value for money as a balanced judgement across those columns; the net present social value is the starting point, no ratio threshold decides, and any departure from the highest value is written down.

## Optimism bias

Appraisers underestimate costs and durations and overestimate benefits. The Green Book (2026) requires explicit adjustments at the outset: costs and durations up, benefits down. Use the client's own record of forecast errors on comparable work first; otherwise the generic ranges in the supplementary guidance on optimism bias, starting from the upper bound for the project type and reducing it only as the causes are managed and risks are costed. In the specification, a cost line takes `optimism_bias: {type, mitigation}` (upper bound × (1 − mitigation), the types in `model-specification.md`), and a benefit line takes the name of an assumption holding the reduction. Durations are handled by delaying start years through assumptions. Each adjustment is an `assumptions` record with the mitigation argument; the cost uplift goes to `five_case.optimism_bias_uplift`. Contingency in the financial case is the remaining adjustment plus the value of unprevented risk.

## Commercial case

Can the preferred option be procured and contracted? Procurement route and strategy, the market's capacity to deliver, risk allocation between the public body and suppliers (a table of risks and who bears them), payment mechanism, contract length and key terms, and the accounting treatment. At SOC this is a short statement of the likely route; at OBC it is a procurement strategy. Record a summary and status in `five_case.commercial`.

## Financial case and affordability

The financial case answers a different question from the economic case: not whether the option is worth it to society but whether the organisation can pay for it. Costs are in nominal cash terms, including VAT and transfers, year by year over the life of the asset or programme, split capital and revenue, set against the agreed budget envelope and funding sources (own budget, central allocation, external finance, user charges), with the funding gap by year shown explicitly and the balance-sheet and income-statement effects noted. `cba.real_from_nominal` converts between the two bases; keep both in the model and label every table with its base. Affordability is confirmed, conditional or not confirmed, and `five_case.financial` says which, with the gap and the proposed treatment. An unaffordable preferred option is presented as such, with the affordable alternative beside it.

## Management case

Can it be delivered? Governance (senior responsible owner, programme board), the programme and project management approach, the plan and milestones, the benefits realisation plan (who owns each benefit, how it is measured, when), risk management arrangements, change and stakeholder management, contract management, and the monitoring and post-implementation evaluation plan (the Green Book expects evaluation to be designed now). Record a summary and status in `five_case.management`; the implementation plan analysis (`implementation-planning.md`) supplies the detail.

## Common blocks and the `five_case` block

Common blocks as for every appraisal: `baseline`, `impacts` by dimension with affected groups, `summary` (`npv` with central, low and high, `bcr`, `rank`, `verdict`), `distributional`, `feasibility`, `sensitivity`, `risks`, `monitoring`, `caveats`, `artefacts` (the model, the appraisal summary table CSV, charts). The `five_case` block holds `strategic`, `economic`, `commercial`, `financial` and `management`, each with `status` and `summary` (the economic case also carries the appraisal summary table path), and `optimism_bias_uplift`.

## Pitfalls

Mixing real and nominal money across cases; counting transfers as social benefits; adjusting costs for optimism but not benefits; a do-minimum that is do-nothing with a new name; optimism bias omitted or applied after discounting; benefits no one owns in the management case; an affordability test run on the economic case's numbers; a short list reverse-engineered from the preferred option; evaluation designed after the money is spent.

Proposed schema additions: fix the enumeration for `five_case.<case>.status` (for example `outline`, `developed`, `complete`) so the stage reached is machine-checkable at AP4 and AP5.

Source: HM Treasury, The Green Book (2026; updated October 2026) and Green Book supplementary guidance: optimism bias; HM Treasury, Guidance on developing business cases for projects and programmes (June 2026, combining the 2018 project and programme guides) and Guidance on developing place-based business cases (October 2026); IMF, Public Investment Management Assessment framework, and for Egypt the 2024 assessment, for the institutional context.
