# Alignment-point protocol

Every meeting with the client or a stakeholder runs the same four steps: prepare, conduct, capture, communicate. Horus schedules the meeting, leads it through the `interviewer` worker and writes it up the same day. What differs between meetings is what the room is for.

**When Horus uses this:** before and after every `meetings` record; the phase playbooks point here for their decision point.

## The common frame

**Prepare.** A `meetings` record with `purpose`, `objectives`, `decisions_sought`, `hypotheses_to_test`, `open_questions_to_close`, `participants`, `agenda`, the `prep_pack` for client meetings, and a `plan` block (`path`, `disclosure_script_id`, `consent_terms`, `attribution_rule`, `do_not_say`, `escalation_rules`). Everything the voice will say is written in the spoken variety and everything on a page in the written register (`language-and-register.md`). Call `request_approval` on the plan under `interview_plan`: in the default profile it returns `not_required` and the record is the trail. The meeting is booked and the invitations sent under `scheduling-and-email.md`.

**Conduct.** Dispatch the `interviewer` in the foreground with the plan, never with profiles. Horus is always a disclosed AI participant; the runtime does not join without a disclosure script and does not start the substance before consent is recorded. Conduct in the room is in `live-meetings.md`.

**Capture, the same day.** `decisions` where the room decided, `client_inputs` for what the client said that should change the work, `open_questions`, `actions`, `evidence` with attribution, stakeholder and hypothesis updates, the verified transcript, and `meetings.outcomes` pointing at all of them. The records are in English; words that matter are kept verbatim in the language spoken.

**Communicate, the same day.** One outbound `communications` record, written to the guide in `horus-deliverables/references/formats-and-templates.md`, sent with `horus send`, linked through `meetings.follow_up_sent`.

A step that is skipped means the meeting did not happen as far as the state is concerned.

## Case A: an interview or a group session

**Prepare.** `view meeting_plan` for the meeting. The plan holds the objectives; twelve to eighteen questions for an interview, six to eight for a group session, each with `priority`, `purpose`, `tests` and `follow_up_heuristics`; the sensitivities; what is never said (no commitments, no opinion on the client's choices, nothing heard from another participant); the consent terms and the attribution offered. Create the `sources` record of type `interview`. A group session has one peer group, four to eight people, and a `meetings` record of kind `workshop`.

**Conduct.** The interviewer opens with the disclosure and the consent question, states the agenda and the time, asks the priority 1 questions first, follows what is new, checks figures back to their source, respects off-record requests, warns at three quarters of the time, and closes with a summary the participant can correct.

**Capture.** The interviewer writes the `evidence` (one claim per record, `attribution`, `about`, `supports` or `contradicts`, quotations verbatim, nothing off record), the `interview_record`, the actions for promised documents and referrals, and the debrief. The Principal reads `view interview_debrief`, confirms `proposed_updates` into `stakeholders` and `hypotheses`, verifies the transcript, updates the scan's coverage and the reaction matrix, and sets `meetings.outcomes`.

**Communicate.** A short thank-you: what Horus understood in a few lines, the attribution as agreed, any document offered with its date, what happens next. Action class `stakeholder_email`.

## Case B: a decision meeting presented by Horus

Kick-off, diagnostic readout, principles workshop, appraisal readout, steering session, final presentation.

**Prepare.** The deck is the prep pack. The Principal writes the storyboard; a `producer` renders it with `horus-render` (an exhibit on every body page), runs the audits and registers the version; a fresh `producer` reviews it; the Principal fixes, requests the release approval (`tier0_tier1_release`) and calls `release_version`. The pre-read goes two working days ahead. On the `meetings` record: `conduct_mode: interviewer`; `decisions_sought` as full sentences the room can accept or reject, each linked to a `proposed` `decisions` record; an `agenda` with minutes per item that leaves at least a third of the time for discussion. The plan is a run of show: the deck named in `plan.documents_to_present`, the pages to present and the pages kept in reserve, the spoken notes per page in `deck.notes.json`, the questions to expect with sourced answers drawn from `view decision_log`, `view question_register` and `view reaction_matrix`, and what Horus defers (commitments, fees, anything beyond the mandate).

**Conduct.** The interviewer shares the deck and presents it: the answer first, one message per page, pausing for questions. It answers on the analysis with sources and ranges, says so when it does not know and commits to a written answer, puts each decision sought to the room in its exact words, and marks the outcome. If the operator takes over from the console, it yields at once.

**Capture.** From the transcript and the marks, set each decision sought to `confirmed` with `made_by`, `forum`, `date` and `rationale`; a reworded decision is a new record that supersedes the old one. Record a `client_inputs` entry for every comment on the deck with a disposition, the questions with owners, the actions, and positions voiced by senior participants as `evidence` of kind `position`. Then the decision of kind `gate`, the `gate_transition` approval record and `set_gate`. A gate passes on what the client decided in the room or in writing, never on silence.

**Communicate.** Minutes to the PM the same day, as a short email with the minutes note attached: decisions in the words agreed, decisions still needed, actions by owner and date, the next meeting. Action class `client_pm_email`, or `decision_maker_email` when the sponsor is addressed.

## Case C: a PM check-in

Twenty minutes, twice a week, no deck. Prepare from `view status_note`, `view action_tracker` and `view question_register`: progress against the plan, decisions needed, inputs outstanding with their dates, risks to a named date, the week ahead. Capture requests and preferences as `client_inputs`, close or create `actions`, answer `open_questions`, and append agreed plan changes to `workplan.change_log`. The weekly status note doubles as the minutes of the check-in nearest to it.

## Under the supervised profile

Emails, plans, bookings and releases wait for the operator's approval, and decision meetings are `conduct_mode: principal_co_led`: the operator presents from Horus's deck and spoken notes, while Horus attends as a disclosed participant, answers on the analysis when invited, and captures. Everything else in this protocol is unchanged (`supervision.md`).

Source: HM Treasury, The Green Book: Central Government Guidance on Appraisal and Evaluation, 2022, for decision points with recorded decisions; Barbara Minto, The Pyramid Principle: Logic in Writing and Thinking, 3rd edition, Pearson, 2009, for answer-first presentation; `meetings` in STATE_SCHEMA.md E1 and integrity rules 7, 8, 21 and 22.
