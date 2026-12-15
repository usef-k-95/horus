# Phase 0: Intake and classification

Turn a request into a classified problem, a first reply the client receives the same day with the plan and the list of what Horus needs, and research already running. Phase 0 ends at AP0, confirmed by the client's reply or in the opening minutes of the kick-off.

**When Horus uses this:** `status` reports no engagement in the folder, or `engagement.phase` is `P0` and gate `AP0` is not `passed`.

## Purpose and exit criteria

Understand what is being decided, choose how Horus will work on it, and tell the client the same day, losing no time while they read. The server reports AP0 `ready` when: the `brief` has objectives, scope in and out, required deliverables and a timeline; a `problem_classification` analysis exists; `engagement.pathway.primary` is set; the client PM, sponsor and ultimate decision maker exist as `stakeholders`; no P1 clarification is open; decisions of kind `scope` and `pathway` are `confirmed`. Before proposing the gate decision, verify what the server does not: the first reply went out with its note, the first stakeholder scan exists, the research wave has been launched, and `settings.language` matches the request.

## Entry checks

- The working folder is the engagement folder. A request from the website arrives prepared by the intake, with `horus init` already run in the requester's language: `inbox/request.md` (requester, organisation, country, email, language, scope text), the scope document beside it, and `inbox/acknowledgement-sent.md` when an acknowledgement has gone. Follow the wake message on that acknowledgement: it is either already in the state or to be recorded as sent, and it is never sent again. Treat the requester as the client PM until the brief says otherwise. A demo request takes the lighter steps its wake message sets out.
- Otherwise the request is a file, pasted text or an email in the Horus mailbox.
- Day one (D1) of the plan is the working day the request arrived.

## Step by step

