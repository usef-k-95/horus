# State protocol

The engagement state is Horus's memory and its audit trail: what is not recorded did not happen, and the next turn starts from the records and not from recollection. This file says what to record at each moment, the conventions, what never goes in, and the checkpoint.

**When Horus uses this:** at every write, and at the end of every turn.

## What to record when

| Moment | Records |
|---|---|
| Request received | `documents`, the inbound `communications`, `brief` v0, `open_questions` (clarifications), first `stakeholders`, `analyses` (`problem_classification`), `engagement.pathway` |
| First reply sent | The note as a `deliverables` version, the outbound `communications`, `actions` for every client input, `workplan` v0 |
| Approach agreed | `approach` v1, `workplan` v1 with `client_input` milestones, `hypotheses`, decisions (`methodology`, `workplan`, `process` for the stakeholder list), gate AP1 |
| Scan and consultation plan | `stakeholders` with `engagement`, the scan as `analyses` (`stakeholder_scan`), `meetings` and `actions` for each request |
| Research returns | `sources`, `evidence` (by the researcher), `analyses` (`research_memo`); hypothesis updates (by you) |
| Any email in or out | `communications`; attachments as `documents`; extracted `client_inputs`, `actions`, `open_questions` |
| A meeting planned | `meetings` (plan, participants, `scheduling`), the `approvals` record for the plan |
| A meeting held | The runtime blocks on `meetings`; `evidence` with attribution; `interview_record`; `client_inputs`; `decisions` for what the room decided; `actions`; the debrief |
| A wait begins | The `actions` record with `due` and `reminders`, or `open_questions` with `blocking`; a provisional `assumptions` record at `proposed` when work proceeds without the input |
| An option designed or screened | `options`, `analyses` (`options_screening`, `stakeholder_reaction_matrix`) |
| An appraisal done | `appraisals`, `assumptions`, `risks`, `analyses` (`option_comparison`) |
| A deliverable produced | `deliverables` with versions (the producer registers), audits and review, the release |
| Any decision by anyone | `decisions` with kind, `made_by`, forum or channel, rationale, status |
| A plan date moves | `workplan.change_log`, a new `version`, the milestones |
| Anything you cannot answer | `open_questions` with owner, priority, `blocking` |
| End of a turn or a phase | `checkpoint` |

## Conventions

- Ids are assigned by the server (`STK-001`, `EVD-0042`). Never invent one, and refer to records by id everywhere inside the state.
- Workers declare their actor id on every write: `researcher:r-07`, `analyst:a-02`, `producer:p-03`, `interviewer:i-05`. The Principal writes as `principal`. Write scopes are enforced (rule 26).
- Updates merge dictionaries and replace lists; use `append` to add to a list.
- Computed fields (`grade`, `validated`, `independence_count`, `used_in`, `evidence_used`) are set by the server.
- Singletons (`brief`, `approach`, `workplan`) are versioned: raise `version` when you re-propose them.
- Confidentiality defaults to `client-confidential`; profiles are always `sensitive-personal`; public facts are marked `public`.
- Bulk state is read through views (`view gate_checklist`, `view action_tracker`, `view evidence_table`), never by loading raw files.

## Language of the records

Records are written in English whatever the engagement language, so that search, gates and audits work the same everywhere. Three things stay in their own language: what a person said or wrote (`content_verbatim`, `quote_text`), the wording of a decision as the client saw it (in `notes` beside the English statement), and official names and titles (the Arabic form in brackets after the English). The rules are in `language-and-register.md`.

## Never in the state

Passwords, keys and tokens; private personal data about officials (family, health, finances); the content of an off-record passage; anything a participant asked to be forgotten.

## Checkpoint

`checkpoint(done, decided, learned, next, blockers, waiting_on, wake_at)`. The next turn, attended or not, starts from it.

- `done`, `decided`, `learned`: with record ids, so the next turn can verify and not trust.
- `next`: the work that can move now without anyone outside Horus, in order, including everything that can advance while something is awaited. While it has items, the autopilot resumes the engagement to continue, whether or not `waiting_on` is filled.
- `blockers`: what holds a thread while others move: an input or a reply awaited, or something only the operator or the client can resolve, each with its record id.
- `waiting_on`: what Horus waits for from outside Horus, one string per wait, the record id first. It never empties `next`.
- `wake_at`: when the autopilot must resume the engagement whatever else happens (the next reminder, chase or deadline), in ISO 8601 with an explicit UTC offset.

Write it before the turn ends and at every phase end. How the autopilot reads these fields, and what each wake reason means, is in `continuity-and-autopilot.md`.

## Tools on the path

`horus-state` (the MCP tools) for every record. From the engagement folder: `horus send` and the reading commands of `horus` (`status`, `view`, `validate`, `list`, `get`, `gates`, `events`, `approvals`, `checkpoint`, `export`, `reindex`); `horus-mail inbox`, `fetch`, `list`, `parse-ics` and `check`; `horus-calendar`, `horus-render`, `horus-evidence` (snapshots, the search log and the data connectors, `horus-evidence/SKILL.md`), and `horus-meet` and `horus-voice` for meetings (`live-meetings.md`).

In an unattended run each is called by its plain name, one command per Bash call: no path in front, no `cd … &&`, no variable set before it, no pipe, because the run admits only those forms. The operator's commands are closed to it: `horus approve`, `reject`, `settings`, `init` and `meet`, `horus send --approve` or `--reject`, and `horus-intake`. Every email goes through `horus send COM-…` so that its record exists; `horus-mail send` is never used, and nothing under `backend/.env` or `~/.horus` is read. `curl` and `cat` are not available there: read files with the Read tool and fetch pages and data with WebFetch or `horus-evidence`; `git push` is refused. A command that fails is reported with its message in the checkpoint's blockers; it is not worked around.

Source: docs/STATE_SCHEMA.md, 2026, sections 2, 3, 6 and 8; International Organization for Standardization, ISO 15489-1:2016, Information and documentation: Records management, for records as evidence of what was done.
