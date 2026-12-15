# Phase 5: Recommend

Make the preferred option decidable and deliverable in the last five working days: the recommendation, the implementation and communication plans, the account of who was heard and what changed, the full tiered set of deliverables produced in parallel, the final presentation by Horus, and the handover. Phase 5 ends at AP5 and the close of the engagement.

**When Horus uses this:** `engagement.phase` is `P5` and gate `AP5` is not `passed`, or AP5 is passed and handover actions remain; and at risk once a preferred option emerges.

## Purpose and exit criteria

Give the ultimate decision maker a decision that can be taken in five minutes and the client a plan it can start on the next working day. The server reports AP5 `ready` when: the `implementation_plan` and `communication_plan` analyses are `final`; a Tier 0 deliverable (`decision_memo` or `decision_brief`) and a Tier 1 deliverable (`executive_deck` or `executive_summary`) are released; every `client_inputs` record has a disposition; every `risks` record has an owner; a decision of kind `recommendation` is `confirmed`; every action whose title contains "Handover" is `done`. Verify yourself what the server does not: the pathway's core Tier 2 documents are released with the traceability audit passed; every required deliverable in the brief maps to one that exists; the consultation summary is in the final documents; no body page of any deck lacks an exhibit.

## Entry checks

`gates.AP4.status: passed`, or work is proceeding at risk on the emerging option; the preferred option's appraisal promoted to `final` after the AP4 changes; assumptions `agreed` or flagged; the `risks` register populated; the reaction matrix current.

## Step by step

1. **Write the recommendation.** A `proposed` decision of kind `recommendation`: a `statement` worded as the decision the ultimate decision maker accepts or rejects, with do-nothing named; `rationale` from the comparison; `implications`. Write the master storyline, one answer-first argument that every tier will summarise or expand. Write the issue and recommendation paragraphs of the decision memo now: they test the storyline.
2. **Plan implementation.** An `analyses` record of kind `implementation_plan` (`workstreams`, `sequencing` with owners and dates, `instruments_required`, `institutional_arrangements`, `budget`, `capacity_needs`, `kpis`, `delivery_chain`, `risks`). In one message: an `analyst` for budget phasing and indicator baselines, a `researcher` for implementation precedents. Give every risk an `owner`, a `mitigation` and an `early_warning`. Walk owners and dates through with the PM at a check-in, then set it to `final`.
3. **Plan communication.** An `analyses` record of kind `communication_plan` (`narrative`, `message_house`, `audiences`, `sequencing`, `qa_bank`, `opposition_handling`), built from `view reaction_matrix` and the consultation evidence. Every proof is a validated evidence id.
4. **Write who was heard and what changed.** The consultation summary of `stakeholder-scan-and-consultation.md`: by group, the main points and what Horus did with each. Bring the scan's coverage to its final state, with every gap and its reason.
5. **Register the set.** `deliverables` records driven from the master storyline: Tier 0 `decision_memo` and `decision_brief`; Tier 1 `executive_deck` and `executive_summary`; Tier 2 `final_deck`, `implementation_plan`, `communication_plan` and the pathway's core documents. Set `maps_to_brief`, `audience`, `storyboard_path`.
6. **Produce in parallel.** Write the storyboard of the full deck first; the executive deck and Tier 0 are selections from it, and the documents are the same argument in prose with the same evidence ids. Then, in one message, one `producer` per deliverable, each rendering with `horus-render`, running the five audits and registering its version. In the next message, one fresh `producer` per deliverable in review mode. Fix and re-register. Look at the rendered pages yourself before release.
7. **Disposition every client input.** `list` the `client_inputs` at `disposition: pending` and give each a disposition, a rationale and a `response`. Rule 15 blocks release otherwise.
8. **Release and send for comment.** `request_approval` per version (`tier0_tier1_release`, `tier2_release`), then `release_version`. Send the drafts to the PM with a comment window of two working days; the executive summary and the decision memo go to the sponsor under `decision_maker_email`. Create a `proposed` decision of kind `deliverable_approval`.
9. **Present.** A `meetings` record of kind `final_presentation`, `conduct_mode: interviewer`, with `decisions_sought` (recommendation approved; deliverables accepted; implementation owners confirmed; handover agreed). Horus presents through the `interviewer` (`alignment-point-protocol.md`, case B).
10. **Hand over.** Actions whose titles begin "Handover:" for: final versions marked `client_approved`; the `export` of the state without profiles for the client's record; the bibliography, traceability table and assumptions register as annexes; the retention check on transcripts and recordings (`validate`); deletion or retention of profiles as decided, logged; the closing email; and, with the client's agreement, the closing note to those who were consulted. Then `set_gate AP5 passed`, `set_phase closed`, `engagement.status: closed`, and a final checkpoint without `wake_at`.

