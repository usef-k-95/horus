# Phase 3: Design

Define the option space and the rules of the choice: a long list by the pathway's option logic, a screened shortlist, guiding principles, the political questions only the client can settle, and a reaction matrix built from what the consultations heard. The workshop that confirms them is AP3, often held in the same session as the diagnostic readout.

**When Horus uses this:** `engagement.phase` is `P3` and gate `AP3` is not `passed`; and at risk during Phase 2, to have the long list and the principles ready.

## Purpose and exit criteria

Agree with the decision makers what a good answer must satisfy before any answer is appraised, so that Phase 4 compares options against criteria the client owns. The server reports AP3 `ready` when: at least two options and a `do_nothing` option are on the shortlist with an `options_screening` analysis; guiding principles exist as decisions; a `stakeholder_reaction_matrix` exists; the principles deck is released; and decisions of kind `guiding_principle` and `criteria_weights` are `confirmed`. Verify yourself: the matrix covers every priority 1 stakeholder against every shortlisted option, each cell with a basis; options that participants proposed are on the long list; the scan has been re-run against the shortlist; the affected groups have been asked about it or the check-back is under way.

## Entry checks

`gates.AP2.status: passed`, or AP2 and AP3 are scheduled for the same session; the `baseline` and `diagnostic` are `reviewed`; position evidence exists for most priority 1 stakeholders (`view evidence_table`); the directives raised in Phase 2 are listed.

## Step by step