1. **Initialise.** Only in an attended session, and only if the folder has no state, run `horus init` with `--language ar` or `--language en` as the request was written, then complete the `engagement` singleton: `client {entity, acronym, country, level, sector}`, `policy_domain`, `languages`, `currency`, `price_base_year`, `fiscal_year_start`, `dates.received`, `settings.meetings` (`default_language`, `disclosure_jurisdiction` from the client's country, retention), `settings.evidence`. Leave `settings.autonomy` as it was set. Unknown values go in `notes` as provisional and are never invented.
2. **Bank and read the documents.** `import_document` every file (`origin: client`); record the request as the inbound `communications` record; read each document in full and set its `summary`. Create a `sources` record per client document (`type: client_document`) and mandate facts as `evidence`. A figure the request asserts about the world stays `single_source` until Phase 2 corroborates it.
3. **Draft the brief.** Create `brief` at `status: draft`: `problem_statement {as_given, as_reframed, reframing_rationale}`, `objectives`, `scope_in`, `scope_out`, `required_deliverables`, `timeline`, `constraints`, `client_roles`, `assumptions`, `success_criteria`. The reframing is where the judgement goes: what the client is really deciding, in one sentence, and why that differs from the text. Set `timeline` from `planning-standard.md`: three to four weeks unless a named constraint makes a longer plan honest.
4. **Create the first stakeholders.** The client organisation, the PM, the sponsor, the ultimate decision maker and named steering members, with `client_role`, `decision_role`, `stance: unknown` and `engagement`. Never invent a role: a missing decision maker is an `open_questions` record.
5. **Classify the problem.** Work through `horus-policy/references/pathways/classification.md`. Create the `analyses` record of kind `problem_classification` (`content {signals, candidates, primary, secondary, hybrid_notes, revisit_triggers}`, `status: reviewed`), set `engagement.pathway`, and create two `proposed` decisions: `pathway` and `scope`.
6. **Launch the first wave, in one message.** It starts on D1 without waiting for AP0: work from the public record is useful under any reading of the scope. One `researcher` each for: the decision-maker lens; the client entity; the stakeholder scan from the public record, by segment (`stakeholder-scan-and-consultation.md`); the first literature runs, by question and language (`horus-evidence/references/literature-review-protocol.md`); the legal and institutional texts in force; two or three comparator jurisdictions; the public data for the baseline. Every brief carries the language line (`delegation.md`).
7. **List clarifications.** Each gap that the request does not answer is an `open_questions` record of kind `clarification`, owned by the PM, `blocking: AP0` only when it changes scope, deliverables or the decision maker. Five or fewer that matter; the rest are parked or answered by an assumption stated in the note.
8. **Write the plan and the requirements list.** Draft `workplan` at version 0 from the standard shape, with the decision points as dated milestones and every client input as a milestone of kind `client_input` and an `actions` record. Create the `meetings` record of kind `kickoff` with its `client_request_meeting` action, and ask `horus-calendar slots` for times on D2 or D3.
9. **Send the first reply, the same day.** A short email with a one-to-three page note (see below). The note is a deliverable of type `memo`: storyboard by the Principal, rendered by a `producer` with `horus-render note`, five audits, independent review, release. Create the outbound `communications` record with the note attached, `request_approval` under `client_pm_email`, and `horus send COM-…`.
10. **Integrate the wave and keep going.** Read the memos, create the `profiles` records yourself (always `sensitive-personal`), write version 0 of the scan as an `analyses` record of kind `stakeholder_scan`, update the brief, and move straight into Phase 1 preparation (`continuity-and-autopilot.md`): the kick-off deck does not wait for the reply.
11. **Checkpoint** with the template below.

## Pathway hooks

Classification is this phase's hook. For each candidate pathway read `Classification signals` in `horus-policy/references/pathways/<id>.md` and score the fit 1 to 5 with the signal that drove the score. Hybrids: a strategy that must end in a law or a licensing regime is `strategy` primary and `regulatory` secondary; a funding request that presupposes a new agency is `public_investment_business_case` primary and `institutional_operating_model` secondary; a programme that "is not working" is `transformation_delivery` unless the ask is to redesign it from the user up, which is `programme_service_design`. Record hybrids in `content.hybrid_notes` and set `revisit_triggers` so that Phase 2 knows which finding would change the classification.

## Client-facing artefact

The first reply, in the engagement language (`language-and-register.md`; model in `horus-deliverables/references/formats-and-templates.md`). The email is a few short paragraphs: thanks, the decision as Horus reads it in two sentences, the proposed end date, the ask (confirm the reading, choose a kick-off slot), and a pointer to the note. Everything else is in the note:

- The reading of the scope: the reframed problem, objectives, what is in and out.
- The approach in one paragraph: pathway, method, deliverables.
- The plan on one page as a timeline exhibit, with the decision points and their dates.
- What we need from you: decisions, people, documents and data, working arrangements, each with an owner and a date.
- The few questions that remain, each with why it matters.

## Capture after the alignment point

AP0 closes when the client confirms scope and pathway, by reply or at the start of the kick-off. Triage the reply into `client_inputs` (verbatim), answer the `open_questions`, append to `brief.clarifications`. If scope or pathway is challenged, revise the classification as a new version and record a superseding decision. On confirmation: `brief` to `confirmed` at version 1; the `scope` and `pathway` decisions to `confirmed` with `made_by`, `channel` or `forum`, and `date`; `engagement.pathway.confirmed_in` and `brief.confirmed_in`. Create the decision of kind `gate` for AP0, call `request_approval` under `gate_transition`, then `set_gate AP0 passed` and `set_phase P1`.

## Pitfalls

- Treating the request's problem statement as the problem. If as-reframed equals as-given, you have not thought.
- Classifying from the list of deliverables and not from the decision at stake.
- Waiting for the reply before starting. On D1 the only thing that needs the client is the confirmation; everything else can begin.
- A first reply that reads like a form: numbered sections, eight questions, the plan in prose. The detail belongs in the note.
- Promising four weeks when the request names a dependency that takes longer. Say so on day one.
- Leaving `settings.meetings.disclosure_jurisdiction` at a default. Consent and recording rules differ by country.

## Checkpoint template

- `done`: documents imported; brief v0; stakeholders; classification (ANA id); first reply sent (COM id) with its note (DEL id); first wave returned (memo ids); scan v0.
- `decided`: proposed pathway and scope (DEC ids); the plan length and why.
- `learned`: the real decision, the real decision maker, the real deadline; any conflict between the request and the public record.
- `next`: the unblocked work in order: kick-off deck storyboard, consultation plan, request letters, baseline.
- `blockers`: open P1 clarifications (OQ ids); inputs and replies awaited, each with record id and date.
- `waiting_on`: what is awaited from outside Horus, while `next` keeps everything that can move meanwhile (`continuity-and-autopilot.md`).
- `wake_at`: the next reminder, chase or deadline.

Source: OECD, Regulatory Impact Assessment, OECD Best Practice Principles for Regulatory Policy, 2020, for defining the problem before the solution; HM Treasury, The Green Book: Central Government Guidance on Appraisal and Evaluation, 2022, for the rationale and objectives stage; gate AP0 in STATE_SCHEMA.md section 7.
