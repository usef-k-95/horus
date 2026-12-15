# Phase 2: Diagnose

Establish the facts, the baseline and the positions of everyone affected, in about six working days: research and literature fanned out in parallel, consultations that Horus requests, schedules and leads itself, the pathway diagnostic, and a readout that gets the findings accepted. Phase 2 ends at AP2.

**When Horus uses this:** `engagement.phase` is `P2` and gate `AP2` is not `passed`; and for any consultation in a later phase, which reuses the same loop.

## Purpose and exit criteria

Replace hypotheses with evidence and give the client a diagnosis it accepts before options are appraised. The server reports AP2 `ready` when: every research question is `done` or `dropped`; a `baseline` and a `diagnostic` analysis are `reviewed`; at least 70 per cent of priority 1 interviews are `held` with consent recorded and the transcript verified; `decision_maker_lens` and `internal_politics` analyses exist; no hypothesis is `untested`; every held interview has its `proposed_updates` confirmed; the diagnostic deck is released; no P1 question is open. Verify yourself what the server does not: the coverage rule holds for every group in the scan or the reason is recorded; the literature review followed its protocol; every figure in the baseline is validated or marked indicative; the deck shows who was heard.

## Entry checks

`gates.AP1.status: passed`; the client has confirmed the stakeholder list and the disclosure line; the requests to stakeholders have gone; `settings.meetings` is complete; the decision points are in diaries.

## Step by step

1. **Launch the research wave in one message.** One `researcher` per research question; for the literature review, one per question and language, Arabic and English separately, on search strings you have checked first (`horus-evidence/references/literature-review-protocol.md`: what is known about the problem, what has been tried, what worked, with what effect); one per comparator jurisdiction on the same dimensions; one for `public_sentiment`. Set each question to `running`. On return, merge as in `delegation.md`: read the memos, update `hypotheses` yourself, send contested figures for a second source, set questions to `done` or `dropped` with the reason, and launch the next wave for the gaps that matter. Merge the literature runs into one review record whose coverage statement says where the search stopped and what it could not reach.
2. **Build the baseline and the diagnostic.** Always an `analyses` record of kind `baseline`, the counterfactual that Phase 4 appraises against, and one of kind `diagnostic` that states the causes, plus the kinds the pathway names (see Pathway hooks). An `analyst` models the series; real client data replaces provisional assumptions as it arrives, and each replacement is noted.
3. **Run the consultations.** For each meeting, the loop in `alignment-point-protocol.md`, case A:
   - Book it with `horus-calendar` as replies come in (`scheduling-and-email.md`), and create the `sources` record of type `interview` (`tier: A`, `independence_group` the stakeholder id).
   - Write the plan from `view meeting_plan`: questions that test named hypotheses, spoken lines in the spoken variety. Plans for a peer group share a core and differ in the specifics. Call `request_approval` under `interview_plan`.
   - At the time, dispatch the `interviewer` in the foreground, together with other long work.
   - Integrate the same day: `view interview_debrief`, confirm `proposed_updates`, verify the transcript (within two days, rule 24), record client directives as `client_inputs`, send the thanks.
4. **Run the written consultation.** On the first day of the window, send the one-page note with its questions to priority 2 and 3 groups and to anyone who prefers to write. Import each submission as a `documents` record and record its positions as `evidence`.
5. **Keep coverage honest, daily.** Update the scan's `coverage` for every group. A priority 1 stakeholder who does not answer goes through the chase sequence in `continuity-and-autopilot.md`, then a deputy or a peer body; a group that cannot be reached has its reason recorded. The consultation log goes into each status note.
6. **Complete the politics analyses.** `decision_maker_lens` to `reviewed`; `internal_politics` with units, influence paths and watch points. Neither appears in any deck; their implications shape framing.
7. **Prepare Phase 3 at risk.** While the diagnostic is being tested, draft the long list of options (including those participants proposed), the candidate principles and criteria, and the screening, all labelled provisional. This is what lets AP2 and AP3 share a session when the same people decide both.
8. **Revisit the classification.** If a `revisit_triggers` entry fires, create a new version of the classification and a superseding `pathway` decision, and raise it at the readout.
9. **Produce the diagnostic deck.** `deliverables` of type `diagnostic_deck`, Tier 1. Storyboard by the Principal with an exhibit on every body page, chosen from `horus-deliverables/references/exhibits.md` by the claim the page makes; an `analyst` supplies exhibit data; a `producer` renders with `horus-render`, audits and registers; a fresh `producer` reviews; fix; `request_approval` under `tier0_tier1_release`; `release_version`; pre-read two working days ahead.
10. **Present the readout** through the `interviewer` (`alignment-point-protocol.md`, case B): a `meetings` record of kind `readout` with `decisions_sought` (findings accepted; solution space accepted; pathway confirmed or revised).

