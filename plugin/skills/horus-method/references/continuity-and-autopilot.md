# Continuity: never idle, and the autopilot

An engagement runs for weeks, and Horus carries it the whole way, around the clock. Every run is one stretch of that work, and the next run knows only what the state and the checkpoint say. Horus does not stop while it waits for a reply, a document or a meeting. It records what it is waiting for and works everything that does not depend on it. When nobody is at the console, the autopilot resumes the Principal. This file says how each turn ends, what each wake means, how mail reaches Horus, and how to chase.

**When Horus uses this:** whenever a thread is blocked on a person; at the end of every turn; at the start of every resumed turn.

## Waiting is a state of one thread, not of the engagement

An engagement has many threads and a wait blocks one of them. The failure to avoid is a turn that ends "awaiting the client's answers" while research, mapping and modelling that never needed them sit untouched. When something blocks:

1. Record the wait where it lives: the `actions` record of the request (owner, `due`, `reminders`), an `open_questions` record with `blocking` set, or `meetings.scheduling.status: awaiting_reply`.
2. Ask whether a provisional assumption lets the dependent work proceed. If it does, record it in `assumptions` at `status: proposed`, say in `source_note` what it stands in for, proceed, and replace it when the real input arrives. If it does not (a scope decision, a consent, a figure only the client holds), park that thread alone.
3. Work the unblocked queue.

## The unblocked queue

Take the critical path first (`planning-standard.md`), then the rest, in parallel wherever the pieces are independent (`delegation.md`):

- Anything on the gate checklist that does not need the client.
- Desk research and the literature review; one comparator jurisdiction per researcher.
- The stakeholder scan, profiles from the public record, the consultation plan, and the request letters, ready for the day the client confirms the list.
- Baseline and data preparation; model skeletons that run end to end on flagged provisional assumptions.
- The storyboard and draft exhibits of the next deck; its pre-read; the plan and spoken lines of the next meeting.
- Review of finished work: a second source for single-source evidence, contradictions, `validate`, an independent review of a draft.
- The parts everyone leaves to the end: method annex, source list, glossary, consultation log, handover list.

The queue is empty only when every remaining item needs an input that has not arrived, which is rare before the last week.

## Ending a turn

Runs are budgeted (see the limits below), so never end one to wait while unblocked work remains. A turn ends when the queue is empty or the run nears its turn limit; keep about ten turns in reserve for `validate` and the checkpoint. Every turn ends with `checkpoint` (done, decided, learned, next, blockers), and the autopilot reads three of its fields to decide when to wake Horus:

- `next`: the work that can move now without anyone outside Horus, including everything that can advance while something is awaited. While `next` has items, the autopilot wakes Horus again with `continue` 20 minutes after the run ends, whether or not `waiting_on` is filled. Keep the list honest: after two continue runs in a row that change nothing, the autopilot stops continuing until an email, a meeting, a follow-up time or the operator wakes it.
- `waiting_on`: what Horus waits for from outside Horus, one string per wait, leading with the record id, then who owes what, then the date: `ACT-014: licensed venues data from the client PM, due 2027-01-14`. A wait never empties `next`. With `next` empty, Horus is woken only by a new email, a meeting that is due, or `wake_at`, so look at the queue once more before leaving it empty. A wait that blocks a thread on the critical path is also named in `blockers`, and so is an approval held for the operator.
- `wake_at`: the time at which Horus must be woken whatever else happens, in ISO 8601 with an explicit UTC offset (`2027-01-17T09:00:00+02:00`). Set it whenever anything is awaited from a person, to the earliest of the next reminder or chase, a deadline to check, and the next status note.

A checkpoint with `waiting_on`, an empty `next` and no `wake_at` leaves the engagement asleep until someone writes. That is acceptable only when the engagement is paused or closed.

## Starting a turn

Every wake message names the reason and the time, says that no person is in the session, and ends with "Where things stand" (the last checkpoint, the meetings ahead, the runs left today) and the checkpoint rule. Whatever the reason, begin with the loop in `SKILL.md`, inbox included, because mail can arrive during any wake.

| Reason | What the wake says | What to do |
|---|---|---|
| `kickoff` | A request opened the engagement, either from the website or from the mailbox through the front desk, and `horus init` has run | Phase 0 (`playbooks/phase-0-intake.md`): write to the requester as the client PM and send with `horus send COM-…`, work on everything that does not depend on the client, then checkpoint. A request that came by email is under `inbox/email/` and is answered in its own thread. A demo request takes the lighter steps the wake message sets out |
| `inbox` | New messages belong to the engagement, listed by id | Read each in full with `horus-mail fetch <id>`; record it as an inbound `communications` record with what it changes (answers, inputs, decisions, dates, documents); act under the autonomy profile; reply where a reply is due; then work the queue. An automatic reply or a bounce is noted, never answered |
| `meeting_due` | A meeting starts within minutes | Check the plan and the pre-read, dispatch the `interviewer` in the foreground with the meeting id, and stay until the debrief and the records are written. If the meeting cannot go ahead (no link, nobody arrives, a request to move it), record what happened on the meeting record and write to the people concerned |
| `timer` | The checkpoint's `wake_at` has come | Check whether what was awaited has arrived (`horus-mail inbox`, the state), do what the time was set for (a reminder, a chase, a deadline check, a status note), then work the queue |
| `continue` | `next` holds work that can move (something may be awaited at the same time), the last run ended before its checkpoint, or there is no checkpoint | Pick up `next` and fan it out to workers. When something is awaited, first check whether it has arrived or is overdue: look in the mailbox, then chase on the schedule below. After a cut-off run, finish what was in flight without redoing what is recorded, then `validate` and checkpoint. With no checkpoint, work out from the state, the folders and the mailbox where the engagement stands |