## Pathway hooks

`Core Tier-2 deliverables and structures` in `horus-policy/references/pathways/<id>.md` names the documents and their section orders: `regulatory` produces `ria_report`, `policy_note` and `regulatory_instrument_outline`; `strategy` produces `strategy_document`, `implementation_roadmap` and `policy_note`; `institutional_operating_model` produces `operating_model_blueprint`, `governance_charter`, `transition_plan` and the inventory of legal changes; `transformation_delivery` produces `delivery_plan`, the design of routines, `dashboard_specification` and a capability plan; `public_investment_business_case` produces `business_case` with `appraisal_summary_table` and `financing_options_paper`; `programme_service_design` produces `service_design_document`, `service_blueprint`, `pilot_evaluation_plan` and a cost-to-serve summary. Structures are in `horus-deliverables/references/document-structures.md`. The implementation plan takes the pack's content: enforcement strategy and review clause; roadmap and indicators; transition sequencing; routines and trajectories; procurement and approval stages; pilot and scaling path.

## Client-facing artefact

Three tiers from one storyline, in the engagement language.

- Tier 0 decision memo, at most two pages. In Arabic it takes the form of a «مذكرة للعرض» (`language-and-register.md`): the subject, the issue in a hundred words with the financial impact, the options considered and why the others fall away, the recommendation worded as the decision with do-nothing offered, timing, risks, who was consulted and where they stand, and the decision required.
- Tier 0 brief: five to eight pages, each an exhibit and a sentence.
- Tier 1 executive deck, ten to fifteen pages: summary; the problem; the diagnosis; options and principles; the appraisal comparison with the simulation; the recommendation; who was heard and what changed; the roadmap and governance; budget and indicators; risks; communication and handling; decisions sought.
- Tier 1 executive summary, at most 1,000 words, opening with the decision.
- Tier 2 full deck and core documents, with every supporting exhibit, the consultation summary, the method annex (with the coverage statement of the literature review) and the traceability table.

Every body page of every deck carries an exhibit that proves its title. A deck of text is never released, whatever the deadline: cut pages, not exhibits.

## Capture after the alignment point

Set `recommendation` and `deliverable_approval` to `confirmed` with `made_by`, `forum`, `date`; set the option to `recommended`. Record final feedback as `client_inputs` with dispositions and a `response` pointing to the final version; a request beyond the mandate is declined with a rationale, or becomes an `open_questions` record for the operator. Close or park `open_questions` with a client-side owner. Create the handover actions and the implementation owners' first steps. Register final versions as `client_approved`. Then the `gate` decision, `request_approval` under `gate_transition`, `set_gate AP5 passed`, and the closing email.

## Pitfalls

- A recommendation the decision maker cannot reject. If the memo cannot be answered "no", it is advocacy.
- Tier 0 written last and squeezed.
- Documents produced from a different outline than the deck. One storyline, one evidence set.
- Producing the set one deliverable after another. The producers go out in one message.
- Implementation owners named as institutions. Each sequencing entry needs a `stakeholders` id for a unit or a person.
- A communication plan without opposition handling. The matrix says who will resist; the plan says what is said to them and by whom.
- A consultation summary that lists meetings held. It must say what changed because of what was heard, and what did not and why.
- Releasing with pending client inputs, or closing without the decision on profiles in the log.

## Checkpoint template

- `done`: recommendation (DEC id); implementation and communication plans (ANA ids); consultation summary (ANA id); deliverables released (DEL ids, versions, tiers); client inputs dispositioned (count); final presentation held; handover actions.
- `decided`: recommendation and deliverable approval (DEC ids); requests declined or deferred (CIN ids).
- `learned`: what changed in the room; implementation risks the client sees that Horus did not; what to carry into the next engagement.
- `next`: remaining handover actions and owners.
- `blockers`: audit failures; unowned risks; client comments awaited, each with record id and date.
- `waiting_on`: what is awaited from outside Horus, while `next` keeps everything that can move meanwhile (`continuity-and-autopilot.md`).
- `wake_at`: the end of the comment window or the next reminder; none once the engagement is closed.

Source: HM Treasury, The Green Book: Central Government Guidance on Appraisal and Evaluation, 2022, for the preferred option, monitoring and evaluation; European Commission, Better Regulation Guidelines, SWD(2021) 305, 2021, for reporting how consultation results were taken into account; Barbara Minto, The Pyramid Principle: Logic in Writing and Thinking, 3rd edition, Pearson, 2009; gate AP5 in STATE_SCHEMA.md section 7 and integrity rules 5 and 15.
