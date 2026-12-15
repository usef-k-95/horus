# Horus | حورس

**An AI agent for government decision-making.** It does comprehensive policy analysis and gives decision makers the evidence, options and recommendations to act on.

**وكيل ذكاء اصطناعي لدعم اتخاذ القرار الحكومي.** يُجري حورس تحليلًا شاملًا للسياسات العامة، ويضع بين يدي متخذ القرار الأدلة والبدائل والتوصيات التي يبني عليها قراره.

Horus takes a government's scope of work and runs the engagement end to end: it reads the scope and the record, maps every affected group across government, the private sector and society and consults them itself, reviews the literature, designs the options, appraises them with cost-benefit analysis and impact simulation, and presents its recommendation in decks and documents built to the standard senior officials expect. It works in Arabic first, in English when the client chooses, and delivers in three to four weeks. Horus recommends; the client decides. The public site is [horushq.ai](https://horushq.ai).

Technically, Horus is a **Claude Code plugin** (the method, the workers, the hooks) backed by a **Python backend**: engagement state, a realtime voice runtime for meetings, scheduling, mail, a rendering engine for deliverables, an appraisal toolkit, and the website and mailbox intake with an autopilot that keeps engagements moving around the clock.

## Status

Version 2 (December 2026): Arabic-first engagements, direct email from the Horus mailbox, Horus creating meetings and sending the invitations itself, realtime Arabic speech in meetings, a new rendering engine and brand system for deliverables, and the bilingual website. Since 15 December 2026 the Horus mailbox is watched around the clock: a client's email wakes its engagement, and a front desk answers inquiries and opens the engagements and demo requests that arrive by email. Running Horus needs the operator's accounts and keys, which never live in this repository; the operating guide is `docs/GETTING-STARTED.md`.

| Document | Contents |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Architecture: principles, the Principal and its workers, autonomy profiles, the engagement lifecycle and pathways, the meeting runtime, the deliverable system, integrations, security and consent |
| [docs/STATE_SCHEMA.md](docs/STATE_SCHEMA.md) | Engagement state: records, settings (language, autonomy), integrity rules, gates, the backend API and views |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Decision log (version 2 decisions from row 19) and build log |
| [docs/GETTING-STARTED.md](docs/GETTING-STARTED.md) | The operator's guide: accounts and set-up, the live meeting test, running an engagement, the website and automatic intake |
| [brand/README.md](brand/README.md) | Brand system: marks, colour, Arabic and Latin typography, slide geometry |
| [web/README.md](web/README.md) | The website and its intake API: build, preview, deployment |
| [docs/BENCHMARKS.md](docs/BENCHMARKS.md) | Sourced catalogue of the public documents the deliverable standard is benchmarked against |

## Quick start

```bash
cd backend && ./uvw sync --extra dev && ./uvw run pytest -q
```

Load the plugin in a Claude Code session opened in an engagement folder with `claude --plugin-dir "/path/to/Project Horus/plugin"`, then start an engagement with `/horus:horus-method intake <scope file>`. Validate the plugin from a logged-in terminal:

```bash
claude plugin validate ./plugin --strict
```

## Layout

```
plugin/     Claude Code plugin: skills (horus-method, horus-evidence, horus-policy, horus-deliverables), agents (researcher, analyst, producer, interviewer), hooks, MCP launchers
backend/    horus_state      engagement state, rules, autonomy, gates, views, MCP server, `horus` console, `horus send`
            horus_mail       the Horus mailbox over IMAP and SMTP: inbox, threads, Arabic and English mail with attachments
            horus_calendar   Google Meet and Zoom meetings and invitations
            horus_voice      realtime voice runtime for meetings (speech in and out, fast and slow tiers, presenting)
            horus_meet       meeting tools for the interviewer (MCP server), providers: voice, MeetStream fallback, mock
            horus_render     deliverables engine: decks, documents and notes to PDF, presentable deck pages, exhibits
            horus_appraisal  appraisal toolkit: cost-benefit, uncertainty, distribution, impact simulation
            horus_evidence   evidence tools: source snapshots, literature search log, data and literature connectors
            horus_intake     website and mailbox intake, the front desk, acknowledgements, kick-off and the autopilot
web/        the bilingual website (horushq.ai) and its Cloudflare Worker
brand/      brand kit: marks, lockups, fonts, tokens, manual
evals/      plugin eval suite and fixture engagement
docs/       design documents and guides
tools/      the operator's commands, installed as ~/Horus/<command>
```
