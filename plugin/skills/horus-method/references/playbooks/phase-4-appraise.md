# Phase 4: Appraise

Compare the shortlisted options with the pathway's appraisal method against one baseline and one assumptions register, with a cost-benefit analysis, a distributional analysis, sensitivity analysis and an impact simulation for every policy topic, and bring the client to a preferred option. Phase 4 ends at AP4.

**When Horus uses this:** `engagement.phase` is `P4` and gate `AP4` is not `passed`; and at risk from the moment a shortlist is proposed.

## Purpose and exit criteria

Produce appraisals that a sceptical reviewer in a finance ministry would accept, and a comparison that makes the choice decidable. The server reports AP4 `ready` when: every shortlisted option has an `appraisals` record at `reviewed` or `final`; `sensitivity` is recorded for every quantified appraisal; the `option_comparison` analysis is `reviewed`; the appraisal deck is released; a decision of kind `preferred_option` is `confirmed`. Rules 14 and 20 apply. Verify yourself what the server does not: all appraisals share the same baseline and assumptions; each carries the four mandatory analyses at the depth its `proportionality_level` requires, or states why one is not applicable; the method annex is released; the check-back replies have been taken into account.

## The four analyses that are always done

Every engagement that recommends a policy choice appraises it with all four, because a decision maker needs to know whether it is worth doing, who bears it, how sure the answer is, and what would happen over time:

- Cost-benefit analysis: costs and benefits against the baseline over the horizon, discounted, with ranges. Where benefits cannot honestly be monetised, cost-effectiveness with rated benefits, and the reason stated.
- Distributional analysis: who pays and who gains, by income, firm size, region, gender and the vulnerable groups named in the scan.
- Sensitivity analysis: which assumptions drive the result, switching values, and whether the ranking survives.
- Impact simulation: a model of how the outcomes of interest move under each option and under do-nothing.

Depth is proportionate to the stakes; presence is not optional. The standard and the simulation's specification are in `horus-policy/references/appraisal-standard.md` and `horus-policy/references/impact-simulation.md`; the method for each pathway is under `horus-policy/references/appraisal/`.

## Entry checks

The shortlist exists (confirmed, or proposed when working at risk); the `baseline` is `reviewed`; shortlisted options have `mechanism.key_assumptions`; `engagement.currency`, `price_base_year` and `fiscal_year_start` are set; the model skeleton from Phase 1 runs.

## Step by step

1. **Fix the appraisal design.** From the pack's `Appraisal method` and the appraisal standard: `kind`, `standards_applied`, `methodology`, `proportionality_level`, `time_horizon`, the impact dimensions, the distributional groups, the sensitivity method, the simulation's outcomes and horizon, the monitoring indicators. Record it as a `proposed` decision of kind `methodology` and confirm it with the PM at the next check-in, so that the method cannot be disputed after the numbers appear.
2. **Seed the assumptions register.** An `assumptions` record for every parameter the models share (`value`, `low`, `high`, `distribution`, `basis`, `evidence`, `source_note`, `status: proposed`), including the discount rate. Send the client-sourced ones to the PM in one message; on reply set them to `agreed`. An assumption that is still `proposed` appears in `appraisals.caveats`.
3. **Finalise the baseline.** Set the `baseline` analysis to `final` with the series the method needs over the horizon. Every appraisal and the simulation reference this one record.
4. **Launch the analysts in one message.** One `analyst` per shortlisted option or package, plus one for the simulation across all options. Each brief names the option, the baseline, the assumption ids it may use, the design from step 1, the standard and the language of the labels a client will see (`delegation.md`). Each returns an `appraisals` record at `draft` with `impacts` carrying ranges, `summary`, `distributional`, `feasibility`, `sensitivity`, `risks`, `monitoring`, the method block for its `kind`, `artefacts` and `caveats`. Every number carries a range and every input an assumption or evidence id.
5. **Challenge each appraisal.** Read the record and look at the charts. Every dimension the design named is present or marked not applicable; incidence says who bears it; feasibility agrees with the reaction matrix and cites consultation evidence; caveats list the unagreed assumptions; the artefacts exist. Return what fails with a written note. Then set the appraisal to `reviewed` and the option to `appraised`.
6. **Bring in the check-back.** Read the affected groups' replies to the shortlist: a new cost, an unworkable parameter or a mitigation they propose becomes evidence, an adjusted assumption or a variant, and updates the matrix.
7. **Compare.** An `analyses` record of kind `option_comparison` with the appraisals, the confirmed weights, the table, the ranking and its robustness to the weight ranges and the sensitivity cases.
8. **Reconcile with the politics.** Update `options.principles_alignment`, `stakeholders.predicted_reactions` where incidence revealed a new loser, and political `risks`. A conflict between the numbers and a directive is an `open_questions` record of kind `political` for the readout.
9. **Propose the preferred option.** A `proposed` decision of kind `preferred_option` with `rationale` and `alternatives_considered`. Write the storyline answer-first around it.
10. **Produce the deck and the annex in parallel.** `deliverables` of type `appraisal_deck` (Tier 1) and the method annex of type `memo` (Tier 2; `appraisal_summary_table` on the investment pathway). Storyboards by the Principal, exhibits from the analysts' data, one `producer` each with `horus-render`, audits, independent reviews, `request_approval` under `tier0_tier1_release` and `tier2_release`, `release_version`, pre-read two working days ahead.
11. **Present the readout** through the `interviewer` (`alignment-point-protocol.md`, case B): a `meetings` record of kind `readout` with `decisions_sought` (the preferred option or package; residual design parameters; assumptions to confirm).
12. **Start Phase 5 at risk.** Draft the implementation and communication plans and the storyboards of the final deliverables around the emerging option.

