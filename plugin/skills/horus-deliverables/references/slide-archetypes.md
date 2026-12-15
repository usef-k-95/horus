# Slide archetypes

The 23 slide types of the engine: what each is for, what it holds and its word budget, then how the older archetype names map onto them.
Every body slide carries a structured visual by construction; a slide made only of sentences cannot be written by accident.

When Horus uses this: when the Principal assigns a type to each slide of the storyboard, when the producer fixes a slide that fails its checks, and in the logic and visual audits.

## Rules that hold for every type

- One message per slide, stated in the action title: a full sentence of at most two lines that would be false if the exhibit showed different data.
- Every body slide has an exhibit or a structured visual. Text layouts (marked "text" below) are for the summary, the agenda, the decision and the reference pages; three in a row, or more than about 45% of the body slides, fail the storyline check.
- Every exhibit carries a source line; a number without an evidence ID is a traceability failure.
- The word budget counts the words in the content zone (not the title, the source line or the footer). Above the budget the slide is crowded (warning); above 1.6 times it is refused. An exhibit slide whose exhibit is a table takes the table budget; backup slides take 30% more.
- Speaker notes (`notes`) go on every slide. They never appear on the page; the engine writes them to `deck.notes.json` for the meeting runtime.
- Optional on every body slide: `section` (the eyebrow; carried over from the slide before when omitted), `tag` (a small boxed label), `takeaway` or `so_what` (one line under the content), `source` (the footer source line, when the exhibit carries none), `evidence` (EVD ids), `draws_on` (ANA, APL, OPT, DEC, ASM ids), `backup: true` (marks a back-up page; back-up slides go after the closing).

## The catalogue

| Type | Use it to | Holds (required fields first) | Budget |
|---|---|---|---|
| `cover` | Open the deck | Title, subtitle and kicker from `meta` unless set on the slide; the dial | none |
| `section` | Open a section of the storyline | `title`, `text` (one sentence on what the section proves); numbered automatically | none |
| `agenda` | Show the route of the meeting | `items` (title, text, detail such as minutes); `current` marks the section underway (text) | 90 |
| `executive_summary` | State the governing thought and its key line | `rows` (label and text, three to five; `**bold**` for the figure) (text) | 120 |
| `exhibit` | Prove one claim with one chart, table or image | `exhibit` (any exhibit type); `panel` with a key `figure` and up to four `points`; `layout: side or full` | 75 |
| `two_exhibits` | Compare two views that make one point | `exhibits` (exactly two) | 60 |
| `stat_tiles` | Show three or four figures that frame a problem | `tiles` (label, value, text, source; `highlight` on one) | 100 |
| `table` | Compare options or cases on several dimensions | `columns` (key, title, tag), `rows` (label, cells); `highlight` (column number), `caption` | 170 |
| `options_matrix` | Rate the options against agreed criteria | `options` (name, key, text; `baseline` or `recommended`), `criteria` (name, weight, rated cells 0 to 4 with text), `verdict` | 150 |
| `two_column` | Set what was heard against the response, or before against after | `left` and `right` (label and items) (text) | 160 |
| `timeline` | Show dated milestones and the decisions they wait on | `steps` (label, title, text, `decision`) | 130 |
| `roadmap` | Sequence workstreams over quarters | `periods`, `lanes` (name, owner, bars with start, end, label, `emphasis`); `groups`, `decisions`, `today` | 110 |
| `process` | Show the steps of a journey or a procedure | `steps` (label, title, items); `band` of safeguards or enablers under it | 140 |
| `issue_tree` | Decompose a question into its causes or sub-questions | `root`, `branches` (title, text, leaves) | 120 |
| `stakeholder_map` | Show who supports, opposes or sets conditions, and their weight | `actors` (name, stance, weight 1 to 5, position, heard); `basis` | 170 |
| `cards` | Lay out options, principles or pillars side by side | `cards` (label, title, text, `figure`, `highlight`); `columns`, `numbered` | 160 |
| `voices` | Carry what stakeholders said, attributed by role | `voices` (theme, quote, who, stance); `basis` | 170 |
| `risk_matrix` | Place the main risks by likelihood and impact | `risks` (title, likelihood and impact 1 to 5, owner, mitigation), at most eight | 150 |
| `decision` | State the decisions the meeting must take | `decisions`; `options`, `recommendation`, `next` (when, what), `deadline` (text) | 140 |
| `next_steps` | Commit actions with owners and dates | `steps` (action, owner, due), at most eight (text) | 130 |
| `appendix` | Answer the questions the audience will ask | `items` (title, text) (text) | 280 |
| `sources` | List the sources behind the deck | `sources` (text) | 340 |
| `closing` | Close the deck | `title`, `subtitle` | none |

