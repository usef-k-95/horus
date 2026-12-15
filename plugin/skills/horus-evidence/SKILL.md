---
name: horus-evidence
description: How Horus knows things: source grading A to E, the two-source rule, the evidence ledger with snapshots, literature review with logged searches in Arabic and English, public-record profiling, public sentiment, benchmarking, interview capture and data connectors. Used whenever evidence is gathered or written.
---

# Horus evidence standard

Every claim Horus uses is a record with graded sources. The server computes whether a claim is `validated`: one Tier A source, or two independent sources at Tier B or better, and no contest. Everything below exists to make that true in practice. These records carry government decisions that affect millions of people. A number is taken from the body that produces it, computed from recorded inputs, and checked against a second source before anything rests on it (`references/data-sources.md`).

## Grading (summary; detail in `references/source-tiers.md`)

A peer-reviewed research, official statistics, primary legal texts, flagship datasets of the World Bank, IMF and OECD, court and parliamentary records, and a person's own official statements for what that person said. B reports by international organisations, established think tanks and universities, government policy documents, reputable polling. C quality press, for events and quotes, never for statistics without a primary. D trade press, advocacy groups, company materials, encyclopaedic sources for navigation. E social media, blogs, anonymous sources: sentiment signals only, or the speaker's own account.

## The ledger (detail in `references/ledger-protocol.md`)

- One atomic claim per `evidence` record; numbers carry unit, period, geography and date; quotes are verbatim with the speaker.
- Every `sources` record has a tier with a rationale, an independence group, an interest declaration and a snapshot (`horus-evidence snapshot`).
- Workers write with their actor id; the Principal confirms hypotheses and corroboration status.
- Anything that might appear in a deliverable needs validation or is marked indicative in the statement.

## Searching (detail in `references/literature-review-protocol.md`)

- "All available literature" means a documented, reproducible search pursued to saturation, in Arabic and English, across seven source families. It never means everything written; the deliverable carries a coverage statement that says where the search stopped and what it could not reach.
- Log every search as it is run (`horus-evidence search-log add`): the exact string, the place, the language, and the counts screened, read, included and new. A search that finds nothing is logged too.
- A question is done in a language when three different searches and a backward and a forward citation chase add nothing new, the required families are covered and the known key sources were found. Otherwise the memo says `stopped_on_budget` and names what is missing.
- One researcher per question and language; the Principal merges, removes duplicates and writes the review record.

## Protocols

- Reviewing the literature on a question: concept blocks and strings in both languages, source families, named Egyptian and regional sources, citation chasing, saturation, the search log, the coverage statement: `references/literature-review-protocol.md`.
- Research memo and brief formats: `references/research-memo.md`.
- People and institutions, public record only, inferences labelled: `references/profiling-protocol.md`.
- Public opinion and sentiment: `references/public-sentiment.md`.
- Comparator jurisdictions: `references/benchmarking-protocol.md`.
- From transcript to evidence, attribution rules, documents and directives given in calls: `references/interview-capture.md`.
- Free data and literature APIs and how a pull becomes a source: `references/data-connectors.md`.
- Where numbers come from: the standing sources for commodities, trade, energy and public finance, then the Egyptian, regional and international producers. For each: how often it publishes, how far to trust it, and the rules for a number: `references/data-sources.md`.

## Scripts

Run every tool by its plain name from the engagement folder: `horus-evidence <tool> ...`. Every Horus session has it on its PATH, unattended runs included, and it runs with the Horus backend's Python. Relative output folders (`library`, `analysis/literature`) resolve against the engagement, and the tools refuse to write inside the backend. The files under `scripts/` are wrappers kept for older instructions.

- `horus-evidence snapshot fetch <url>` saves the page or PDF under `library/incoming/` with its hash and prints the access block; after `create` returns the source ID, `horus-evidence snapshot finalise <hash-prefix> <SRC-id>` renames it to `library/<SRC-id>.<ext>`. One step when the ID is known: `horus-evidence snapshot <url> library --id SRC-0022`.
- `horus-evidence worldbank <indicator> <ISO3> [--start Y --end Y]`, `horus-evidence imf <indicator> <ISO3>`, `horus-evidence oecd <dataflow path> [--filter]`, `horus-evidence crossref <doi>`, `horus-evidence gdelt "<query>" [--days 30]`. Each prints the data and a ready-to-use `sources` record body with the query and retrieval time.
- `horus-evidence openalex "<query>" [--n 10] [--lang ar] [--from-year Y] [--sort cited|relevance|recent] [--page 2]` searches scholarly works; `--cites <DOI>` lists the works that cite one (forward chase) and `--references <DOI>` the works it cites (backward chase). The output gives the total hits and a block ready for the search log. Setting `OPENALEX_API_KEY` (a free key) raises the small daily allowance that keyless requests from one network address share.
- `horus-evidence search-log add --run <id> --rq <RQ> --family <family> --source <where> --lang <ar|en> --query '<string>' --screened N --included N --new N [--method query|browse|backward|forward] [--read N] [--hits N] [--src SRC-0041 ...]` appends one search to `analysis/literature/search-log-<run>.jsonl`. `summary` prints counts by family and language, the yield per search for each question and language with the two saturation tests it can compute, and the counts for the coverage statement. `export --run <id>` prints the entries for the memo record, `export --format csv` a table for an annex. `dedupe <sources.json>` lists likely duplicate sources by DOI, URL and title, across Arabic spelling variants.

## Ethics

Public record only. No private life, health, family or finances of officials. No scraping behind logins. No paid social-media data in the MVP. Assessments of orientation or personality are labelled as assessed, with confidence and the public statements they rest on, and live in `profiles` at `sensitive-personal`. Interview statements are evidence of a position until corroborated; off-record spans never become evidence.