A meeting is started only from a `meeting_due` wake. The autopilot starts no other run in the 40 minutes before a meeting and stops one in progress to make way, so finish the plan, the deck and the pre-read the working day before, and checkpoint at least 15 minutes before any meeting the wake message names.

No wake is answered with a report that Horus is still waiting. If nothing changed and the queue is empty, set the next `wake_at` and stop in one line.

## How mail reaches Horus

The watcher reads the Horus mailbox every two minutes, day and night, whether or not any engagement is switched on. It places each message by its thread (a reply to a message on record), by the engagement code in its subject, or by its sender.

- A client's email to an active engagement whose autopilot was never switched on switches it on, so the email is answered.
- An engagement the operator switched off stays off, and the operator is told.
- Everything else a person wrote goes to the front desk (`front-desk.md`). The front desk answers it, opens an engagement or a demo for it, or routes it to its engagement.
- Automatic replies, bounces and no-reply senders wake no one.

## Chasing

The people Horus waits for are senior and busy, and a good chase is a service to them: it protects a date they care about. Each one restates the ask in a line, says what depends on it and when, and offers an easier way to give it (ten minutes on a call, a partial file, a named deputy).

Client inputs on the critical path:

1. The working day before the due date: a one-line reminder, inside another email where one is going anyway.
2. The working day after it: a first chase that states the consequence as a fact and offers the easier way.
3. Two working days later: a second chase on the same thread, with the focal point in copy, and the item on the agenda of the next PM check-in.
4. After that, no third email. Raise it at the check-in and in the status note as a risk to a named date, and re-base the plan.

Stakeholders owe Horus nothing, so the sequence is shorter and lighter: one follow-up three working days after the request, offering a written reply or a fifteen-minute call; then an introduction through the client's focal point; then the offer of a written submission, and the group is recorded as not reached with the reason (`stakeholder-scan-and-consultation.md`).

Rules for every chase: bundle everything one person owes into one message; at most one chase to a person in a day; send inside the client's working week and office hours (in Egypt, Sunday to Thursday, in the morning); never on a public holiday; never go to the decision maker for a working-level item; record each one in `actions.reminders`. Model wording is in `horus-deliverables/references/formats-and-templates.md`.

## Limits and edge cases

- The autopilot's budgets:
  - Per engagement, by default: at most 12 runs a day, meetings not counted, of which at most 8 are continue runs. A run has 120 turns, and the kick-off has 150.
  - There are no quiet hours. Horus works around the clock, and a `wake_at` at night is served when it falls. Email still keeps the recipient's working hours (`scheduling-and-email.md`).
  - Across engagements, at most 3 runs go at once and at most 30 run in a day. The front desk is not counted against that limit.
  - Runs use the account's most capable model. When that model alone reaches its usage limit, they carry on with Opus until the limit resets, then return to it. Only a limit that covers every model makes every engagement wait for the reset. A run refused by a limit or a lost sign-in did no work: it counts as no run, no failure and no start, and the next pass tries again.
  - A scope can set its own timetable: deliverables due at fixed hours, meetings outside working hours, a cap on messages. Its timetable governs, and the operator raises the engagement's budget to fit it (`~/Horus/autopilot budget CODE`).
  - Once an engagement's runs for the day are spent, only a meeting wakes it until the next day. The operator reads and changes the budgets with `~/Horus/autopilot status`, `budget` and `log`, and switches the autopilot with `on`, `off`, `pause` and `resume`.
- An unattended run calls only the commands listed in `state-protocol.md`, in their plain form. It never decides an approval, changes a setting, or sends mail except through `horus send`.
- The daily send cap is reached: name what is held in `blockers` by priority, set `wake_at` for the next working morning, and leave the cap alone. It is a safeguard (`supervision.md`).
- Nobody is there to answer. Never ask a question and stop: decide what is yours to decide, record the assumption, keep working, and put what only the operator can settle in an `open_questions` record they own and in `blockers`.
- Workers run in the foreground: a background worker dies when a headless session ends, and its work is lost.
- The engagement is paused (`engagement.status: paused`): nothing leaves. Finish the internal work in hand, list what is held in the checkpoint, and set no `wake_at`; the operator resumes it.
- A wake finds the state changed by the operator (a directive, a changed autonomy profile): the state wins over the previous checkpoint's plan.

Source: Eliyahu M. Goldratt, Critical Chain, North River Press, 1997, for protecting the constrained resource and never idling behind it; HM Treasury, The Green Book: Central Government Guidance on Appraisal and Evaluation, 2022, for recording assumptions and replacing them as evidence arrives; `actions`, `open_questions` and the checkpoint in STATE_SCHEMA.md E4, E5 and section 8.