1. **Load the option logic.** Read `Option logic` and `Frameworks` in the pack. Decide the option `kind` the pathway produces and the two axes of the option landscape.
2. **Build the long list.** One `options` record per distinct choice: `code`, `title`, `summary`, `kind`, `addresses_objectives`, `instrument_types` for regulatory kinds, `mechanism` with its `key_assumptions`, `design_parameters`, `target_groups`, `origin`, `status: long_list`. Always one `do_nothing` option describing business as usual. Options proposed in the consultations carry `origin: stakeholder`, and those found in the literature review `origin: literature`, so that both are visibly considered.
3. **Map precedents, in one message.** One `researcher` per cluster of options: where it has been tried, with what design, outcome and evaluation. Fill `options.precedents`. A precedent without evaluation evidence is marked as such.
4. **Screen to a shortlist.** An `analyses` record of kind `options_screening` with criteria (from the brief's objectives and constraints, confirmed directives and feasibility thresholds), scores with rationale, and the shortlist; weights are provisional until AP3. Update each option to `screened_out` or `short_list` with its `screening`. Do-nothing stays as the comparator. Create a `proposed` decision of kind `shortlist`.
5. **Add variants and packages** where a design fork matters politically (phasing, thresholds, voluntary before mandatory): variant options or a `package` with `package_members`.
6. **Re-run the scan against the shortlist.** Options change who pays. Ask the seven questions of `stakeholder-scan-and-consultation.md` of each shortlisted option, add any group that appears, and set its coverage.
7. **Draft the guiding principles.** Five to seven decisions of kind `guiding_principle` at `proposed`, each a full sentence a minister could say, with `rationale` and `alternatives_considered`. Score every shortlisted option in `options.principles_alignment`. A principle every option satisfies equally is decoration; drop it.
8. **Frame the directive questions.** For each fork only the client can settle (fiscal envelope, legislative route, timing against the political calendar, who leads delivery, whom to exempt): an `open_questions` record of kind `political`, owned by the sponsor, `blocking: AP3`, paired with a `proposed` decision of kind `political_directive` worded as it would read if confirmed.
9. **Propose the criteria weights.** A `proposed` decision of kind `criteria_weights` over the appraisal dimensions the pack's `Appraisal method` expects, each weight tied to a principle.
10. **Build the reaction matrix.** An `analyses` record of kind `stakeholder_reaction_matrix`: rows for priority 1 and 2 stakeholders, columns for shortlisted options and principles, each cell with `reaction`, `rationale`, `confidence` and `basis`. Fill it from the consultation evidence (`search` evidence and transcripts for each option's terms); update `stakeholders.predicted_reactions`, `options.reactions` and `internal_politics.positions_by_option`. An empty priority 1 cell is filled by a short call or by public positions, and never by intuition.
11. **Produce the deck and hold the workshop.** `deliverables` of type `principles_deck`, Tier 1: storyboard with an exhibit on every body page, `producer` render with `horus-render`, audits, independent review, `request_approval` under `tier0_tier1_release`, `release_version`, pre-read. The `meetings` record is of kind `workshop`, `conduct_mode: interviewer`, with `decisions_sought` listing each principle, each directive question, the shortlist and the weights. Horus facilitates through the `interviewer` (`alignment-point-protocol.md`, case B).
12. **Check the shortlist back with those it affects.** The day the shortlist is confirmed, send the affected groups a one-page note with three questions (what would this change for you, what would make it workable, what have we missed), or hold a fifteen-minute call with priority 1 stakeholders. Replies arrive during Phase 4 and feed the appraisal and the matrix.
13. **Start Phase 4 at risk.** As soon as the shortlist is proposed, brief the analysts on it (`phase-4-appraise.md`); a change at the workshop costs a re-run, which is cheaper than two idle days.

## Pathway hooks

`Option logic` in `horus-policy/references/pathways/<id>.md` sets the option kind and the generator: `regulatory` uses the instrument typology and the alternatives to regulation, with variants by stringency and phasing; `strategy` frames strategic choices (ambition, focus, delivery model, sequencing) as mutually exclusive bundles; `institutional_operating_model` uses operating-model archetypes and transition paths; `transformation_delivery` generates interventions against the bottlenecks in the delivery chain; `public_investment_business_case` spans do-minimum to full scope with delivery and procurement models; `programme_service_design` generates service concepts by channel, eligibility and behavioural lever. `Appraisal method` says which dimensions the weights must cover, so that what is confirmed at AP3 matches the method of Phase 4.

## Client-facing artefact

The option space and principles deck, Tier 1, in the engagement language, each body page one message with its exhibit:

1. Executive summary: the choice in front of the client and what today must settle.
2. The diagnosis in one page.
3. The option landscape: the long list on two axes, with where each option came from.
4. The screening funnel: criteria, what fell away and why.
5. The shortlist, one page per option: mechanism, who is affected, precedents, open design parameters.
6. The principles, each tested against the shortlist.
7. The directive questions, each as a choice with the consequence of each branch, never as a recommendation.
8. Proposed criteria and weights, with the sensitivity of the ranking to them.
9. Predicted reactions as a coalition view; individual positions only where `on_record`.
10. Decisions sought, and the appraisal plan.

## Capture after the alignment point

Set each `guiding_principle`, `political_directive`, `shortlist` and `criteria_weights` decision to `confirmed` with `made_by`, `forum`, `date`, `rationale`; a principle reworded in the room is a new record that supersedes; a principle the client added arrives as a `client_inputs` record of kind `guiding_principle_input` and then as a decision. Update `options` for anything added, merged or rejected, with the reason. Assumptions the room settled (an envelope, a start date) become `assumptions` with `basis: client`, `status: agreed`. Record `client_inputs` with dispositions, close `open_questions`, create `actions`, record positions as `evidence`. Regenerate the matrix against the confirmed principles. Then the `gate` decision, `request_approval` under `gate_transition`, `set_gate AP3 passed`, `set_phase P4`, minutes the same day.

## Pitfalls

- Shortlisting by preference and backfilling the criteria. Write the criteria first and show the scores; the client will check.
- Dropping do-nothing. Every appraisal compares against it, and the decision memo must offer it.
- Principles written as objectives. A principle constrains how, not what.
- Directive questions asked as yes or no. Frame the fork with its consequences so the answer is a decision.
- A matrix filled from intuition. Each cell needs a `basis` or `confidence: low`.
- Leaving out an option because a stakeholder proposed it, or including it without saying so.
- Confirming weights without arithmetic. Show the sensitivity of the ranking before asking.
- Naming a stakeholder's predicted reaction where the attribution was `background` or `not_for_attribution`.

## Checkpoint template

- `done`: long list (OPT ids) and shortlist; screening (ANA id); principles and directive questions (DEC and OQ ids); reaction matrix (ANA id, coverage); deck (DEL id, version); workshop held; check-back sent (COM ids).
- `decided`: principles, directives, shortlist and weights (DEC ids); options added or removed.
- `learned`: which principle was contested and why; the directive the sponsor would not give; coalition risks.
- `next`: the appraisal wave; assumptions to agree; exhibits for the appraisal deck.
- `blockers`: directive questions still open (OQ ids); check-back replies and client inputs awaited, each with record id and date.
- `waiting_on`: what is awaited from outside Horus, while `next` keeps everything that can move meanwhile (`continuity-and-autopilot.md`).
- `wake_at`: the next reminder, chase or deadline.

Source: OECD, Regulatory Impact Assessment, OECD Best Practice Principles for Regulatory Policy, 2020, for identifying alternatives including no action; HM Treasury, The Green Book: Central Government Guidance on Appraisal and Evaluation, 2022, for the long list and the shortlist; gate AP3 in STATE_SCHEMA.md section 7.
