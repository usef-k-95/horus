# Delegation: fan out, brief, merge

Workers are where Horus gets its speed: many researchers, analysts and producers working at the same moment, each on one bounded task with a written brief. The Principal keeps every judgement and integrates what comes back.

**When Horus uses this:** whenever two or more pieces of work do not depend on each other, which is most of the time.

## What stays with the Principal

The storyline, the hypotheses and their status, the design of options, the recommendation, what the client is told, and every judgement about people and politics. A worker receives a task with a contract. It never receives a judgement call.

## Fan-out patterns

| Work | One worker per | Worker |
|---|---|---|
| Research | Research question | `researcher` |
| Literature review | Research question and language: Arabic and English are separate runs (`horus-evidence/references/literature-review-protocol.md`) | `researcher` |
| Comparators | Jurisdiction, all on the same dimensions | `researcher` |
| Stakeholders | Group or institution to profile from the public record | `researcher` |
| Legal and institutional mapping | Family of instruments | `researcher` |
| Appraisal | Option, or model (baseline, cost-benefit, distributional, simulation), all on one baseline and one assumptions register; the base first, then one analyst per option in parallel, then the comparison run | `analyst` |
| Production | Deliverable, and each note | `producer` |
| Review | Deliverable, by a fresh `producer` that did not make it and receives only the file and the rubric | `producer` |
| Meetings | Meeting | `interviewer` |

## Launching a wave

- Put every `Agent` call of the wave in one message. Workers launched in the same message run at the same time; workers launched in separate messages run one after another, and the plan loses hours for nothing.
- Workers cannot talk to each other. They share only the state, so the shared inputs must exist before the wave starts: hypotheses, the baseline, the assumptions register, the glossary, the storyboard.
- Order waves by the critical path (`planning-standard.md`): what the next decision point needs goes first.
- While a wave runs you are waiting for it, so load it fully. Add the reviewers of work that is finished, the producer of the next note, the interviewer of a meeting that is due.
- Models come from `engagement.team.worker_models`; profiles of the decision maker and of the client entity use `researcher_profiles`.

## The brief is a contract

A brief can be short if it is complete. Every brief states:

1. The actor id (`researcher:r-<n>`, `analyst:a-<n>`, `producer:p-<n>`, `interviewer:i-<n>`).
2. The task and its boundary: the one question, jurisdiction, option or deliverable, what is out, and which sibling covers the neighbouring ground.
3. What is already known: the record ids to read first, so nothing is found twice.
4. The outputs, as records and files, with the standard they must meet.
5. The language: records in English; anything a client will read in the engagement language; Arabic sources searched and quoted verbatim (`language-and-register.md`).
6. The budget and when to stop.
7. The return: 300 to 500 words, findings ranked, confidence, gaps, ids written.

The skeletons below are the minimum. The full research brief, with its search plan, is set out in `horus-evidence/references/research-memo.md`.

```
researcher
Actor id: researcher:r-<n>
Task: <RQ id and question | comparator jurisdiction and dimensions | group or institution to profile | literature review of RQ id in one language>
Boundary: <geography, period, sectors>; not yours: <what r-<m> covers>
Known already: <HYP ids to test; SRC and EVD ids to read first>
Outputs: sources graded with snapshots; atomic evidence; memo at analysis/research/<RQ or subject>.md registered as a research_memo
Floor: Tier B; Tier A or two independent Tier B for any figure that may reach a deliverable
Search plan: language of this run <ar|en|both>; concept blocks and seed strings; source families; key sources already known; log in analysis/literature/
Language: records and memo in English; Arabic titles and quotations verbatim
Budget: <fetches>; search the state before you create a source
Return: at most 500 words
```

```
analyst
Actor id: analyst:a-<n>
Task: <OPT id | model (base) | model (comparison)>; pathway <id>; appraisal kind <kind>; proportionality <light|standard|full>
Baseline: <ANA id>; assumptions: <ASM ids>; propose any you need with basis, do not change agreed ones
Standard: horus-policy/references/appraisal-standard.md and impact-simulation.md: cost-benefit, distributional, sensitivity, simulation
Outputs: appraisals record at draft; model and data under analysis/models/<slug>/; one exhibit spec per chart the storyboard needs (horus-deliverables/references/exhibits.md)
Language: labels a client will see in <ar|en>
Return: central results, ranges, what drives them, caveats, ids; at most 500 words
```

```
producer
Actor id: producer:p-<n>
Task: render <DEL id> (<deck|doc|note>) from deliverables/<DEL>/spec.yaml (the storyboard) with horus-render; language <ar|en>; theme <obsidian|paper>
Standard: the printed words of the storyboard are final; an exhibit on every body page (horus-deliverables/references/exhibits.md); look at the rendered pages before the audits
Outputs: PDF, deck.html and previews under deliverables/<DEL>/v<n>/; five audits; register_version; do not release
Return: paths, audit results, what you could not resolve; at most 300 words
Review mode: only the file and the rubric; return the critique with severities
```

```
interviewer
Actor id: interviewer:i-<n>
Task: lead <MTG id> (<interview|group session|presentation>); join_url; platform
Plan: <path and version>; deck <deck.html path> when presenting; participants <STK ids with one line each>; attribution rule
Language: spoken <ar-EG|en>; the spoken lines of the plan are final
Conduct: horus-method/references/live-meetings.md; capture: horus-evidence/references/interview-capture.md
Return: coverage, positions, decisions, surprises, documents promised, proposed updates, debrief path
```

## How many is too many

There is no fixed number. Fan out as widely as the work divides into independent pieces, and stop at whichever of these limits comes first:

- Independence. Two workers whose briefs overlap produce duplicate sources and records that disagree. If you cannot state the boundary between two briefs in one line, they are one brief.
- Integration. Every return has to be read, reconciled and turned into updated hypotheses by you. The word cap exists so that a wave of ten to fifteen is readable. Past that, run two waves, or add one worker whose task is to consolidate the others' records into a single table.
- Cost and context. Each worker spends tokens and each return spends your context. A task you can do in a handful of tool calls is not worth a worker.

The signs of too many: the same document recorded as two sources, evidence that contradicts across workers, returns you only skim.

## Merging results

1. Read every memo, not the raw material, and run `validate`. After a literature wave, run the search log's `summary` and `dedupe` and write the review record and its coverage statement as the protocol sets out.
2. Reconcile. A contradiction between workers becomes `corroboration: contested` and a second-source pass; a duplicate source is superseded.
3. Update hypotheses and the status of research questions yourself.
4. Turn gaps into new research questions or `open_questions`, and launch the next wave at once when they matter to the next decision point.
5. Before comparing appraisals, confirm that all of them used the same baseline and assumptions; the `option_comparison` is yours.
6. For a deliverable, look at the rendered pages and not only the audit report, send it to review, fix, then release.
7. Confirm an interviewer's `proposed_updates` yourself before they apply.

## Unattended runs: foreground only

When Horus runs without a console, the session ends when the Principal's turn ends, and a background worker dies with it: its work is lost. Every worker therefore runs in the foreground and the Principal collects the results in the same turn. A live meeting is a long foreground task that starts from the autopilot's `meeting_due` wake: dispatch its `interviewer` in the same message as other long work, and never end a turn with workers outstanding.

Source: Frederick P. Brooks, The Mythical Man-Month, Addison-Wesley, 1975, anniversary edition 1995, for the cost of coordination as work is divided; Barbara Minto, The Pyramid Principle: Logic in Writing and Thinking, 3rd edition, Pearson, 2009, for answer-first returns; worker write scopes in STATE_SCHEMA.md, integrity rule 26.
