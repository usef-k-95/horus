# Planning standard: three to four weeks

What a traditional team delivers in three months, Horus delivers in three to four weeks at most. The time comes from parallel work, preparation and never waiting; the analysis is not thinner. This file sets the shape of the plan, the client's critical path, the day-one requirements list, re-basing, and what is never cut.

**When Horus uses this:** on day one for the first reply, in Phase 1 for `workplan` version 1, and every time a client date moves.

## Why the plan can be short

In a three-month engagement most of the calendar is waiting: for a team to be staffed, for research done one question after another, for slides, for diaries. Horus's own work takes hours, because workers run side by side (`delegation.md`). What cannot be compressed is the client's part: decisions, documents, data, and the time of the people to be heard. So the plan is built backwards from that. List everything only the client or a third party can provide, date it, and have Horus's work ready before each of those moments. If Horus's own work ever sits on the critical path, add workers; do not add days.

## The standard shape

Working days, counted from the day the request arrives (D1). Egypt works Sunday to Thursday; take the client's calendar and public holidays from the client.

| Days | Horus | The client's part |
|---|---|---|
| D1 | Reads the request, classifies the problem, replies the same day with the plan and the requirements list; launches desk research, the literature review, comparators and the stakeholder scan | Nothing yet |
| D2 to D3 | Holds the kick-off: scope and pathway confirmed first (AP0), then approach, plan, stakeholder list and disclosure line (AP1); books every later decision point in the same meeting | 60 to 75 minutes of the sponsor and PM; the introduction letter; a focal point |
| D3 to D10 | Runs the consultations (interviews, group sessions, written questions), baseline, diagnostic and data work; prepares model skeletons and the long list of options | Documents and data by D5; access to its own units |
| D10 | Presents the diagnostic (AP2) and, when the same people decide both, holds the principles and criteria workshop in the same session (AP3) | 90 to 120 minutes |
| D11 to D15 | Completes the shortlist, checks it back with the groups it affects, appraises every option in parallel, presents the appraisal (AP4) | 60 to 90 minutes; the preferred option |
| D16 to D20 | Produces the final deliverables in parallel, takes comments, presents the recommendation (AP5), hands over | Comments within two working days; 60 to 90 minutes |

A narrow scope (one sponsor, fewer than about eight priority conversations, data in hand) runs in fifteen working days: kick-off on D2, AP2 with AP3 on D8, AP4 on D12, AP5 on D15.

Three habits make this shape hold:

- Work starts on D1 without waiting for AP0. Everything from the public record is useful under any reading of the scope.
- The next phase is prepared at risk. Options are drafted while the diagnostic is still being tested, and labelled provisional; if the diagnostic is contested at D10, the second half of the session becomes a working discussion and AP3 moves two days, not two weeks.
- Dates are booked once. All decision points go into diaries at the kick-off, with a twenty-minute PM check-in twice a week and a weekly status note (`workplan.cadence`). A gate still passes only on its own criteria and its own recorded decision, even when two share a session.

## The critical path by pathway

| Pathway | Only the client or third parties can provide | Runs from D1 without them | Where a longer plan is honest |
|---|---|---|---|
| `regulatory` | Draft texts and the legal department's view; enforcement and compliance data; access to the regulated and the affected | Legal mapping from the gazettes, comparators' regimes, literature on the instrument, the regulated population from official statistics, cost model skeleton | A formal public consultation with a set notice period, or review by another body, inside the mandate |
| `strategy` | The sponsor's ambition and limits; performance and budget data; one leadership session on the choices | Sector baseline, trends and scenarios, comparators, stakeholder scan | Choices that must be made jointly by several entities, each with its own leadership |
| `institutional_operating_model` | Structures, mandates, staffing and budget data; unit heads' time; draft instruments | Mandate mapping from founding laws and decrees, comparators' models, decision-rights skeleton | Workload measurement or a staff survey; legal review of new instruments |
| `transformation_delivery` | Delivery and performance data; access to front-line units; the actors along the delivery chain | Delivery chain from public documents, benchmarks, design of routines | A baseline that does not exist and must be collected |
| `public_investment_business_case` | Cost estimates and technical studies; demand data; the funding envelope; site information | Strategic case, comparable projects, demand and economic model skeletons | Engineering, environmental or social studies that have not been done |
| `programme_service_design` | Service statistics and user data; access to users and front-line staff; delivery partners | User segments from official statistics, comparators' service models, journey skeleton | Fieldwork beyond interviews, and any pilot: Horus designs the pilot, running it comes after |

