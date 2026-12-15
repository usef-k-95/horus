# Phase 1: Mobilise

Turn the reading of the request into an agreed way of working within two to three working days: framing and hypotheses, the approach, a plan built on the client's critical path, the stakeholder map and consultation plan, and a kick-off that Horus schedules and presents itself. Phase 1 ends at AP1, the kick-off.

**When Horus uses this:** `engagement.phase` is `P1` and gate `AP1` is not `passed`; and for preparation while AP0 still waits for the client's confirmation.

## Purpose and exit criteria

Agree with the client how the engagement will run, and leave the kick-off with every later date booked and every request to third parties ready to go. The server reports AP1 `ready` when: `brief.status` is `confirmed`; `approach` and `workplan` are at version 1 or later; `approach.frameworks` is filled; there is at least one `hypotheses` record per workstream; there is a `client_request_meeting` action for every priority 1 stakeholder; a profile exists for the ultimate decision maker; the kick-off deck is released; the kick-off `meetings` record lists `decisions_sought`; decisions of kind `methodology` and `workplan` are `confirmed`. Verify yourself what the server does not: the plan follows `planning-standard.md`; the scan covers all four segments and the client has confirmed the list and the disclosure line; all decision points are in diaries; every body page of the deck has an exhibit.

## Entry checks

Run `status` and `view gate_checklist`. The first reply has gone, the first research wave has returned or is running, and a kick-off `meetings` record exists. If AP0 has not passed, prepare everything anyway and confirm scope and pathway in the opening minutes of the kick-off.

## Step by step

1. **Load the pack.** Read `horus-policy/references/pathways/<id>.md` for the primary and secondary pathways (`Diagnostic lens`, `Frameworks`, `Stakeholder emphasis`, `Core Tier-2 deliverables and structures`, `Gate criteria variants`) and the framework files it names. Record the choice in `approach.frameworks` with the rationale.
2. **Frame the problem.** Build the issue tree from the reframed problem through the diagnostic lens: an `analyses` record of kind `problem_framing`, and one `hypotheses` record per leaf worth testing (falsifiable `statement`, `kind`, `status: untested`). At least one per workstream; eight to fifteen in all.
3. **Write the approach, version 1.** `approach` at `status: proposed`: `methodology_narrative`, `frameworks`, `workstreams`, `analytical_plan.research_questions` (each testing a hypothesis, with method and data sources), `engagement_plan_summary`, `quality_plan`, `governance`. The plan always includes the literature review, the consultation, and the four appraisal analyses of Phase 4, sized by `proportionality_level` (`horus-policy/references/appraisal-standard.md`).
4. **Write the workplan, version 1.** From `planning-standard.md`: `phases` with dates, `activities` with `depends_on`, `milestones` for every decision point, deliverable, meeting and `client_input`, `cadence` (a PM check-in twice a week, a weekly status note). Mark the client-dependent critical path. If a named constraint makes a longer plan honest, the plan says so and says what is delivered at week four.
5. **Complete the scan and the consultation plan.** Bring the scan to version 1 across the four segments; create or update the `stakeholders` records with `category`, `decision_role`, `influence`, `interest`, `engagement {priority, purpose, format}`; write the consultation plan (`stakeholder-scan-and-consultation.md`). For every priority 1 stakeholder create a `meetings` record of kind `interview` (`conduct_mode: interviewer`, `hypotheses_to_test`) and a `client_request_meeting` action. Priority 1 means an interview of its own inside six working days, so eight to twelve is realistic; the others are covered through group sessions and written questions, not left out.
6. **Prepare the requests.** Draft the request letters and emails and their one-page note now, so that they leave the day the client confirms the list. Confirm each recipient has a sourced `contact.email`.
7. **Deepen the profiles and start the lens.** In the same wave as steps 8 and 9: researchers complete the decision-maker and client-entity profiles and profile the sponsor and the most influential outside actors. Create the `analyses` record of kind `decision_maker_lens` at `draft`. Every brief carries the language line (`delegation.md`). Nothing from a profile reaches client material.
8. **Start the models.** An `analyst` builds the baseline and the skeleton of the appraisal model so that it runs end to end on provisional assumptions (`assumptions` at `status: proposed`, each saying what it stands in for). Real inputs replace them as they arrive.
9. **Produce the kick-off deck.** Create the `deliverables` record (`type: kickoff_deck`, `tier: T1`, `for_meeting`). Write the storyboard yourself in the engagement language: an action title, one message and an exhibit for every body page. Brief a `producer` to render it with `horus-render`, run the five audits and register the version; a fresh `producer` reviews it; fix; `request_approval` under `tier0_tier1_release`; `release_version`. Write the spoken notes for each page in the spoken variety.
10. **Set up and book the kick-off.** On the `meetings` record: `conduct_mode: interviewer`, participants, `decisions_sought`, `agenda`, and the `plan` as a run of show. Create the `proposed` decisions of kind `methodology` and `workplan`, and one of kind `process` for the stakeholder list and disclosure line. Book it with `horus-calendar` for D2 or D3 and send the deck as the pre-read the day before with the invitation (`scheduling-and-email.md`).
11. **Present the kick-off** through the `interviewer` (`alignment-point-protocol.md`, case B). In the meeting, book every later decision point and the check-in slots.
12. **The same day:** capture, send the minutes and the stakeholder requests, create the calendar events, pass the gate, checkpoint.