## Pathway hooks

`Appraisal method` in `horus-policy/references/pathways/<id>.md` fixes the `kind`, the standards and the method block the server requires (rule 20): `regulatory` runs `ria` with the Standard Cost Model; `strategy` runs `strategic_options` with scenario results; `institutional_operating_model` runs `operating_model`; `transformation_delivery` runs `delivery_intervention` with trajectories; `public_investment_business_case` runs `business_case` with the five cases and the optimism-bias uplift; `programme_service_design` runs `service_concept` with take-up, cost per outcome and equity. The four analyses above apply on every pathway; the pack and the appraisal standard say how each is carried out there.

## Client-facing artefact

The appraisal deck, Tier 1, in the engagement language, with the Tier 2 method annex. Every body page is one message with its exhibit:

1. Executive summary: the comparison in one exhibit and the emerging preferred option.
2. What was agreed: shortlist, principles, weights.
3. Baseline and counterfactual.
4. Method on one page: standards, horizon, proportionality, what is monetised and what is rated.
5. The comparison table, with ranges.
6. One page per option: impacts by dimension and who bears them.
7. Costs and benefits (waterfall).
8. Who pays and who gains (incidence chart).
9. The simulation: outcomes over time under each option and under do-nothing.
10. Sensitivity (tornado) and the robustness of the ranking.
11. Feasibility and risks; what the affected groups said about the shortlist.
12. The emerging preferred option and why the others fall away; decisions sought.

Annex: assumptions register with status, methods and standards, data sources, model descriptions, full sensitivity results, simulation specification, bibliography, traceability table.

## Capture after the alignment point

Set `preferred_option` to `confirmed` with `made_by`, `forum`, `date`, `rationale`, `alternatives_considered`; set the option to `preferred` and the others to `rejected` with the reason. A challenge to an assumption is a `client_inputs` record with a disposition, a new `assumptions` record that supersedes the old one, and a re-run. Record `open_questions` on data to firm up, positions on incidence as `evidence`, and the owners of risks the room assigned. Then the `gate` decision, `request_approval` under `gate_transition`, `set_gate AP4 passed`, `set_phase P5`, and the minutes the same day.

## Pitfalls

- Dropping the distributional analysis or the simulation because time is short. Reduce their depth, never their presence.
- Analysts seeding their own assumptions, or improving the baseline. Fix both before the wave.
- Point estimates on a page. Ranges and confidence everywhere.
- Monetising what cannot credibly be monetised to make the table look complete. Rate it and say why.
- Political feasibility scored without reference to what the consultations heard.
- Presenting the preferred option as settled before the decision is `confirmed`.

## Checkpoint template

- `done`: appraisal design (DEC id); assumptions (N agreed, M proposed); baseline final; appraisals reviewed (APL ids); simulation; comparison (ANA id); deck and annex (DEL ids, versions); readout held.
- `decided`: the preferred option (DEC id); assumptions changed by the client.
- `learned`: the result the client disputed; the assumption the ranking is most sensitive to; where politics and arithmetic disagree.
- `next`: re-runs; the final storyboards; implementation and communication plans.
- `blockers`: unagreed assumptions; audit failures; check-back replies awaited, each with record id and date.
- `waiting_on`: what is awaited from outside Horus, while `next` keeps everything that can move meanwhile (`continuity-and-autopilot.md`).
- `wake_at`: the next reminder, chase or deadline.

Source: HM Treasury, The Green Book: Central Government Guidance on Appraisal and Evaluation, 2022, for cost-benefit, distributional and sensitivity analysis; European Commission, Better Regulation Guidelines, SWD(2021) 305, 2021, and its Toolbox, for impact dimensions; `appraisals` in STATE_SCHEMA.md D3 and integrity rules 14 and 20.