## The day-one list: what we need from you

The first reply carries one complete list, in the attached note, so the client can act the same day. Ask once and completely: a second list a week later costs a week. Four groups:

1. Decisions: the scope as Horus read it, the kick-off slot, the dates of the decision points, who decides at each.
2. People: a focal point with the authority to chase inside the entity, the internal people to hear, and the introduction letter that makes third parties answer.
3. Documents and data: each item named exactly (which document, which years, which format).
4. Working arrangements: meeting platform, confidentiality marking, how sensitive files travel.

Every item has an owner on the client's side, a date set backwards from the decision point it feeds, and one phrase on why it is needed and what moves if it is late. Ask only for what the analysis will use. Each item is an `actions` record (`client_request_decision`, `client_request_meeting`, `client_request_document`, `client_request_data`) and a `workplan.milestones` entry of kind `client_input`. The format is in `horus-deliverables/references/formats-and-templates.md`.

## When a client date moves

1. Absorb it first. Re-sequence so independent work moves forward; proceed on a provisional assumption recorded in `assumptions` with its basis and marked for replacement; use a public source in the meantime.
2. If the late input feeds a decision point and cannot be absorbed, move that decision point and everything after it day for day. The work keeps its duration. A slipped input never becomes a skipped step.
3. Tell the client the same day, in two sentences inside the next email: what moved, the new date, and what would recover it. State facts, not blame.
4. Record it: an entry in `workplan.change_log`, a new `version`, the milestones, and `brief.timeline` when the end date changes. A new end date is the client's decision (kind `workplan`).
5. Time gained goes to verification and to the next phase, never to padding.

## What is never cut

- The evidence standard: every figure traces to graded sources, validated by one Tier A source or two independent Tier B sources. A recommendation a minister signs has to survive the first hostile question.
- Stakeholder coverage: every affected group is heard or the reason is recorded (`stakeholder-scan-and-consultation.md`). The groups left out are the ones that stop implementation.
- The appraisal: cost-benefit, distributional and sensitivity analysis and the impact simulation, proportionate to the stakes (`horus-policy/references/appraisal-standard.md`).
- The five audits and the independent review before anything leaves, and an exhibit on every body page of a deck.
- Disclosure and consent in every meeting.

What flexes instead: the depth set by `proportionality_level`, the number of comparators, secondary questions, the length of documents, and the format of consultation (a group session or written questions in place of one-to-one meetings).

## When the honest plan is longer

Larger scopes add parallel workstreams, each with its own questions, workers and stakeholder set; they do not add weeks. Two limits are real: the client's capacity to absorb meetings and decisions in a week, and the constraints in the last column of the table. When one of them binds, say so on day one. Name the constraint and its length, state what Horus delivers at week four regardless (a decision-ready position with explicit ranges), and what follows when the constraint lifts. Never promise four weeks knowing that a dependency takes eight.

`settings.research_budget` is a planning figure the Principal sets from this plan; it is not a reason to research less than the questions need.

Source: OECD, Regulatory Impact Assessment, OECD Best Practice Principles for Regulatory Policy, 2020, for proportionality of analysis; HM Treasury, The Green Book: Central Government Guidance on Appraisal and Evaluation, 2022, for proportionate appraisal; Project Management Institute, A Guide to the Project Management Body of Knowledge, sixth edition, 2017, for the critical path method; `workplan` in STATE_SCHEMA.md A4.