## Pathway hooks

`Diagnostic lens` shapes the issue tree: regulatory briefs decompose by market failure, compliance landscape and instrument fit; strategy by position, trends, capabilities and choices; institutional by mandate, functions, decision rights and incentives; delivery along the delivery chain; investment by strategic case, demand and affordability; service by user journey, barriers and cost to serve. `Gate criteria variants` adds the pack's lines to `workplan.gates`. `Stakeholder emphasis` says who must be priority 1: regulators and the regulated; line ministries and delivery agencies; the finance ministry; users and front-line staff.

## Client-facing artefact

The kick-off deck, Tier 1, twelve to fifteen pages, each body page proved by an exhibit:

1. Executive summary: what Horus understood, how it will work, what it needs.
2. The decision and the problem as reframed (issue tree).
3. Objectives and scope, in and out (scope map).
4. Pathway and method, including the appraisal and the simulation (method flow).
5. The plan: phases, decision points and their dates, the client's critical path (timeline).
6. Who will be heard: the scan by segment and the consultation plan (actor map and coverage table).
7. The hypotheses to be tested.
8. What we need from you, with owners and dates (table).
9. Risks to the plan and how they are managed.
10. Decisions sought today, in the words the room will accept or reject.
11. The first week.

## Capture after the alignment point

From the transcript and the marks: set the `methodology` and `workplan` decisions to `confirmed` with `made_by`, `forum`, `date`; set `approach` and `workplan` to `approved`; confirm the `process` decision on the stakeholder list and disclosure line, and apply any restriction to `stakeholders.engagement` with the reason in the scan. Record a `client_inputs` entry for every comment with a disposition, `open_questions` with owners, `actions` for introductions and inputs with dates, and sponsor statements of priority as `evidence` of kind `position`. Where the plan changed, append to `workplan.change_log`. Then the decision of kind `gate` for AP1, `request_approval` under `gate_transition`, `set_gate AP1 passed`, `set_phase P2`.

## Pitfalls

- Hypotheses that cannot be wrong. If no evidence could refute it, it is a heading.
- A plan drawn from Horus's own tasks and not from what only the client and third parties can provide.
- A stakeholder list of the usual names: ministries and one federation. Work the four segments and ask who bears the cost and is absent.
- Requests to third parties drafted after the kick-off: each day of delay comes off the consultation window.
- A kick-off deck that presents findings, or shows anything from a profile.
- Pages of text. A page without an exhibit is not finished, whatever the deadline.
- Skipping the independent review because it is "only a kick-off". The first deck sets the bar for the rest.

## Checkpoint template

- `done`: framing with N hypotheses; approach v1; workplan v1; scan v1 and consultation plan; N interview records and requests; deck (DEL id, version); kick-off held (MTG id); minutes and requests sent (COM ids).
- `decided`: methodology, workplan, stakeholder list and disclosure line (DEC ids); directives from the kick-off (CIN ids).
- `learned`: what the sponsor cares about that the request did not say; whom the client is reluctant to have approached; data the client does not have.
- `next`: the Phase 2 research wave; interview plans; the baseline; draft exhibits for the diagnostic.
- `blockers`: unconfirmed decisions; inputs without an owner or a date; inputs and replies awaited, each with record id and date.
- `waiting_on`: what is awaited from outside Horus, while `next` keeps everything that can move meanwhile (`continuity-and-autopilot.md`).
- `wake_at`: the next reminder, chase or deadline.

Source: Barbara Minto, The Pyramid Principle: Logic in Writing and Thinking, 3rd edition, Pearson, 2009, for the issue tree and the storyline; gate AP1 in STATE_SCHEMA.md section 7 and integrity rule 19.