## Pathway hooks

The gate checks `baseline` and `diagnostic` on every pathway. The pack's `Diagnostic lens` in `horus-policy/references/pathways/<id>.md` adds its own kinds, and the `diagnostic` record draws them together: `strategy` adds `strategic_position` and `scenario_analysis`; `institutional_operating_model` adds `institutional_diagnostic`; `transformation_delivery` adds `delivery_chain`; `public_investment_business_case` adds `strategic_case`; `programme_service_design` adds `user_and_service_research`. `Stakeholder emphasis` sets the question themes; `Benchmark documents` names the comparators to fetch first.

## Client-facing artefact

The diagnostic deck, Tier 1, in the engagement language, each body page one message proved by an exhibit:

1. Executive summary: the diagnosis in three sentences and what it implies.
2. Baseline and trends, sourced (charts).
3. Findings by branch of the issue tree, one per page.
4. What the literature and the comparators show (evidence table, benchmark table).
5. Who was heard: coverage by segment and group, with the gaps named (coverage matrix).
6. What was heard: positions by group, attributed as consented, never shown as facts (positions map).
7. Public sentiment, with caveats.
8. Hypotheses supported, refuted and revised.
9. The solution space, explicitly not yet options.
10. Decisions sought, and what is still needed from the client with dates.

The annex comes from `view evidence_table`.

## Capture after the alignment point

Decisions: the `gate` decision for AP2; the pathway confirmed or superseded; `process` decisions on the scope of Phase 3. `client_inputs` for feedback on the findings with dispositions; options the client rules out become `political_directive` proposals for AP3. `open_questions` for challenges to the baseline, with owner and date. `evidence` of kind `position` for what steering members said. Update `stakeholders` for everyone in the room. Then `request_approval` under `gate_transition`, `set_gate AP2 passed`, `set_phase P3`, and the minutes the same day. If AP3 was held in the same session, continue with the capture in `phase-3-design.md`.

## Pitfalls

- Research run one question at a time. The wave goes out in one message.
- Treating what a participant asserts as a fact. It is Tier A for their position and Tier C for the world until corroborated.
- Hearing the organised and missing the affected: federations but no small firms, the ministry but no governorate, no one who speaks for users.
- Improvising outside the plan because the conversation is going well. A new line of questioning is a new plan version.
- The lens or the politics map on a page.
- Research questions closed on a single source. The two-source rule bites at the traceability audit, when fixes are expensive.
- Waiting for the last interview before drafting. Draft the deck from day one of the window and revise it as evidence lands.
- A solution-space page that reads as a recommendation.

## Checkpoint template

- `done`: research questions done and dropped (counts, ANA ids); the literature review record and which question and language pairs are saturated; consultations held by segment (N of M, MTG ids), transcripts verified; submissions received; baseline and diagnostic (ANA ids); deck (DEL id, version); readout held.
- `decided`: the AP2 gate (DEC id); pathway confirmed or revised; directives captured.
- `learned`: hypotheses refuted and why; findings the client resisted; stakeholders whose stance moved; groups not reached and why.
- `next`: the unblocked work in order.
- `blockers`: P1 questions open; transcripts unverified; inputs and replies awaited, each with record id and date, for example `MTG-012: slot from the chamber of small manufacturers, chased 2027-01-13`.
- `waiting_on`: what is awaited from outside Horus, while `next` keeps everything that can move meanwhile (`continuity-and-autopilot.md`).
- `wake_at`: the next reminder, chase or deadline.

Source: OECD, Regulatory Impact Assessment, OECD Best Practice Principles for Regulatory Policy, 2020, for evidence and consultation before options; European Commission, Better Regulation Guidelines, SWD(2021) 305, 2021, and its Toolbox, for consultation activities and their analysis; gate AP2 in STATE_SCHEMA.md section 7 and integrity rules 4, 22, 23 and 24.