Exhibit types for `exhibit` and `two_exhibits` come from the exhibits library (`references/exhibits.md`): bar, stacked bar, waterfall, tornado, line, histogram, range, scatter, heatmap, matrix and Gantt charts, plus `table` and `image`. Choose the chart by the comparison the title makes, not by habit.

## Choosing the type

- A number, a trend or a comparison: `exhibit`, with the panel saying what it means.
- A cost-benefit result: `exhibit` with a waterfall (where the value comes from), a range (how far it moves across assumptions) and a tornado (which assumption moves it most), then a bar chart by group for who gains and who pays.
- A choice between options: `cards` to introduce them against the reference case, `table` to show how they differ, `options_matrix` to rate them on the agreed criteria.
- Consultation: `stakeholder_map` for positions and weight, `voices` for what was said.
- Delivery: `process` for the user's journey, `roadmap` for the workstreams, `timeline` for the first hundred days, `risk_matrix` for what could go wrong.
- The ask: `decision`, then `next_steps`.

## Mapping from the older archetype names

| Older name | Engine type |
|---|---|
| `executive-summary` | `executive_summary` |
| `context-mandate` | `two_column` (as given against as read) |
| `problem-issue-tree` | `issue_tree` |
| `baseline-trend`, `delivery-trajectory` | `exhibit` with a line chart |
| `benchmark-table` | `table`, or `exhibit` with a table |
| `stakeholder-landscape` | `stakeholder_map` |
| `sentiment-snapshot` | `stat_tiles` or `two_exhibits` |
| `decision-maker-priorities` | `voices` or `two_column` |
| `option-landscape` | `exhibit` with a scatter or matrix chart |
| `screening-funnel` | `exhibit` with a bar chart of the long list to the shortlist |
| `principles-directives` | `cards` with `numbered: true` |
| `appraisal-comparison` | `options_matrix` |
| `cba-waterfall` | `exhibit` with a waterfall |
| `distributional-incidence` | `exhibit` with a bar chart by group |
| `sensitivity-tornado` | `exhibit` with a tornado |
| `operating-model-comparison` | `table` |
| `five-case-summary` | `cards` (five) |
| `service-blueprint` | `process` with a `band` |
| `risk-matrix` | `risk_matrix` |
| `roadmap-delivery-chain` | `roadmap` |
| `governance-raci` | `exhibit` with a table |
| `kpi-dashboard` | `stat_tiles`, or `exhibit` with a table of baseline, target, source and owner |
| `communication-matrix` | `exhibit` with a table |
| `decisions-sought` | `decision` |
| `next-steps` | `next_steps` |
| `cover`, `road-marker`, `backup` | `cover`, `agenda` with `current`, any type with `backup: true` |

## Tier limits

Tier 0 (head of government or minister): five to eight slides, one decision, no slide above two thirds of its budget, titles of at most 14 words. Tier 1 (sponsor and steering committee): 10 to 15 slides in the main deck, backup after the closing. Tier 2 (project teams): the full deck, with backup pages for every model result. Tier 3 (external audiences): scrubbed of client-confidential and sensitive-personal content, and marked `public`.
