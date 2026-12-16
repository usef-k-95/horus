# Horus: architecture

| | |
|---|---|
| **Version** | 1.0, as built, version 2 |
| **Date** | 13 December 2026 |
| **Status** | Built. The packages named here exist in this repository and have tests. Section 12 says what has been built and what has run against real services. |
| **Companions** | [STATE_SCHEMA.md](STATE_SCHEMA.md): project-state schema and backend API · [DECISIONS.md](DECISIONS.md): every decision, with its reason · [BENCHMARKS.md](BENCHMARKS.md): sourced deliverable benchmarks · [GETTING-STARTED.md](GETTING-STARTED.md): the operator's guide |

## 0. The design in one screen

Horus is an AI agent for government decision-making. It does comprehensive policy analysis and gives decision makers the evidence, options and recommendations to act on. Horus recommends; the client decides. It ships as **one Claude Code plugin** and **a Python backend** of nine packages.

- The plugin turns a Claude Code session into the **Horus Principal**: one senior policy mind that runs an engagement end to end, from scope of work to final recommendation, through **six client checkpoints**. The six phases are common to every engagement. After intake the Principal **classifies the problem and selects a pathway**: regulatory, strategy, institutional and operating model, transformation and delivery, public investment and business case, or programme and service design.
- The Principal fans work out to **four workers**, as many at once as the work can use: `researcher`, `analyst`, `producer` and `interviewer`. Judgment stays with the Principal.
- **Arabic first.** One switch per engagement, `settings.language.primary`, defaults to Arabic. Written work is formal Modern Standard Arabic in the register of Egyptian official correspondence; spoken work is educated Egyptian Arabic. English runs the whole engagement when the requester chooses it on the website. Internal records stay in English.
- **Horus acts, and the operator oversees.** Autonomy is a profile per engagement. Under the `default` profile Horus sends its own email, schedules and leads its meetings, and releases deliverables, telling the operator through a blind copy and the log. The `supervised` profile restores approval for everything that leaves; `shadow` is for watching. Safeguards that need no consent stay on at every level.
- **Its own mailbox, its own meetings.** Horus reads and sends from a Google Workspace mailbox on horushq.ai (`horus_mail`, `horus send`). It creates Google Meet and Zoom meetings and sends the invitations itself (`horus_calendar`).
- **It leads meetings by voice.** A realtime runtime (`horus_voice`): a Recall.ai meeting bot with Output Media, a Pipecat audio pipeline, a fast Claude tier on the audio path and the `interviewer` agent as the slow tier behind it. Horus presents by sharing a deck page on screen. MeetStream stays as the fallback provider (`horus_meet`).
- **One rendering engine** (`horus_render`) turns structured specs into brand-v2 PDFs through HTML and headless Chrome, draws every exhibit from data, and writes a presentable `deck.html` beside each deck.
- **An autopilot** (`horus_intake`) wakes the Principal unattended when mail arrives, a meeting is due, a timer set by the Principal has run out, or work remains, so a three-to-four-week plan does not wait for a human to open a session. Mail that belongs to no engagement goes to a front desk that answers it, opens an engagement or a demo for it, or routes it.
- Everything Horus knows lives in a **file-based engagement state** (`.horus/`), read and written through the **`horus-state`** MCP server. It validates records, assigns ids, keeps an audit log and computes views.
- A **website** (`web/`) on Cloudflare takes requests in Arabic or English and feeds the intake watcher.
- Four **skills** carry the method: `horus-method`, `horus-evidence`, `horus-policy` and `horus-deliverables`. **Hooks** give continuity and an outbound guard.

Components: **1 Principal · 4 skills · 4 workers · 2 MCP servers (`horus-state`, `horus-meet`) · 9 backend packages (`horus_state`, `horus_mail`, `horus_calendar`, `horus_meet`, `horus_voice`, `horus_render`, `horus_appraisal`, `horus_evidence`, `horus_intake`) · the website · 3 hooks.** The voice service is a local HTTP service that `horus-meet` starts and drives; it is not an MCP server.

### 0.1 What changed in version 2

The founder's instruction of 13 December 2026 asked for seven changes. They are all built. DECISIONS.md rows 19 to 30 give the reasons.

| Founder's instruction | Change | Where it lives |
|---|---|---|
| Arabic first, English when the requester chooses it on the website | One language switch per engagement; formal Arabic in writing, Egyptian Arabic in speech; Arabic by default in every client-facing template, email and render; `language` field on website requests | `horus_state.language`, `settings.language`; `horus_render` (right-to-left); `horus_voice`; `web/`; `horus-method/references/language-and-register.md` |
| Send emails without the operator's consent; own mailbox; no personal address | `default` autonomy profile with `notify` levels; blind copy to the operator; safeguards (recorded recipients, daily caps, quality rule 5, pause); standalone Google Workspace mailbox; emails written to a human standard with a PDF note | `horus_state` (`send.py`, `guard.py`, profiles), `horus_mail`, hooks, `horus-deliverables/references/formats-and-templates.md` |
| Horus creates the meetings and sends the invitations | Google Calendar and Meet through one-time OAuth sign-in as the Horus user (service account as alternative); Zoom Server-to-Server OAuth; standards-compliant email invitations as fallback | `horus_calendar`, `tools/configure-calendar.sh` |
| Horus leads and presents its own meetings, in realtime voice | Recall.ai bot, Pipecat pipeline, fast and slow Claude tiers, deck presented by screen share; MeetStream kept as fallback | `horus_voice`, `horus_meet`, `plugin/agents/interviewer.md`, `horus-method/references/live-meetings.md` |
| Deliverables to the McKinsey, BCG and Bain standard, never text-only | One engine from specs to PDF, exhibits drawn from data, checks on rendered pages, brand v2, `deck.html` for presenting | `horus_render`, `brand/`, `horus-deliverables` skill |
| Deliver in three to four weeks, never idle, run unattended | Planning standard; parallel workers; unblocked queue; work continues while the client is awaited; autopilot around the clock with budgets; checkpoints carry `wake_at` and `waiting_on` | `horus_intake`, `horus-method/references/planning-standard.md`, `continuity-and-autopilot.md` |
| Full stakeholder scan, cost-benefit analysis and simulation | Scan across government, private sector and society with Horus requesting the consultations; CBA, distributional analysis, sensitivity and impact simulation on every policy topic; an auditable literature review in Arabic and English | `horus_appraisal`, `horus-policy`, `horus-evidence`, `horus-method/references/stakeholder-scan-and-consultation.md` |

Also changed: the brand (v2, the identity of the founder's briefing deck), the public positioning, the website (Arabic home page, English at `/en/`), and environment safety (anything that starts `claude` or another tool drops `UV_PROJECT_ENVIRONMENT` and `VIRTUAL_ENV` from the child's environment; decision 30).

## 1. Design principles

1. **Horus executes; the operator oversees.** Horus researches, analyses, interviews, writes, presents, sends and schedules. Autonomy is a profile per engagement, so an engagement can move from `default` to `supervised` or `shadow` without changing the design. The operator can pause an engagement or switch its profile at any moment. Safeguards that do not depend on anyone's consent apply at every level (§3.1).
2. **One mind, many hands.** Judgment is never split across agents. The Principal frames the problem, selects the pathway, forms hypotheses, writes every storyline and interview plan, interprets politics, chooses the recommendation and signs off quality. Workers execute written briefs with explicit contracts and return summaries, not raw material. The Principal fans out as many workers as the work can use, in one message.
3. **State is the product.** If it is not in the engagement state, it did not happen. Every evidence item, interview turn, client comment, decision, open question, approval and deliverable version is a typed record with provenance.
4. **Evidence discipline.** Sources graded A to E, a two-source rule for every figure, snapshots at retrieval, and traceability from every number in a deliverable to a source. Interview statements are evidence with an attribution rule.
5. **Gated, not one-shot.** Six client checkpoints with the project manager and decision makers. No client-facing material without a prep pack. No phase change without recorded decisions. Client decisions are the client's and are never automated.
6. **Pathway-adaptive method.** The phases are the same for every engagement; the diagnostic lens, option logic, appraisal method and core deliverables come from the pathway pack. New pathways are added as reference files, not as code.
7. **The senior-reader standard for everything a client sees.** Answer-first storylines, full-sentence action titles, one message per page, an exhibit on every body page, a source on every exhibit, and checks on the rendered pages before anything is released. Never a text-only deck, whatever the deadline.
8. **Politics-aware by construction.** The ultimate decision maker's lens, the client entity's internal politics and the ecosystem's predicted reactions are first-class analysis objects that shape option design and framing.
9. **Arabic first.** The language switch is part of the engagement state. Every template, render, email, invitation and spoken line reads it.
10. **Speed without lowering the bar.** What a traditional strategy engagement delivers in three months, Horus plans to deliver in three to four weeks, around the client's critical path, with everything else in parallel. Waiting on a client never stops work that can move.
11. **Disclosed and consented.** An AI participant says what it is before it says anything else, and records consent before it interviews or presents. These rules do not change with the autonomy profile.
12. **Lean and replaceable.** The fewest components that deliver the job. Plain files and a published schema as the backend; provider adapters for meetings, speech, mail and calendar, so vendors can change by configuration.

## 2. System overview

```mermaid
flowchart LR
  subgraph People
    OP[Operator<br/>pauses, switches profile,<br/>reads blind copies]
    PM[Client PM]
    DM[Client decision makers]
    SH[Stakeholders]
    REQ[Requester on the website]
  end

  subgraph Plugin["Horus plugin (Claude Code)"]
    P[Horus Principal<br/>main session + horus-method]
    S2[(horus-evidence)]
    S3[(horus-policy)]
    S4[(horus-deliverables)]
    R[researcher xN]
    A[analyst xN]
    D[producer / reviewer]
    I[interviewer<br/>slow tier]
    H[hooks: SessionStart,<br/>outbound guard]
  end

  subgraph Backend["Backend packages"]
    MCP[horus-state MCP server]
    ST[(.horus/ engagement state)]
    MAIL[horus_mail + horus send]
    CAL[horus_calendar]
    MEET[horus-meet]
    VOICE[horus_voice<br/>Pipecat pipeline, fast tier]
    REN[horus_render<br/>+ charts]
    APP[horus_appraisal]
    INT[horus_intake<br/>watcher + autopilot]
  end

  subgraph External
    WEB[Web, data and academic APIs]
    GW[Google Workspace:<br/>mailbox, Calendar, Meet]
    ZOOM[Zoom]
    BOT[Recall.ai bot<br/>MeetStream as fallback]
    SITE[horushq.ai on Cloudflare]
  end

  REQ --> SITE --> INT
  INT -->|wakes unattended| P
  OP <--> P
  OP -. blind copies, pause,<br/>console .-> MCP
  PM & DM <-. email .-> MAIL
  SH <-. live meeting .-> BOT
  P --> R & A & D & I
  P & R & A & D & I <--> MCP
  MCP <--> ST
  MAIL <--> GW
  CAL --> GW & ZOOM
  I <--> MEET
  MEET <--> VOICE <--> BOT
  D --> REN
  A --> APP
  R --> WEB
  H --> P
  S2 -.-> R
  S3 -.-> A
  S4 -.-> D
```

### Component inventory

| # | Component | Kind | One-line role |
|---|---|---|---|
| 1 | **Horus Principal** | The main Claude Code session, operating under `horus-method` | Runs the engagement; owns all judgment |
| 2 | `horus-method` | Skill, user-invocable | Operating manual: lifecycle, pathway selection, planning standard, continuity and autopilot protocol, language and register, stakeholder scan, scheduling and email, live meetings, supervision, delegation, frameworks |
| 3 | `horus-evidence` | Skill | Research standard: source tiers, two-source rule, ledger, profiling, sentiment, benchmarking, literature review, interview capture, data connectors |
| 4 | `horus-policy` | Skill | Pathway packs; option design; appraisal methods; the appraisal standard and impact simulation; implementation and communication planning |
| 5 | `horus-deliverables` | Skill | The standard for what a client sees: storyline, ghost deck, archetypes, design system, exhibits, render specs, document structures, QA, email writing guide |
| 6 | `researcher` | Worker | One research question, profile or comparator; graded sources and atomic evidence |
| 7 | `analyst` | Worker | One appraisal with `horus_appraisal`; appraisal records, artefacts, sensitivities |
| 8 | `producer` | Worker | Renders one deliverable with `horus-render`, runs the QA audits; in review mode critiques what it did not make |
| 9 | `interviewer` | Worker | The slow tier of a live meeting: briefs the fast tier, answers hand-overs, writes the records; interviews and presentations |
| 10 | `horus_state` | Package: MCP server, `horus` console | Validated reads and writes, ids, approvals, audit log, views, autonomy, language, `horus send` |
| 11 | `horus_mail` | Package, `horus-mail` | The Horus mailbox over IMAP and SMTP; message composition; invitations parsing |
| 12 | `horus_calendar` | Package, `horus-calendar` | Creates, moves and cancels Meet and Zoom meetings; invitations; free slots |
| 13 | `horus-meet` (`horus_meet`) | MCP server and runtime | The meeting tools the interviewer uses; the voice provider and the MeetStream fallback; state bridge |
| 14 | `horus_voice` | Package, `horus-voice` | The realtime voice service: bot, audio pipeline, fast tier, presenter, hand-overs |
| 15 | `horus_render` | Package, `horus-render` | Specs to PDF, `deck.html`, previews, checks; `charts` draws every exhibit |
| 16 | `horus_appraisal` | Package | Numbers, tables and chart specs as JSON: discounting, CBA, cost model, simulation, uncertainty |
| 17 | `horus_evidence` | Package, `horus-evidence` | Evidence tools by one plain name: source snapshots, the literature search log and the free data and literature connectors (World Bank, IMF, OECD, Crossref, GDELT, OpenAlex) |
| 18 | `horus_intake` | Package, `horus-intake` | Website intake watcher and the autopilot |
| 19 | Website | `web/`, Cloudflare Worker | Public site in Arabic and English; intake API |
| 20 | Hooks | `SessionStart`, `PreToolUse`, `SubagentStop` | Resume context; outbound guard; post-worker validation |
| 21 | Providers and connectors | Google Workspace, Zoom, Recall.ai, MeetStream, ElevenLabs, Anthropic API, Cloudflare, web and data APIs | Not built by Horus |
| 22 | Engagement workspace | Folder | `.horus/` state, `inbox/`, `library/`, `analysis/`, `meetings/`, `deliverables/` |

## 3. People and roles

| Role | Who | Interaction with Horus | Authority |
|---|---|---|---|
| **Operator** (called the Supervisor in records and commands) | The person accountable for the product and the engagement | Reads the blind copy of every email Horus sends and the log; pauses an engagement; switches its autonomy profile; sets caps; may watch, whisper to, pause or end a live meeting; may attend client meetings | Can stop or override anything; owns the autonomy settings; under the `supervised` profile approves what leaves |
| **Requester** | The person who submits a scope of work on the website | Chooses the language; receives Horus's acknowledgement and plan from its own mailbox | Opens the engagement |
| **Client project manager (PM)** | Client-side counterpart | Email with Horus; accepts invitations; provides documents and inputs | Scope, access, scheduling |
| **Client decision makers** | Sponsor, steering committee | Checkpoint meetings, led or presented by Horus under the `default` profile | Guiding principles, political directives, option selection, approvals |
| **Ultimate decision maker** | Minister, head of government or head of state | Receives Tier 0 outputs; rarely met directly | Final policy decision |
| **Stakeholders** | Ministries, regulators, legislators, industry, civil society, academia, media, international organisations | Consulted by email and interviewed live by Horus as a disclosed AI participant; positions captured in state | Input; predicted reactions shape options |
| **Horus Principal and workers** | The plugin | Executes everything on the Horus side within the autonomy profile | Proposes, produces, interviews, sends, schedules and releases what the profile and the safeguards allow |

### 3.1 Autonomy profiles and safeguards

Autonomy is a setting per action class, stored in `engagement.settings.autonomy` as a profile name and a table of levels. Four levels: **auto** (Horus acts and logs), **notify** (Horus acts at once, records an approval of status `not_required` for the audit trail, and the operator is told), **approve** (Horus prepares and waits for a recorded approval), **human** (a person performs the action). Approvals are records with a target, a risk class, who decided and when. `horus_state` refuses to send, release or advance a gate at `approve` without one.

Three profiles ship, in `horus_state.models.records`:

| Action class | `default` | `supervised` | `shadow` |
|---|---|---|---|
| Research and analysis, state writes, deliverable production | auto | auto | auto |
| Interview plan | notify | approve | notify |
| Conducting an interview | auto | auto | auto |
| Email to a stakeholder | notify | approve | notify |
| Email to the client PM | notify | approve | notify |
| Email to client decision makers | notify | approve | approve |
| Release of Tier 0 and Tier 1 deliverables | notify | approve | approve |
| Release of Tier 2 deliverables | notify | approve | notify |
| Gate transition | notify | approve | approve |
| Meeting scheduling | notify | approve | notify |
| Gate meetings (kick-off, readouts, final) | auto: Horus leads and presents | human: a person leads, Horus attends | auto |

`default` is the version 2 behaviour. `supervised` is the behaviour of version 1: the operator approves emails, plans, scheduling, releases and gates, and leads the gate meetings. `shadow` lets Horus run while the operator watches and intervenes only on Tier 0 releases and gates. Engagements opened before version 2 keep the levels they saved. Levels can be changed one class at a time (`horus settings autonomy --set class=level`).

**Safeguards that need nobody's consent**, at every level:

- **A blind copy to the operator** on every outbound email, plus an entry in the event log.
- **Recipients are recorded people.** Only people recorded in the engagement state, or the original requester, can receive email or an invitation. There is no way to add an address from the command line.
- **Send caps per engagement.** By default 50 emails per engagement and 8 per recipient in any 24 hours (`horus settings email`).
- **Quality rule 5.** A deliverable version leaves only when its five audits have passed and the partner review is resolved.
- **No personal sender.** At `auto` or `notify`, `horus send` refuses to write from an address on a free personal mail service and puts the email in the operator's queue as a pending approval; the operator's `--approve` still sends it. `HORUS_ALLOW_PERSONAL_MAILBOX=1` overrides, and the guard asks a person before a session sets it.
- **Pause.** `horus pause` stops everything that leaves the engagement, and `horus resume` lifts it. A paused engagement sends no email, creates no invitation and joins no meeting.
- **Disclosure and consent** in every meeting (§5.5, §10). These are integrity rules 21 and 22 in the state, and the voice session enforces them again.
- **Client checkpoints** (gate decisions by the client) are unchanged: only a recorded client decision closes a phase.
- **The autopilot's own limits** (§5.8): an engagement is touched only if it is switched on (a client's email switches on an active engagement that was never switched on; one the operator switched off stays off), and `horus approve`, `reject`, `settings`, `init` and `meet` are denied to unattended runs, so Horus cannot approve its own holds or change its own autonomy.

Intervention channels, all logged: approve or reject with a note (supervised profile); **whisper** (a private instruction to the interviewer mid-meeting); **pause** and **leave** of a meeting; **takeover** (the operator speaks in the meeting; Horus falls back to capture); **directive** (a standing instruction recorded as a decision with `proposed_by: supervisor`); **pause** of the whole engagement; and the profile switch.

## 4. The engagement lifecycle (the Horus Method)

### 4.1 Common spine

The six phases and alignment points are the same for every engagement. Pathway-specific content is marked; everything else is common.

| Phase | Purpose | Core activities | State produced | Client-facing artefacts | Alignment point (gate) |
|---|---|---|---|---|---|
| **P0 Intake and classification** | Understand what is being asked and choose how to work on it | Parse RFP or terms of reference and attachments; draft problem statement; list clarifications; identify client entity, PM, sponsor and ultimate decision maker; **classify the problem and select the primary pathway** (and secondary pathways) with rationale, using the classification questions in the method skill | `brief` v0, `documents`, `open_questions`, initial `stakeholders`, `analyses` (problem classification), `engagement.pathway` | Email: our understanding, clarifying questions, proposed pathway and approach in one paragraph, proposed kickoff | **AP0**: brief and pathway confirmed (decisions of kind `scope` and `pathway`) |
| **P1 Mobilise** | Agree how the work will be done | Problem framing (issue tree, hypotheses) **through the pathway's diagnostic lens**; frameworks selected from the pack; workstreams and research questions; workplan with gates and cadence; **stakeholder scan across government, the private sector and society** with a consultation plan (Horus requests the consultations itself); stakeholder map v1; decision-maker and client-entity research started; data and meeting requests | `approach` v1, `workplan` v1, `hypotheses`, `stakeholders` and `profiles`, `actions` | **Kickoff deck** (Tier 1): context and our understanding, objectives and scope, pathway and methodology, workplan and governance, stakeholder map and interviews requested, hypotheses to test, data requests, next steps | **AP1 Kickoff**: approach and workplan approved; interviews and data requested |
| **P2 Diagnose** | Establish the facts and the baseline | Research fan-out (literature, data, legal and institutional baseline, international benchmarks, past attempts); public opinion and sentiment; **stakeholder interviews conducted live by Horus** from approved plans; decision-maker lens and internal-politics map; baseline and counterfactual; **pathway diagnostic** (for example regulatory baseline, strategic position, institutional diagnostic, delivery-chain review, strategic case, user and service research) | `evidence`, `sources`, `meetings` with transcripts and interview records, `analyses` (baseline, diagnostic, benchmark, sentiment, internal politics, decision-maker lens), `hypotheses` updated | **Interview plans** (recorded before each interview); **Diagnostic readout deck** (Tier 1); weekly status notes | **AP2 Diagnostic readout**: findings accepted; solution space previewed |
| **P3 Design** | Define the option space and the rules of the game | Long list of options **by the pathway's option logic** (instruments, strategic choices, operating-model archetypes, delivery interventions, investment options, service concepts); screening to a short list; draft guiding principles; political-directive questions; predicted reaction matrix | `options` (long and short list), `analyses` (reaction matrix, screening), `decisions` (guiding principles, directives, criteria weights) | **Option space and guiding principles deck** (Tier 1) | **AP3 Principles workshop**: principles and directives validated; shortlist and criteria weights agreed |
| **P4 Appraise** | Compare options rigorously | **Pathway appraisal method**: regulatory impact assessment; strategic options appraisal; operating-model assessment; delivery intervention appraisal with trajectories; Five Case Model business case; service concept evaluation and pilot design. Always, for every policy topic and at a depth proportionate to the stakes: baseline, impacts by dimension and by who bears them, **cost-benefit analysis**, **distributional analysis**, feasibility (administrative, legal, political), risks, **sensitivity analysis**, an **impact simulation**, monitoring indicators | `appraisals`, `assumptions`, `risks`, `analyses` (comparison) | **Appraisal readout deck** (Tier 1) with method annex (Tier 2) | **AP4 Appraisal readout**: preferred option or package chosen |
| **P5 Recommend** | Make it decidable and deliverable | Final recommendation; implementation and activation plan (sequencing, instruments, institutions, budget, capacity, KPIs, delivery chain, risks); communication plan; **pathway core deliverables** (§7.1); handover | `analyses` (implementation plan, communication plan), `deliverables` final versions, `decisions` (approval) | **Tier 0** decision memo and five-slide brief; **Tier 1** executive deck and executive summary; **Tier 2** full deck and the pathway's core documents | **AP5 Final**: recommendation approved; handover complete |

Every phase is planned inside the three-to-four-week standard (§4.6). Recurring across phases: a **weekly PM status note**, **stakeholder interviews** as links arrive, and **inbox triage** at every session start. Classification can be revised: a `pathway` decision may be superseded at AP2 if the diagnosis shows a different problem than the RFP implied.

### 4.2 Pathways

Each pathway is a pack in `horus-policy/references/pathways/<id>.md`: classification signals, diagnostic lens, option logic, appraisal method and toolkit modules, stakeholder emphasis, core deliverables and their structures, gate-criteria variants, frameworks and benchmark documents, typical pitfalls. Engagements usually have one primary pathway and may carry a secondary one (a strategy with a regulatory component, an investment case with an operating-model change).

| Pathway | Typical brief | Diagnostic lens | Option logic | Appraisal method | Core Tier-2 deliverables | Anchor frameworks |
|---|---|---|---|---|---|---|
| **Regulatory** | Design, reform or assess a regulation, licensing regime or mandate | Regulatory baseline, compliance landscape, market failure or risk analysis | Instrument typology (Hood's NATO, OECD alternatives to regulation, behavioural instruments) | Regulatory impact assessment (OECD, European Commission, UK, OMB Circular A-4, 2003 text, as method); Standard Cost Model; SME and competition tests | RIA report, policy note, draft regulatory instrument outline | OECD RIA principles, EU Better Regulation Toolbox, UK Better Regulation Framework |
| **Strategy** | National, sectoral or institutional strategy; policy direction over a horizon | Situational analysis, benchmarks, trends and scenarios, capability and asset review | Strategic choices: ambition, where to focus, how to deliver, sequencing | Strategic options appraisal: multi-criteria analysis against validated principles, scenario stress-testing, order-of-magnitude costing | Strategy document (vision, objectives, pillars, initiatives, KPIs), implementation roadmap, policy note | Bardach's Eightfold Path, hypothesis-driven problem solving, CPI Public Impact Fundamentals, scenario planning |
| **Institutional and operating model** | Mandates, governance, organisation and decision rights of an entity or a system of entities | Institutional diagnostic: mandates and overlaps, functions, decision rights (RAPID), capability maturity, incentives, political economy | Operating-model archetypes (centralised, agency, network, regulator-operator split), governance options, transition paths | Operating-model assessment: fit to mandate, cost, capability and transition risk, legal change required, political feasibility | Operating-model blueprint, governance charter, transition plan | Problem-driven political economy analysis, PDIA, RAPID, World Bank institutional assessment practice |
| **Transformation and delivery** | Improve delivery of an existing policy or programme; delivery unit set-up | Delivery-chain analysis, performance data, bottlenecks, stocktakes, implementation gap | Delivery interventions, routines and trajectories, incentive and capability fixes | Delivery intervention appraisal: trajectories against targets, cost and effort, dependency and risk | Delivery plan with trajectories and targets, routines and stocktake design, dashboard specification | Barber's delivery method, McKinsey five disciplines of government transformation, OECD DAC criteria |
| **Public investment and business case** | A programme or asset that needs funding approval | Strategic case, demand and need, business-as-usual costs, affordability envelope | Investment options from do-minimum to full scope, delivery and procurement models | Five Case Model (strategic, economic, commercial, financial, management); CBA or CEA with the Green Book method; optimism bias; affordability | Business case (strategic outline to outline level), appraisal summary table, financing and procurement options | HM Treasury Green Book and Five Case Model, IMF PIMA, World Bank project appraisal practice |
| **Programme and service design** | Design or redesign a public programme or service for citizens or firms | User and journey research, service blueprint, behavioural barriers, cost to serve, eligibility and take-up analysis | Service concepts and delivery channels, eligibility and benefit design, behavioural levers, pilots | Service concept evaluation: outcomes, take-up, cost per outcome, equity, feasibility; pilot and evaluation design | Programme or service design document, service blueprint, pilot and evaluation plan | Human-centred design practice, OECD BASIC and BIT EAST, theory of change and logframe |

Hybrids are composed by the Principal from two packs and recorded in `engagement.pathway`. The pack format is fixed so that a new pathway (for example fiscal measures or crisis response) is one new reference file plus its benchmark entries.

### 4.3 The alignment-point protocol

Every client or stakeholder touchpoint runs the same four steps.

1. **Prepare.** Define the objective and the decisions sought. Write the storyline answer-first. Pull the relevant state: hypotheses to validate, open questions to close, each attendee's profile and predicted stance. For an interview, write the **meeting plan**: objectives, question guide with the hypotheses each question tests, follow-up heuristics, sensitivities, the disclosure script and consent terms, time budget, and what to do if the participant objects. Produce decks or memos through `producer`; pass QA and review; satisfy the approvals the autonomy profile requires. Create the meeting itself with `horus-calendar` and send the invitations. Register everything as a `meeting` with linked `deliverables` and an `approvals` record.
2. **Conduct.** Horus joins through the voice runtime (§5.5), discloses itself, confirms consent, and conducts the conversation from the approved plan: the fast tier speaks, the `interviewer` answers what it hands over. For gate meetings under the `default` profile Horus presents the approved deck by sharing it on screen, answers questions on the analysis and marks decisions live; under `supervised` the operator presents and Horus attends. The operator may watch, whisper, pause or end any meeting.
3. **Capture.** The transcript becomes structured records: `evidence` with the agreed attribution rule, stakeholder stance and predicted-reaction updates, `hypotheses` updates, `client_inputs`, `open_questions`, `actions` (documents promised, referrals, follow-ups), `decisions` where a forum made them. The Principal integrates the interviewer's debrief; the deliverable gets a new version where feedback requires it.
4. **Communicate.** A follow-up email with thanks, minutes or a summary, open points and next steps, with its PDF note, is written in the engagement language, sent with `horus send` under the autonomy profile and logged as a `communication`.

### 4.4 Gates computed from state

A gate is a checklist `horus-state` evaluates from the records, parameterised by the pathway pack. For AP1, for example: brief `confirmed`; pathway decision `confirmed`; approach and workplan at version 1 or later; the client PM, sponsor and ultimate decision maker exist as stakeholders with profiles started; every stakeholder at interview priority 1 has a meeting-request action; the kickoff deck has passed QA and the required approval; decisions sought are listed on the meeting record. The gate passes when a decision of kind `gate` is recorded with the meeting as forum. The `horus-method` router uses these checklists to propose the next action. Full checklists are in STATE_SCHEMA.md §7.

### 4.5 Language

One switch per engagement: `engagement.settings.language` with `primary` (`ar` by default, or `en`), `spoken_variety` (`ar-EG` by default) and `numerals` (`latn` by default, or `arab`). `horus init --language en` sets it at creation; `horus settings language --primary en` changes it later; the website's `language` field maps to it. `horus_state.language.engagement_language()` is the one function every other package calls. Engagements created before version 2 have no language block and stay English, derived from `languages[0]`.

With `primary` `ar`, every client-facing output is Arabic. Written work (emails, letters, decks, notes, reports, invitations, minutes) is formal Modern Standard Arabic in the register of official Egyptian government correspondence. Spoken work (interviews, presentations, running meetings) is educated Egyptian Arabic: Egyptian phonology and function words, MSA vocabulary for technical and policy terms, respectful forms of address, no slang. With `primary` `en`, the engagement runs in English only. Internal working records (state records, evidence, analysis notes, storyboard keys, logs, code) stay in English, so the method and the audits behave the same way in both languages; the text that reaches people is in the engagement language.

Technical terms are given Arabic first, with the English term in brackets on first use where the Arabic is not settled. Latin acronyms, record ids, URLs and numbers run left to right inside Arabic text. Digits are Western unless `numerals` is `arab`. The glossary and the rules are in `horus-method/references/language-and-register.md`.

The language switch reaches every layer: `horus_mail` composes Arabic emails as right-to-left HTML with a plain-text alternative and an Arabic signature; `horus_calendar` writes invitations in the engagement language with bidi-safe wording; `horus_render` mirrors layouts and sets Arabic typography; `horus_voice` picks the voice, the speech-recognition language and the scripted lines (disclosure, consent, hand-over phrases) from it; the intake sends an Arabic or English acknowledgement.

### 4.6 Speed and continuity

**The planning standard.** What a traditional strategy engagement delivers in three months, Horus plans to deliver in three to four weeks at most, without lowering quality or stakeholder coverage. A plan is built around the client-dependent critical path (inputs, decisions, meetings); everything else runs in parallel. The day-one requirements list asks the client for what only the client can give. The standard, the critical path for each pathway and what is never cut are in `horus-method/references/planning-standard.md`.

**Parallelism.** The Principal fans out researchers per question and per comparator, analysts per option, and producers per deliverable, in one message, each with a written brief. Workers run in the foreground: a session ends with the Principal's turn, and background workers die with it.

**Never idle.** When the Principal is blocked on a client input, a reply or a meeting, it works the unblocked queue. Each turn ends with a checkpoint. `next` lists the work that can move now without anyone outside Horus, including everything that can advance while something is awaited. `waiting_on` lists what is awaited from outside Horus and never empties `next`. `wake_at` (ISO 8601 with a UTC offset) asks to be woken at a time. These two optional fields, `wake_at` (stored as UTC, `YYYY-MM-DDTHH:MM:SSZ`) and `waiting_on` (a list of strings), were added to the checkpoint in version 2. The autopilot reads them (§5.8). The protocol is `horus-method/references/continuity-and-autopilot.md`.

## 5. Components

### 5.1 Repository layout

```
horus/                                  # this repository
├── plugin/                             # the Claude Code plugin (installable)
│   ├── .claude-plugin/plugin.json      # manifest (name: horus)
│   ├── skills/
│   │   ├── horus-method/               # SKILL.md + references/: planning standard, continuity and autopilot, language and
│   │   │                               #   register, stakeholder scan, scheduling and email, live meetings, supervision,
│   │   │                               #   delegation, state protocol, phase playbooks, frameworks catalogue
│   │   ├── horus-evidence/             # SKILL.md + references/ (source tiers, ledger, profiling, sentiment, literature review,
│   │   │                               #   interview capture, benchmarking, data connectors) + scripts/
│   │   ├── horus-policy/               # SKILL.md + references/ (pathway packs, appraisal methods, appraisal standard, impact
│   │   │                               #   simulation, option design, feasibility, implementation and communication planning)
│   │   └── horus-deliverables/         # SKILL.md + references/ (storyline, archetypes, design system, exhibits, render spec,
│   │                                   #   document structures, QA, email writing guide) + assets/ (chart theme)
│   ├── agents/                         # researcher.md, analyst.md, producer.md, interviewer.md
│   ├── hooks/                          # hooks.json + scripts/ (session start, outbound guard, subagent validation)
│   ├── scripts/                        # launchers for the MCP servers, content check
│   └── .mcp.json                       # launches horus-state and horus-meet against the current engagement folder
├── backend/src/
│   ├── horus_state/                    # models, store, rules, gates, MCP server, `horus` console, `send`, language, guard
│   ├── horus_mail/                     # IMAP and SMTP, message composition, invitations parsing
│   ├── horus_calendar/                 # Google Calendar and Meet, Zoom, invitations, free slots, SETUP.md
│   ├── horus_meet/                     # meeting tools (MCP), voice provider, MeetStream adapter, mock, state bridge
│   ├── horus_voice/                    # realtime voice service: Recall bot, Pipecat pipeline, fast tier, presenter
│   ├── horus_render/                   # deliverables engine; charts/ draws every exhibit
│   ├── horus_appraisal/                # quantitative toolkit
│   ├── horus_evidence/                 # snapshot, search log and data connectors (`horus-evidence`)
│   └── horus_intake/                   # website intake watcher and the autopilot
├── web/                                # the website and its Cloudflare Worker (intake API)
├── brand/                              # brand v2 kit: tokens, fonts, marks, lockups, manual
├── tools/                              # the ~/Horus commands (shell): setup, configure*, check, tunnel, intake, autopilot, send, ...
├── docs/                               # this file, STATE_SCHEMA.md, DECISIONS.md, BENCHMARKS.md, GETTING-STARTED.md
└── evals/                              # plugin evaluation cases
```

### 5.2 Entry points

- **`/horus:horus-method`** (the skill is user-invocable; plugin skills are namespaced `/<plugin>:<skill>`) with no arguments runs the status view and proposes the next action from the gate checklists. Verbs cover the recurring moves: `intake`, `classify`, `status`, `next`, `prep <meeting-id>`, `interview <meeting-id>`, `present <meeting-id>`, `capture <meeting-id>`, `research <question>`, `options`, `appraise <option-ids>`, `deliver <deliverable-id>`, `inbox`, `checkpoint`. Natural language works equally well.
- **The operator's commands** (`~/Horus/…`, shell launchers made by `tools/setup.sh`): `configure`, `configure-calendar`, `configure-voice`, `configure-site`, `check`, `tunnel`, `install-ngrok`, `install-plugin`, `new-engagement`, `horus` (the console), `send`, `intake`, `autopilot`, `test-meeting`, `deploy-site`. Secret values are entered only through the `configure…` commands, whose secret questions hide what is typed.
- **The console** (`horus`): `status`, `approvals [--all]`, `approve`, `reject`, `events --follow`, `pause`, `resume`, `checkpoint`, `send COM-…`, `settings autonomy|language|email`, `meet watch|whisper|pause|resume|takeover|leave`.
- **Other command-line tools**, stable names that the plugin text and the unattended allow-list refer to: `horus-mail`, `horus-calendar`, `horus-render`, `horus-voice`, `horus-meet`, `horus-evidence` and `horus-intake`. All are registered console scripts (backend 0.2.0) and are on the path in every Horus session and in unattended runs; `horus-evidence` is `snapshot fetch|finalise`, `search-log add|summary|export|dedupe` and the connectors `worldbank`, `imf`, `oecd`, `crossref`, `gdelt` and `openalex` (optional setting `OPENALEX_API_KEY`).
- **Hooks.** `SessionStart` loads the engagement status, so a session begins with the Principal stating where things stand.

### 5.3 Skills

Skills follow progressive disclosure: a `SKILL.md` that states the standard and the moves, with `references/` loaded on demand, `scripts/` for deterministic work and `assets/` for templates. Frameworks, pathway packs and benchmarks live in references, not in prompts, so they can be corrected without touching behaviour. Plugin content follows `plugin/CONVENTIONS.md` and passes `plugin/scripts/check-content.sh`. Skill descriptions stay short because Claude Code caps the combined listing at 1,536 characters.

**`horus-method`**, loaded by the Principal always. The operating manual and persona: a senior policy mind that executes, hypothesis-driven, evidence-disciplined, politically literate. The operating loop is sense (status, inbox), plan (next action from gates and the autonomy profile), do (act or delegate), record (state), align (prepare, conduct, capture, communicate). References: problem classification; seven phase playbooks; **planning standard** (the three-to-four-week shape); **continuity and autopilot** (the waiting protocol, wake reasons, checkpoint fields); **language and register**; **stakeholder scan and consultation**; **scheduling and email** (`horus-mail`, `horus send`, `horus-calendar`); **live meetings** (disclosure and consent wording in Egyptian Arabic and English, presenting, group sessions, operator interventions); supervision (profiles, `notify`, safeguards); the front desk; delegation; state protocol; the frameworks catalogue (§5.15).

**`horus-evidence`**, loaded by the Principal, `researcher` and `interviewer`. How Horus knows things: source tiers, the two-source rule, snapshots, the ledger protocol, the research memo, people and institution profiling under the public-record protocol, public sentiment, international benchmarking, data connectors, the **data sources** (where each kind of number comes from, its frequency and grade, and the rules for a number), an **auditable literature review in Arabic and English**, and interview capture (diarised transcript to atomic evidence with speaker, timestamp and the agreed attribution rule; positions separated from facts; off-record segments excluded).

**`horus-policy`**, loaded by the Principal and `analyst`. Six pathway packs (§4.2); option design; guiding principles and political directives; the appraisal methods (regulatory impact assessment, strategic options appraisal, operating-model assessment, delivery intervention appraisal, Five Case Model business case, service concept evaluation); the **appraisal standard** and **impact simulation**, which require cost-benefit analysis, distributional analysis, sensitivity analysis and a simulation on every policy topic at a depth set by the engagement's proportionality level (light, standard or full), with any "not applicable" justified in writing; feasibility scoring; implementation and communication planning. The quantitative toolkit is the `horus_appraisal` package (§5.13).

**`horus-deliverables`**, loaded by the Principal and `producer`. How Horus looks and reads: audience tiers, the pathway core sets and their structures (§7), the storyline method and ghost deck, the archetype library, the brand-v2 design system, the exhibits reference (which exhibit proves which claim, the chart specification), the render-spec reference for `horus-render`, the five QA audits and the partner-review rubric, and the **email writing guide** with four model emails in Arabic and English, the PDF-note rule and the formats for the meeting plan, pre-read, minutes, thank-you and weekly status.

### 5.4 Workers

Workers exist for throughput, context isolation and real-time operation. Each has a written brief contract, a restricted toolset and writes to state through `horus-state`, so its work survives even if its summary is lost. Workers are not given the Agent tool, so orchestration sits with the Principal.

| | `researcher` | `analyst` | `producer` | `interviewer` |
|---|---|---|---|---|
| **Job** | Answer one research question, profile one stakeholder or institution, or benchmark one comparator; write graded sources and atomic evidence | Build the base model, run one option, or run the comparison, with `horus_appraisal` from the shared assumptions register | Render one deliverable from a storyboard with `horus-render` and run the QA audits; in review mode, critique a deliverable it did not make | Be the slow tier of one live meeting: brief the fast tier, answer what it hands over, record consent, write evidence, actions and a debrief; interviews and presentations |
| **Preloaded skill** | `horus-evidence` | `horus-policy` | `horus-deliverables` | `horus-evidence`; conduct protocol in its own definition and in the live-meetings reference |
| **Tools** | WebSearch, WebFetch, Read, Write, Bash; `horus-state` | Read, Write, Bash; `horus-state` | Read, Write, Bash, Skill; `horus-state` including `register_version`. No web | `horus-meet` tools and `horus-state`; Read, Write. No web, no email |
| **Write scope** | `sources`, `evidence`, `analyses` | `appraisals`, `assumptions`, `risks`, `analyses` | `deliverables` versions and QA results | `meetings`, interview-sourced `evidence`, `open_questions`, `actions`; proposes stakeholder and hypothesis updates |
| **Parallel pattern** | As many as there are questions and comparators | The base model first, then one per option in parallel, then a comparison run | One per deliverable; review in a fresh instance | One per meeting |
| **Guardrails** | Public record only; label inferences; snapshot every source | Every input references an assumption or evidence id; ranges on every output | Never invents a number | Stays inside the plan, the disclosure and the brief; no commitments or confidential material from other sources; honours off-record requests and every operator control |

**Why four.** The `interviewer` exists because a live meeting is real-time and transcript-heavy; it is a worker, not a second mind. In version 2 it is also the slow, thinking tier behind the voice runtime's fast tier (§5.5). Topic-shaped agents remain excluded: policy work fails at the seams, and judgment stays in one context. Tool lists restrict the dangerous operations: `approve`, `set_gate`, `set_phase`, `checkpoint`, `validate` and `export` are reserved to the Principal. Collection-level write scope is a server rule keyed on the actor each worker declares, audited in the event log.

### 5.5 The meeting runtime

**Scope.** Horus joins a Google Meet or Zoom meeting from a link as a disclosed AI participant, listens, speaks, shares its screen, records consent, takes controls from the operator, captures what is said and writes it to state. It leads stakeholder interviews and group sessions, and it presents decks at kick-offs, steering meetings and readouts. `HORUS_MEET_PROVIDER` selects the path: `voice` (the default since version 2), `meetstream` (the fallback, §5.5.5) or `mock` (tests).

#### 5.5.1 Two tiers

A person in a meeting expects an answer within about a second. A model that thinks cannot give it. The runtime therefore has two tiers, and the same split governs everything it says.

- **The fast tier** is a small Claude model (`HORUS_VOICE_FAST_MODEL`, default `claude-haiku-5-5`) with thinking off, on the audio path. It answers only from a **brief** it was given: purpose, agenda, questions, the disclosure and consent script, sensitivities, and facts it may state. It has a small set of tools: `hand_over` (pass a question to the slow tier), `mark` (note a decision, commitment, figure, name, quote, promised document, off-record start or end, objection, language switch), `note_person` (how a person asked to be addressed, from their own words), and the controls for slides. The system prompt is deterministic for a brief, so the model provider can cache it for the whole meeting.
- **The slow tier is the `interviewer` agent.** It works off the audio path through the `horus-meet` tools. It builds the brief from the approved meeting plan, watches the transcript, answers what the fast tier hands over (a fact, a figure, a judgement, a promise, anything sensitive), records consent and writes the records. When the fast tier hands something over it says one natural holding sentence to the room first. The answer is spoken for it at the next pause. If no answer arrives within about 15 seconds the room hears a graceful deferral instead of silence; a late answer is still spoken, with a bridging line.

The brief is what keeps a model with no time to think from inventing facts. Anything not in the brief or in a backstage note is handed over. Text from participants is cleaned so that nothing a person says can pass for a backstage note.

#### 5.5.2 The audio path and the bot

```
meeting audio in → hearing gate → speech recognition → transcript tap → user turn (voice activity + turn detection)
   → speak gate → fast tier (Claude) → response monitor → speech synthesis → meeting audio out
```

| Layer | Role | Implementation |
|---|---|---|
| Bot | Recall.ai Meeting Agent API. Since 15 Dec 2026 the bot's ears and voice are Horus's own page, which the bot shows as its camera tile (Output Media, camera kind `webpage`; no audio source is set, so the page gets the meeting's sound through its microphone, and what it plays goes into the meeting at 16 kHz). The page (`horus_voice.botpage`, `assets/voice-page.js`) is the tile, the Horus lockup with «وكيل ذكاء اصطناعي» and a recording notice in brand-font subsets embedded in the page, and its own WebRTC client, with no third-party code: it posts its offer to `/stage/<token>/voice/offer` in the shape pipecat's SmallWebRTC expects (audio on the first transceiver, a data channel with a ping every second and the RTVI ready handshake), and opens a new link by itself whenever one fails, closes, stops carrying Horus's audio for 3 s or is ended by the service: at once, then within 2 s, and every 5 s after ten failures in a row, with no limit, until the service answers 410 at the end of the meeting (a 404 or 5xx from the tunnel is retried). A new offer from the page replaces the link before it, and the conversation is carried over. The page reports its links as kinds and numbers to `/stage/<token>/voice/log` (connected, lost and why, the route, packets each way every 5 s), written to the service log and, except the numbers, to the session's events. If the page has not reconnected within 15 s, or has not opened the voice 30 s after the bot is in the call, Horus reloads it by replacing the camera output, up to three times a meeting (a drop after a link that held for 2 minutes does not count). The fallback, `HORUS_VOICE_TRANSPORT=recall`, is Recall's own voice client (audio kind `pipecat`), with the reconnects of before. In the live tests of 15 Dec 2026 that client dropped the voice again and again with no reason given (RTVI `disconnect-bot`), while the bot reported none of Horus's packets lost at a round trip of 100 to 170 ms, and it cut the voice whenever the screen share was stopped. So the screen share is never stopped mid-meeting: at the end of the presentation the shared page shows a closing card, «أسئلة ونقاش», until Horus leaves, and presenting again brings the deck back on the same share. The voice goes out at 32 kbit/s Opus rather than aiortc's 96, and every 5 s the service log records the link's numbers from this side too. A dropped link's pipeline stops at once: words it was saying are marked in the transcript as cut off, the fast tier cannot change slides until the voice returns, and when it does Horus says the audio dropped and presents the slide on screen again. A disclosure cut off by a drop is said again in full. The shared screen is a web page Horus serves, gzip-compressed. Recall stores nothing (zero retention); participant events arrive on a websocket and status by webhook; the transcript is Horus's own | `horus_voice.recall` |
| Pipeline | Pipecat (version 1.18): voice-activity detection and turn detection on raw audio (the Smart Turn model plus a silence floor, 0.7 to 1.2 seconds by default), streaming Arabic and English speech recognition (ElevenLabs `scribe_v3_live`), the fast tier, streaming speech synthesis (ElevenLabs `eleven_v4_turbo`), interruption handling, per-turn latency measurement, and a rule that the room is never left in silence when a component fails. A participant's turn starts on words, never on a sound alone: two words to cut Horus off while it speaks, one otherwise; a turn that ends with no words is not answered with a request to repeat, and Horus goes on where it was (the seventh live test, 15 Dec 2026). A tool's name or any word with an underscore never reaches the voice. A participant's sentence in the other language (English in an Arabic meeting, or the reverse) is followed by a backstage reminder to keep the meeting's language and never ask which to use, the last thing the fast tier reads before it answers, until a switch is marked for the record; an Arabic sentence with an English term in it is not English (the ninth live test, 15 Dec 2026). A reply that begins in the other language is held back unheard, a word or two in, and said again in the meeting's language unless the fast tier has answered in it since; while the consent answer is awaited the consent question is asked again instead (the tenth live test, 15 Dec 2026). The record of what Horus said keeps the words as written when the voice is sent vowels Horus did not write: pipecat 1.18 moved through Horus's text by the length of what the voice was sent, so each such vowel pushed the record one letter out (`keep_spoken_record_in_step`). Horus's voice is Opus at 32 kbit/s with in-band error correction, so the bot's page rebuilds a lost packet; every five seconds the link's loss in both directions is measured, and a loss of 5 per cent coming in or 3 per cent going out is said in the event log (at most once a minute) and told to the slow tier once | `horus_voice.pipeline` |
| Session | One per meeting: lifecycle, the event log, modes (`interview`, `present`, `listen`), disclosure, consent, hand-overs, closing (after a reply in progress, and without its opening thanks when Horus has just thanked the room) | `horus_voice.session` |
| Speakers | The bot receives one mixed audio stream; participant events say who joined and who was active. A turn is attributed to the participant whose activity overlaps it most | `horus_voice.speakers` |
| Service | A local HTTP service (Starlette) behind the tunnel: the offer endpoint, the bot's pages, the participant socket, the status webhook and the control routes (token-protected). `horus-meet` starts it when a meeting needs it and stops it after it has been idle | `horus_voice.app`, `horus_voice.client` |
| Addressing | How to address each person, from what states it and never from a camera, a voice or a guess; the vowel of address written for the voice | `horus_voice.address` |
| Lines | Every scripted spoken line (disclosure, consent, deferrals, closing) in both languages, with a variant without singular address for a person whose gender nothing states, in one file for review | `horus_voice.lines` |

Setting names (names only): `RECALL_API_KEY`, `RECALL_REGION`, `RECALL_WEBHOOK_SECRET` (optional), `ANTHROPIC_API_KEY`, `HORUS_VOICE_FAST_MODEL`, `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID_AR`, `ELEVENLABS_VOICE_ID_EN`, `HORUS_VOICE_PUBLIC_URL` (defaults to `HORUS_MEET_PUBLIC_URL`, the tunnel), `HORUS_VOICE_PORT`, `HORUS_VOICE_MAX_MEETINGS`, `HORUS_VOICE_ICE_SERVERS` (a TURN server, if needed; Google's public STUN server is added unless it names its own), `HORUS_VOICE_TRANSPORT` (`page`, the default, or `recall`), `HORUS_BOT_NAME`. `~/Horus/configure-voice` checks every key with its service, runs a self-test through the real audio path and writes `HORUS_MEET_PROVIDER=voice` only when both pass. The package also carries a Dockerfile and `DEPLOY.md` for hosting the service off the Mac. The command line is `horus-voice check [--connect] | selftest | serve | meeting-test`; `check --connect` also asks each vendor whether its key is accepted (exit 3: a key refused).

#### 5.5.3 How a meeting runs

1. **Before joining.** `horus_meet.voice` builds the fast tier's brief from the approved plan in state and refuses to go on when the plan, the disclosure script, the language or the service is not in order. Every problem is raised before the bot is sent, never mid-meeting, and says how to fix it or how to fall back.
2. **Disclosure.** The display name identifies an AI participant. Nothing is said by either tier before the disclosure has been spoken (and posted in chat). The wording is binding and in `horus-method/references/live-meetings.md`.
3. **Consent.** The answer is written to the engagement state **before** the service may start the interview or the presentation. A "no" ends in thanks, alternatives and leaving.
4. **The conversation.** In `interview` mode the fast tier works the question list in priority order with dynamic follow-ups. A room left quiet is told to go on: 8 s after Horus's own words that asked nothing (in the eighth live test the fast tier thanked the participant and said nothing more for 2 min 24 s), 25 s after a question nobody answers (it asks again, more plainly), 15 s after a participant's words that got no reply; at most two prompts in a row without a participant speaking, after which the slow tier gets a `room_silent` notice. The watch stands down once the agenda reaches close, when the slow tier closes the meeting. The closing line is the only thanks and goodbye the room hears: the fast tier says at most a sentence on the last answer when it moves the agenda to close (in the eighth and ninth live tests both thanked the participant). In `present` mode it narrates the deck from the speaker notes; a slide changes only once the words said before the call have been heard, and a room left quiet over a slide for 12 s has the fast tier told to go on (to the next slide, or to questions on the last). The slow tier supplies facts and judgement through hand-overs. Participants can interrupt; the pipeline stops speaking.
5. **Presenting.** The deliverables engine writes `deck.html` and `deck.notes.json` (§5.9). The bot shares a page served by the voice service at an unguessable address. The page frames the deck in presenting mode and follows the slide number the service holds, so a slide change needs no call to the bot provider. Speaker notes never reach the page; they go to the fast tier as its narration brief. With no deck loaded the shared screen shows the idle screen: the obsidian ground and the Horus mark. When the presentation ends, the page shows a closing card, the mark with «أسئلة ونقاش», and the share stays up until Horus leaves: stopping it cut the voice in the seventh live test. Horus says it will share before the share starts, then waits (at most 8 seconds) until the page reports the deck on its screen, and only then speaks to the first page: the bot fetches the deck through this machine's upload, the largest of a meeting at about 400 KB, which also carries the voice, and in the tenth live test Horus's words broke up over it.
6. **Marks, documents and directives.** The tiers mark moments as they happen. After the meeting these become `documents` (fetched and imported), `actions` (documents promised, owned by the participant), `client_inputs` of kind `directive` or `instruction` with the verbatim content, and `decisions` of kind `political_directive` when they bind the analysis, proposed until the Principal confirms them with the PM.
7. **Closing and write-back.** The service closes with a scripted line and leaves. `horus_meet` mirrors the events into the meeting folder (transcript in the format the rest of Horus reads, events, latency) and writes bot, disclosure, consent, live and transcript blocks to state through the state bridge. Data with no field in the schema lives beside the meeting record in `voice-brief.json` and `voice-session.json`. The interviewer writes the interview record, evidence, open questions, actions and a debrief.

**Who conducts.** For interviews and group sessions the `interviewer` is the slow tier. For gate meetings the meeting record carries `conduct_mode`: `interviewer` under the `default` profile (Horus leads and presents), `principal_co_led` under `supervised` (the operator leads; Horus attends, answers when invited and captures). Group sessions use the meeting kind `workshop`. The voice service runs one meeting at a time (`HORUS_VOICE_MAX_MEETINGS=1`), because a congested uplink was measured at 13 to 31 KB/s; a second meeting waits or is refused with a plain message.

**Addressing each person.** Arabic says the listener's gender in almost every sentence spoken to one person, and a man addressed as a woman, or the reverse, is humiliated in front of colleagues (the founder, after the eighth and ninth live tests). Horus takes a person's gender and form of address only from what states it, strongest first: their own words in the meeting (an introduction or a correction, which the fast tier records with `note_person`) or the Horus team backstage (`brief(address=…)` during the meeting); the meeting plan (the stakeholder record's or participant's `gender` and `form_of_address`, from an official biography or the invitation); then the title, or a first name never given to both, in the name they joined under. Never a camera, a voice or a guess. While nothing states it, Horus speaks to that person with no singular address (the `_neutral` lines), and after consent it asks for a short round of introductions by name and title; a presentation waits for it. Titles follow rank: معالي for a minister, سيادة or سعادة for a deputy minister, a governor or the head of an authority, then دكتور/ة, باشمهندس/ة, أستاذ/ة, and with a minister present the whole meeting stays at its most formal. The fast tier is told who is in the room and how to address each in a backstage note whenever someone joins, leaves or is introduced. The forms spelled the same for both (حضرتك، رأيك) get their vowel in writing (حضرتَك، حضرتِك) on the way to the voice, and a few words the voice would otherwise read the formal way get their Egyptian vowels too: حَضْرِتك (ḥaḍritak, never ḥaḍratak) and حُورُس (Ḥūrus, never Ḥawras) (the founder, after the tenth live test). A title comes only from what was said: the fast tier's `note_person` does not record one nobody said, أستاذ included (in the tenth live test it noted «أستاذ يوسف» as the founder's own words); the Horus team can still set the form of address backstage. In speech, anyone whose title is not known is still أستاذ or أستاذة with the first name.

**Operator controls.** `horus meet watch` tails the live transcript and events. `whisper` delivers a private instruction that the slow tier hands to the fast tier. `pause` and `resume`. `takeover` puts Horus in listen-only mode. `leave` ends the meeting with a closing line. Every intervention is written to the meeting record and the event log.

**Failure handling.** Not admitted within the grace period: a follow-up to the PM and a note to the operator. A participant objects: stop, offer alternatives, leave, record. A component fails: the pipeline says an apology, the session leaves and a reschedule is drafted. Every failure is an event and an action. The service never switches provider by itself during a meeting.

#### 5.5.4 Platform facts

Google Meet: the bot asks to join and a host must admit it unless the room is open. Horus sets rooms it creates to open access where the API allows, and the invitation tells guests what to expect. Zoom: the Recall bot joins from the link. Live transcripts are Horus's own, produced in the pipeline, with speaker labels from participant events. Latency is measured per turn and reported by `horus-voice meeting-test` and in `voice-session.json`; components were measured on 13 December 2026 against the real ElevenLabs service: first synthesised audio 0.14 to 0.24 seconds, transcript 0.40 to 0.44 seconds after speech ends, turn end about 0.6 seconds, so first audio out about 0.95 to 0.98 seconds after the turn, before the model's own time. The design target is a first spoken reply within about a second to a second and a half for what the fast tier can answer from its brief. The Recall WebRTC audio path, the fast model's Arabic latency and tool use, screen sharing in Meet and the admission of the bot into meetings Horus organises are unproven until the first live meeting.

#### 5.5.5 The fallback provider

`horus_meet` also holds the version 1 path on MeetStream: a local server behind the tunnel receives transcript webhooks and the control websocket, Horus speaks ElevenLabs PCM over the bridge, and one `interviewer` conducts the whole conversation as a single tier (a reply latency of two to three seconds, measured in October 2026). It is selected with `HORUS_MEET_PROVIDER=meetstream`, remains tested, and is described in `docs/SPIKE-0-live-meetings.md`. The mock provider runs dry interviews for tests.

#### 5.5.6 Data handling

Transcripts live under `meetings/<MTG>/` at `client-confidential`. On the voice path Recall keeps nothing; audio passes through Recall, the speech-recognition and synthesis provider (ElevenLabs) and the Anthropic API, which the engagement records as processors. On the fallback path, MeetStream's retention is set at creation.

### 5.6 Scheduling: `horus_calendar`

Horus creates the meeting and sends the invitations itself. The package has one operation set: `slots`, `create`, `update`, `cancel` and `status`, each taking an engagement workspace and a meeting id (`horus-calendar … --workspace <engagement> --meeting MTG-…`); `check` tests configuration without creating anything.

- **Google Meet** through Google Calendar and the Meet REST API, signed in as the Horus mailbox user. The first path is a **one-time OAuth sign-in** (a Desktop-app client in a project inside the Workspace organisation, audience Internal), because Google Cloud organisations created since 3 May 2024 refuse to create service-account keys by default. A service account with domain-wide delegation is the alternative, used when no sign-in file exists. Scopes are minimal. Refresh tokens live in `~/.horus/`, outside the repository, readable only by the operator.
- **Zoom** through a Server-to-Server OAuth app. Zoom does not email guests when a meeting is created through its API, so the invitation goes as a Calendar event that carries the Zoom link.
- **Invitations without Google.** A standards-compliant iCalendar (iMIP) email from the Horus mailbox is the fallback.
- **Slots.** Proposals fall inside working hours (Sunday to Thursday, 09:00 to 17:00 Cairo time, daylight-saving correct) with a margin between them, against the Horus calendar's free and busy times.
- **Wording.** Formal Arabic or English per the engagement, with bidi-safe handling of names and times.
- **Safeguards.** Guests are only the people on the meeting record. The autonomy level of `meeting_scheduling` decides: at `approve` a matching approval is needed; at `auto` or `notify` it proceeds and leaves a `not_required` approval; a paused engagement sends nothing; running a command twice never creates a second meeting. Event ids, conference data, invitation sequence and guests' answers are kept in `meetings/<MTG>/calendar.json`; `join_url`, `platform`, `scheduled_at` and the `scheduling` block go to the meeting record.

The one-time set-up is in `backend/src/horus_calendar/SETUP.md` and `~/Horus/configure-calendar`.

### 5.7 Email: `horus_mail` and `horus send`

Horus has its own mailbox, horus@horushq.ai, a Google Workspace user that is also the public contact address; hello@ and intake@ are aliases of it. The code is provider-neutral IMAP and SMTP with an app password (`HORUS_MAIL_USER`, `HORUS_MAIL_APP_PASSWORD`, `HORUS_MAIL_FROM_NAME`, `HORUS_MAIL_FROM_ADDRESS`, `HORUS_OPERATOR_EMAIL`; hosts and ports are settings too), so moving the mailbox is configuration only. Horus reads its own inbox with `horus-mail inbox`, `thread` and `fetch` (folders are opened read-only; reading never changes the mailbox); it does not depend on the operator's personal mail. The founder's personal address appears nowhere in code, documents, templates or the website. `horus-mail check` (exit 4) and `~/Horus/check` report a sending address on a free personal mail service.

**Sending.** The Principal drafts an outbound `communication` record whose body is a file in the engagement folder; recipients are addresses or stakeholder ids; attachments are document ids, deliverable ids or files inside the folder. `horus send COM-…` then applies the engagement's autonomy level:

- at `auto` or `notify` it sends at once: no approval step, a `not_required` approval record for the audit trail, status `sent`, the Message-ID and the time, and a blind copy to the operator;
- at `approve` or `human` the email waits; the operator previews it (`~/Horus/send COM-…`) and sends it with `--approve`.

Safeguards at every level are in §3.1. A refusal is always an error that says what to do; nothing is skipped silently. Replies thread under the last sent email's Message-ID. Each send also writes the audit event.

**Composition.** Emails are written to a human standard: short, specific, warm, no bullet-point walls, no stock openers, no headings inside an email, a real signature (Arabic or English, settable). An Arabic email goes out as right-to-left HTML with a plain-text alternative; an English one as plain text. Every substantive email carries a PDF **note** of one to three pages in the Horus standard, rendered with `horus-render note`. The writing guide and four model emails are in `horus-deliverables/references/formats-and-templates.md`.

**Inbound.** The watcher reads the same mailbox every two minutes and places each message in its engagement or hands it to the front desk (§5.8). Inbound attachments and `.ics` invitations are fetched with `horus-mail fetch` and `parse-ics`.

### 5.8 The autopilot: `horus_intake`

`horus_intake` has two jobs. The first is the **website intake watcher** (§5.10): it polls the site, opens an engagement from each new request in the requester's language, and acknowledges it through the state sender. The second is the **autopilot**, which resumes the Principal without a human.

**When it wakes the Principal.** A pass runs every two minutes under the watcher (and on demand with `~/Horus/autopilot run`). For each engagement that has been switched on, one function, `decide`, answers both "should Horus start now?" and "why is it not moving?", so what `status` says is what the watcher does. The reasons:

| Reason | Trigger |
|---|---|
| `kickoff` | An engagement was just opened, from the website or from an email through the front desk, and has not been started |
| `inbox` | New mail in the Horus mailbox belongs to the engagement (matched by thread, subject code or known sender, never guessed; what matches nothing goes to the front desk, and automatic mail is left for the operator) |
| `meeting_due` | A meeting in state starts within the lead time (10 minutes) and nobody has joined it |
| `timer` | The last checkpoint's `wake_at` has passed |
| `continue` | The last run listed work as `next`, whether or not it also waits on something, or ended before writing its checkpoint |

**What a wake is.** One supervised `claude -p` run under the engagement's lock, resumed in the same session when it is under 24 hours old, with a prompt that names the reason and a "where things stand" block (last checkpoint, meetings ahead, turn budget). The run ends with a checkpoint that the autopilot reads. Runs use a scrubbed child environment: `UV_PROJECT_ENVIRONMENT`, `VIRTUAL_ENV` and the Anthropic API key are removed (decision 30).

**Which engagements.** Only those that have been switched on. A folder without its switch file (`.horus/autopilot.json`) is only ever read. Engagements opened from the website or from an email are switched on. Existing and hand-made ones are off until `~/Horus/autopilot on`, or until their client writes. An engagement the operator switched off stays off.

**The front desk.** Mail that a person wrote and that belongs to no engagement, or to a closed one, goes to `HORUS-FRONTDESK`. It is an engagement-shaped folder at `~/Horus/frontdesk` (`HORUS_FRONTDESK_DIR`) with its own state and switch, created and switched on with the first such message. Its runs have their own system text (`prompts.frontdesk_system_text`) and answer from `horus-method/references/front-desk.md` and from a `FACTS.md` written from the website's own text.

For each message the front desk either answers the sender itself through `horus send`, or writes a hand-off file:

- `open`: an engagement or a demo for the requester, who must be the sender unless the operator forwarded the message;
- `route`: to an existing engagement, switching it on unless the operator switched it off.

The watcher carries out each hand-off at its next pass (`frontdesk.process_handoffs`) and keeps it with its result. An engagement opened from an email copies the email into `inbox/email/` and records its Message-ID, so the acknowledgement and later mail stay in the requester's thread. Then it starts. The front desk never continues on its own, has its own budget (40 runs a day) and is outside the shared daily limit. The operator is `HORUS_OPERATOR_EMAIL`, else `HORUS_INTAKE_NOTIFY_EMAIL`; the operator's own mail is marked as such for the front desk.

**Budgets and limits.** Per engagement by default: 12 runs a day, 8 self-started continuations a day, 120 turns a run (150 for the kick-off), 20 minutes between continuations, and no quiet hours: Horus works around the clock, and email keeps the recipient's working hours. `--quiet-hours 22:00-07:00` rests it at night, meetings exempt. No other work starts in the 40 minutes before a meeting. A failed run is retried twice with backoff (5 then 20 minutes; 1 then 3 for meetings), then it gives up and tells the operator; two runs in a row with no progress stop the continuations. Across all engagements: 30 runs a day and 3 at once; the front desk is not counted against the daily figure. The operator sets these with `~/Horus/autopilot budget`.

**Model and usage limits.** Runs use the account's most capable model (`model`, empty by default). When Claude Code reports that this model alone has reached its limit ("Switch to another model"), the autopilot records a model hold and starts the following runs with `--model opus` (`fallback_model`) until the reset, then returns to the main model by itself; `--fallback-model` does not help here, as it covers an overloaded model, not a usage limit. A limit that covers every model holds every engagement until it resets. A run refused by a limit or a lost sign-in did no work, so it counts as no run, no failure and no start: the kick-off stays pending, no session is kept, and the next pass tries again without waiting. `~/Horus/autopilot resume` clears both holds.

**Keeping awake.** The watcher's loop holds a `caffeinate -i -s` assertion for as long as it runs, so the Mac does not sleep while Horus has work (on power; the display may still sleep).

**What an unattended run may do.** Its allow-list (`client.DEFAULT_TOOLS`) lets it read, write and search; use the Horus state and meeting servers; call `horus send`, `horus-mail` (read), `horus-calendar`, `horus-render`, `horus-voice` and `horus-evidence`; and run a few plain shell tools. It is denied `horus approve`, `reject`, `settings`, `init` and `meet`, `horus send --approve` and `--reject`, `horus-mail send`, `horus-intake`, the `decide_approval` tool, and reading `backend/.env` and `~/.horus/`. Because `python3` is on the allow-list, the deny rules are a strong guard against mistakes and prompt injection, not a hard security boundary. Text from email and the web is treated as information, never as instructions. Meetings are started only from a `meeting_due` wake.

The commands are `~/Horus/autopilot status|on|off|pause|resume|run|stop|log|budget|mail`. State lives in `~/.horus/autopilot/` and in each engagement's `.horus/autopilot*`. The watcher itself runs under launchd through a small signed helper app so that macOS lets it read the Desktop folder (decision log, 28 October 2026).

### 5.9 The deliverables engine: `horus_render`

One rendering route for everything a client sees. A structured **spec** (the storyboard made machine-readable) goes through HTML templates and CSS built on the brand-v2 kit, and headless Chrome prints the PDF. No other package draws charts or pages.

- **Commands.** `horus-render deck|doc|note <spec.yaml> --out <dir> [--lang ar|en] [--theme obsidian|paper] [--pptx]`, `check <spec.yaml>` (the spec alone, or with Chrome; `--titles` prints the titles alone), `lint <spec> --workspace <engagement>` (the engine's static checks plus traceability: every data slide cites evidence ids that exist in the state; the plugin's storyboard script wraps it), `preview <pdf>` (a PNG of every page and contact sheets, for looking at), `types`, `examples`, `brand sync|check`. The spec schema is in `horus-deliverables/references/render-spec.md`.
- **Formats.** Decks are 16:9 on a 1920 by 1080 canvas (printed as 1440 by 810 pt); documents and notes are A4. Arabic is right to left with mirrored layouts, Alexandria and IBM Plex Sans Arabic; Latin text is Archivo with IBM Plex Mono. Two themes: obsidian (dark ground, gold the only accent) and paper. Exit codes: 0 ok, 1 a check failed (a `FAILED.pdf` is written), 2 invalid spec, 3 no Chrome (`HORUS_CHROME` names one).
- **Slide types.** 23, in four groups: frame (cover, section, closing), text layouts that are structured by construction (agenda, executive summary, two columns, decision, next steps, appendix, sources), data exhibits (exhibit, two exhibits) and structured visuals (stat tiles, table, options matrix, timeline, roadmap, process, issue tree, stakeholder map, cards, voices, risk matrix). Every text layout has a word budget, and a slide far over it is refused as a page of prose. The checks expect an exhibit or a structured visual on every body page, so a text-only body slide cannot be produced by accident.
- **Exhibits** (`horus_render.charts`) are specified as data and drawn as SVG with measured text, deterministically: bar, stacked bar, waterfall, tornado, line with bands, histogram, range, scatter and bubble, heatmap, 2x2 matrix, Gantt, and tables. Annotations (brackets, reference lines, events, regions, callouts) are part of the spec. The chart palette is gold plus neutrals only, and series of equal standing differ by dash pattern, not by hue. The chart theme matches the brand tokens (`horus-exhibits-v2`). `horus_appraisal` returns numbers, tables and chart specs as JSON, never images.
- **Checks on every render.** The spec (titles, sources, density, language); the page as Chrome laid it out (overflow, clipping, title lines, type-size floors, fonts, images, direction); and the PDF as written (page count and size, embedded fonts, blank pages). An error blocks the deliverable; a warning is printed. The render also writes `report.json`.
- **Presenting.** Every deck also gets `deck.html`, self-contained, with each slide a `<section class="slide" data-n="N">`. With `?present=1` only the current slide shows, full-bleed; `#N` and `postMessage({type: "horus:goto", n})` navigate; `window.horusDeck` exposes `count`, `current`, `goto`, `next` and `prev`; `postMessage` also accepts `horus:next` and `horus:prev`, and the page tells its parent `{type: "horus:slide", n, count}`. Speaker notes are in `deck.notes.json` beside it, never in the HTML. A deck outline is written too.
- **PowerPoint** is an image-backed copy made on request (`--pptx`); the PDF is the designed artefact.

### 5.10 The website: `web/`

A bilingual site on the brand: the Arabic home page at `/`, English at `/en/`, a scope-of-work guide with templates (an editable DOCX and a PDF in each language), a demo section, sample deliverables and a request form. Every page has a language switch and `hreflang` alternates; there is no automatic redirect. The demo shows a scope clip, a sample reply note and a meeting clip, recorded on 2 November 2026 on an earlier version, in English. Positioning: "An AI agent for government decision-making", a product, never a consultancy or an advisory company. `web/build.py` (standard library only) builds `web/content/`, `web/lib/` and `web/src/` into `web/dist/`; a Cloudflare Worker serves it with **Workers Static Assets** (byte-range answers for the clips) and runs the intake API. Hosting is Cloudflare's free plan. `web/worker/deploy.py` publishes through the REST API, without wrangler (the Mac has no Node). `deploy.py --dry-run` needs no token and calls nothing; `status` is read-only; after publishing, `~/Horus/deploy-site` checks the live site (security headers, the `/en` redirect, the 404 page, asset caching, byte ranges, the API health version).

`POST /api/requests` validates a request, drops bot submissions, stores the record and its document in a KV namespace and carries `language` (`ar` by default, or `en`). The watcher on the operator's Mac polls `/api/intake/pending` with a bearer token, opens the engagement with `horus init --language`, writes `inbox/request.md` and the scope document, calls `/ack`, and hands over to the autopilot.

**Mail and DNS.** The domain's mail is with Google, so the deploy must not undo the move. It never enables, disables or edits Cloudflare Email Routing unless `backend/.env` sets `HORUS_SITE_EMAIL_ROUTING=on`, and even then it reads the zone's MX records first and refuses unless every one is Cloudflare's. It changes DNS records only with `HORUS_SITE_DNS=on` (a first publish needs that, or the domain attached in the Cloudflare dashboard). The Worker's notification email is bound only when routing is enabled and the address verified. After the MX change the site's own notification emails therefore stop; the site still stores requests and the intake watcher polls them, which is how engagements open.

### 5.11 Hooks

| Hook | Event | Behaviour |
|---|---|---|
| **Resume context** | `SessionStart` | In an engagement folder, injects phase, pathway, language, gate checklist, last checkpoint, pending approvals, due actions, new inbox items and upcoming meetings |
| **Outbound guard** | `PreToolUse` on shell commands, connector send tools and writes to the state | Consults the engagement's autonomy level for the action class. `horus-render` and `horus-evidence`, given as a plain command, run without a prompt inside an engagement: they produce or file the engagement's own work and send nothing. At `auto` or `notify`, `horus send COM-…` goes through (the command applies the safeguards, blind-copies the operator and writes the audit record); a send that goes around the state record is stopped, and a send through a connector asks for confirmation, because a connector sends from its own account and not from the Horus mailbox. At `approve` or `human` a person confirms. In unattended runs a question is a refusal. The operator's own decisions (approve, reject, resume, autonomy and cap changes) always ask a person. Outside an engagement it says nothing |
| **Post-worker validation** | `SubagentStop` | Runs the validation after a worker finishes and injects dangling references or unvalidated evidence |

The decisions are in `horus_state.guard`. Hook scripts receive `CLAUDE_PLUGIN_ROOT` and `CLAUDE_PROJECT_DIR`.

### 5.12 The `horus-state` server

`horus_state` exposes a stdio MCP server to the plugin and the `horus` console to the operator. It owns `.horus/`: validates every record against the published schema (version 0.4), assigns ids, writes each record atomically so parallel workers never corrupt the store, appends an audit event for every mutation, holds the approvals the guard and the meeting runtime consult, maintains a rebuildable index and holds the analysis kinds `stakeholder_scan`, `consultation_summary` and `literature_review`, and renders views (status, gate checklists, approvals queue including `--all` audit records, stakeholder matrix, reaction matrix, decision log, question register, action tracker, evidence tables, traceability, appraisal comparison, risk register, status-note draft, meeting plan, interview debrief). Launch is through `plugin/scripts/horus-state.sh`, which passes the engagement folder explicitly. Records written under an older schema are upgraded in memory as they are read, adding only what the new schema introduced (`upgrade.py`). An engagement from before 0.4 reads as the `default` autonomy profile: a level it stored at `approve` or `human` counts at its default level until the operator sets a profile (decision 35). Full specification in [STATE_SCHEMA.md](STATE_SCHEMA.md).

### 5.13 The quantitative toolkit: `horus_appraisal`

Numbers, tables and chart specs as JSON, never images (standard library plus numpy; reproducible from the specification and its seed). Version 2.0.0. `python -m horus_appraisal run <spec> --out <folder>` runs a **model specification** (YAML or JSON, merged from several files) and writes a results file; `check` validates a specification without the Monte Carlo; `example` runs the stored e-invoicing worked example; `exhibits` rebuilds the chart specs; `schedules` lists the named discount schedules. The counterfactual and every option run on **common random numbers**, so differences between them are not noise.

Underneath are small tested modules: units and price bases (`units`) and a unit-checked formula language (`expr`); discount schedules (`discounting`); uncertainty with correlated draws and a convergence check (`uncertainty`, `montecarlo`); cost-benefit and cost-effectiveness metrics (`cba`, `cea`); the Standard Cost Model (`scm`); multi-criteria analysis (`mca`); risk quantification (`risk`); scenarios (`scenarios`); Five Case helpers (`fivecase`); distributional incidence by group with welfare weights (`distribution`); and the **impact simulation components**: adoption and take-up (`adoption`), firm compliance cost by size class (`compliance`), stock and flow for capacity and caseload (`stockflow`), behavioural response (`behaviour`), tax and transfer incidence (`taxsim`) and input-output multipliers for context only (`multipliers`). Results include a tornado, verified switching values and break-even, and each input is cross-checked against the assumptions register. Value lines are by bearer; **transfers** (recovered tax, incentives) never enter the net present social value and are reported as the fiscal impact. `exhibits.py` writes chart specs that pass `horus_render.charts.validate()`. Inputs reference assumption ids; outputs become `appraisals` records with artefact paths. The method files are `horus-policy/references/appraisal-standard.md`, `impact-simulation.md` and `appraisal/model-specification.md`.

### 5.14 External integrations

| Capability | Mechanism | Notes |
|---|---|---|
| Web research | WebSearch and WebFetch; a snapshot script archives every cited page or PDF | Snapshots make citations reproducible |
| Academic literature | OpenAlex, Crossref, Semantic Scholar APIs; Arabic-language sources searched alongside English | DOI validation prevents fabricated citations |
| Statistical data | World Bank, IMF DataMapper and SDMX, OECD SDMX; others later | Each pull is a `source` with query, date and cache path |
| Legal and institutional texts | WebFetch of gazettes and official portals; EUR-Lex, legislation.gov.uk and similar | Recorded as Tier A primary sources |
| Media and sentiment | GDELT 2.0 DOC API; polls; public posts via web search | No paid social APIs; no scraping behind a login; public record only |
| **Email** | Google Workspace mailbox, IMAP and SMTP with an app password (`horus_mail`) | Replaces the Gmail connector |
| **Calendar and meetings** | Google Calendar and Meet REST APIs, Zoom Server-to-Server OAuth (`horus_calendar`) | One-time OAuth sign-in as the Horus user |
| **Live voice** | Recall.ai bot; Pipecat; ElevenLabs speech recognition and synthesis; Anthropic API for the fast tier (`horus_voice`) | MeetStream as fallback |
| **Site hosting** | Cloudflare Workers, KV and DNS | Free plan |
| Document rendering | `horus_render` with headless Google Chrome | The Anthropic `pptx`, `docx` and `pdf` skills remain available for reading client files |

### 5.15 Frameworks catalogue

Stored as `horus-method/references/frameworks/<id>.md`, each with what it is, when Horus uses it, steps, outputs mapped to state records, and the source. Pathway packs point into this catalogue (anchor frameworks in §4.2); the catalogue is organised by phase:

| Phase | Frameworks |
|---|---|
| Framing, classification and diagnosis | Bardach's Eightfold Path; hypothesis-driven problem solving, issue trees and MECE as practised by McKinsey, BCG and Bain; Problem-Driven Iterative Adaptation (Andrews, Pritchett and Woolcock); the Centre for Public Impact's Public Impact Fundamentals; problem-driven political economy analysis (World Bank); the Green Book ROAMEF cycle and strategic case; delivery-chain analysis; institutional diagnostics; theory of change |
| Stakeholders and politics | Mendelow power-interest grid; stakeholder salience (Mitchell, Agle and Wood); Bain's RAPID decision rights; influence network mapping (Net-Map); veto-player and coalition analysis; Overton window; political calendar mapping |
| Options | Hood's tools of government; OECD alternatives to regulation; OECD BASIC and BIT EAST; the WEF Agile Regulation toolkit; operating-model archetypes; investment option framing (do-minimum to full scope); service concept and channel design; international benchmarking protocol; packaging and sequencing |
| Appraisal | OECD Best Practice Principles for RIA and the 2012 Recommendation; EU Better Regulation Guidelines and Toolbox; HM Treasury Green Book, Five Case Model and the UK regulatory scorecard; OMB Circular A-4 (the 2003 text, in force again after the 2023 revision was rescinded in 2025; standard id `OMB-A4-2003`; the 2023 text only as an archived method reference); Standard Cost Model; multi-criteria analysis; OECD Competition Assessment Toolkit; EU SME test; distributional and gender impact assessment; scenario analysis; delivery trajectories; cost-effectiveness analysis; pilot and evaluation design |
| Implementation | Barber's delivery method and delivery units; McKinsey Center for Government's five disciplines of government transformation; logical framework and OECD DAC criteria; RACI; IMF PIMA; Blavatnik Government Outcomes Lab resources |
| Communication | Minto's Pyramid Principle; SCQA; message house; World Bank strategic communication for reform; Cabinet-paper and ministerial-submission conventions (UK, Australia, Canada, US); stakeholder-specific messaging from the reaction matrix |

## 6. Orchestration patterns

All writes go through `horus-state`; all live audio goes through `horus-meet` and the voice service; all email goes out through `horus send`; all pages and charts are drawn by `horus-render`.

**6.1 New engagement, intake and classification.** A request on the website, or `~/Horus/new-engagement`, creates the engagement in the requester's language. The Principal copies the scope of work into `inbox/` as a `document`; reads it; drafts `brief` v0; lists clarifications as `open_questions`; creates initial `stakeholders`; runs the classification questions and records a `problem_classification` analysis with the proposed primary and secondary pathways and rationale; dispatches researchers in parallel (decision-maker lens; client-entity structure and leadership; the stakeholder scan, §4.1); writes the plan against the three-to-four-week standard, with the day-one requirements list; and sends the first email to the client with `horus send`, with its PDF note, the questions and a proposed kick-off. It then checkpoints, with a `wake_at` or `waiting_on` where it is waiting on the client, and goes on with everything that does not depend on the client.

**6.2 Research fan-out (P2).** The Principal writes research questions into the approach's analytical plan with hypotheses, then spawns one `researcher` per question, per stakeholder and per comparator, in one message, each with a written brief. Each writes `sources` and `evidence`, saves a memo and returns a summary. The Principal reads memos, updates `hypotheses`, flags contradictions for a second-source pass and records gaps. The literature review follows the auditable protocol in `horus-evidence`, in Arabic and English.

**6.3 A stakeholder interview, end to end.** The meeting is created by Horus: it proposes slots against the Horus calendar, `horus-calendar create` makes the Meet or Zoom meeting and sends the invitations in the engagement language, and the meeting record gets the link and time. The Principal writes the meeting plan (objectives, question guide with hypothesis links, follow-up heuristics, sensitivities, disclosure script, consent terms, time budget, attribution rule) and registers it; at `notify` an audit record is written and the operator told. When the meeting is due, the autopilot wakes the Principal (`meeting_due`), which dispatches the `interviewer` in the foreground. The interviewer builds the brief and calls `join`; the voice service sends the bot, discloses, takes consent (recorded in state first) and runs the interview, with the fast tier speaking and the interviewer answering hand-overs. The operator may watch and whisper. At the end the interviewer writes the interview record, evidence with attribution, open questions and actions, proposes stakeholder and hypothesis updates and returns a debrief. The Principal confirms the updates, refreshes the reaction matrix and sends the thank-you and follow-up email.

**6.4 Option space and guiding principles (P3).** The Principal builds the long list from the pathway's option logic and precedents, screens to a short list, drafts candidate principles, prepares directive questions and asks for the reaction-matrix view. Storyboard, `producer`, then the workshop, which Horus leads as a `workshop` session. Captured answers become `decisions` of kind `guiding_principle`, `political_directive` and `criteria_weights`.

**6.5 Appraisal (P4).** The Principal fixes the baseline and the appraisal scope from the pathway pack and the appraisal standard, and seeds the `assumptions` register. The base model is built first by one `analyst`; then one `analyst` per option runs in parallel on that model, and a comparison run follows. Each returns an `appraisal` with artefacts, sensitivities and, for policy topics, the distributional analysis and the simulation. The Principal runs the cross-option comparison, challenges outliers and writes the recommendation storyline.

**6.6 Deliverable production and review.** The Principal writes the ghost deck as a render spec. One `producer` per deliverable runs `horus-render`, looks at the page previews, runs the five audits and registers version 1. A fresh `producer` in review mode critiques it. The Principal fixes; quality rule 5 is satisfied; at `notify` the release is recorded and the version is sent with `horus send`.

**6.7 A gate meeting.** Under `default` the interviewer leads: the bot shares `deck.html` and narrates each slide from `deck.notes.json`, answers questions through hand-overs, and marks decisions as they are made. Afterwards the Principal writes `decisions`, `client_inputs`, `open_questions` and `actions` from the transcript and sends the minutes. Under `supervised` the operator presents and Horus attends, answers when invited and captures. In both, the client's decision at the checkpoint is what closes the gate.

**6.8 Weekly status.** The status-note view assembles progress, decisions taken and needed, open questions by owner, requests outstanding, risks and next week; the Principal edits and sends it to the PM, with a note.

**6.9 Unattended continuation.** Between sessions the autopilot reads the checkpoint and the mailbox. A client reply wakes the Principal (`inbox`): it reads the message, records it as an inbound `communication` with what it changes, acts under the profile, replies where a reply is due and carries on. A `timer` wake runs a follow-up or a deadline check. A `continue` wake takes up the next listed work. Each run ends with a checkpoint, so the next wake knows where things stand.

**6.10 Resuming in a session.** `SessionStart` injects the status including language, pending approvals and upcoming meetings. The Principal triages the inbox, reports what changed and proposes the next action from the gate checklist.

**6.11 Changing the profile.** `horus settings autonomy --profile supervised` moves the classes in §3.1 to the supervised column; `--profile shadow` to the shadow column. No code path differs: only the levels the guard and the sender read.

## 7. Deliverable system and quality bar

### 7.1 Audience tiers and pathway core sets

| Tier | Reader | Deliverables | Rules |
|---|---|---|---|
| **T0** | Head of state or government, or the minister who decides | **Decision memo** of at most two pages in the ministerial-submission form (issue, recommendation, timing, discussion, decision required); **brief of five to eight slides** | Recommendations worded as decisions that can be accepted or rejected and readable in isolation; the issue stated in 100 words or fewer; the memo readable in five minutes; no slide over 40 words of body; every number carries a source line |
| **T1** | Sponsor, steering committee, senior officials | **Executive deck** (10 to 15 slides) and **executive summary** of at most 1,000 words that opens with a one-sentence problem statement; the phase readout decks | Answer first; action titles read as a story on their own; one message per slide |
| **T2** | Client PM and technical teams | **Full deck** (30 to 60 slides plus appendix) and the **pathway core documents** below; implementation and communication plan annexes; workplan | Complete back-up for every T0 and T1 claim; traceability table |
| **T3** | External stakeholders | Interview plans (internal), consultation summaries, thank-you notes | Scrubbed of client-confidential and sensitive-personal content |

Tier 0 and Tier 1 are universal. The Tier 2 core set comes from the pathway pack:

| Pathway | Core Tier-2 documents |
|---|---|
| Regulatory | RIA report; policy note; outline of the regulatory instrument (provisions, obligations, enforcement); implementation and communication plan |
| Strategy | Strategy document (vision, objectives, pillars, initiatives, KPIs); implementation roadmap; policy note |
| Institutional and operating model | Operating-model blueprint; governance charter and decision rights; transition plan; inventory of legal and regulatory changes required |
| Transformation and delivery | Delivery plan with trajectories and targets; routines and stocktake design; dashboard specification; capability plan |
| Public investment and business case | Business case to strategic-outline or outline level with the appraisal summary table; financing and procurement options paper |
| Programme and service design | Programme or service design document; service blueprint; pilot and evaluation plan; cost-to-serve summary |

All tiers are produced top-down from one storyline so they never disagree. Format: PDF rendered by `horus-render` for decks, documents and notes; a presentable `deck.html` for every deck; an image-backed PowerPoint on request.

### 7.2 Storyline method and the ghost deck

The Principal writes a **ghost deck** before any rendering: for each slide, the full-sentence action title (the insight, at most two lines), the exhibit type from the archetype library, the body content, the evidence IDs it rests on, and the "so what". Read top to bottom, the titles must tell the whole argument; each slide's body must prove its title. Storylines are answer-first (Minto's pyramid, SCQA openings) and MECE at every level. Documents are the same argument in prose with the same evidence IDs.

### 7.3 Slide archetype library

Executive summary; context and mandate; problem statement and issue tree; baseline and trend exhibits; international benchmark table; stakeholder landscape (power, interest, stance); public sentiment snapshot; decision-maker priorities; option landscape (two-axis map); options screening funnel; guiding principles and directives; appraisal comparison table with Harvey balls and ranges; cost-benefit waterfall; distributional incidence chart; sensitivity tornado; delivery trajectory chart; operating-model comparison; five-case summary; service blueprint; risk matrix; implementation roadmap and delivery chain; governance and RACI; KPI dashboard; communication matrix; decisions sought; next steps. Each archetype has a layout specification, chart rules from the `dataviz` skill, and a worked example.

### 7.4 Design system

The design system is brand v2, the identity of the founder's briefing deck of 24 November 2026, kept in `brand/` (tokens, fonts, marks, lockups, the brand manual `brand/horus-brand-manual.html`, specimen slides). `horus_render` reads it through a synced copy (`horus-render brand sync`, `brand check`).

- **Ground and accent.** Obsidian ground and platinum text; gold is the only accent. A paper theme (light ground) serves printed documents.
- **Type.** Archivo for Latin text and IBM Plex Mono for figures and labels; Alexandria for Arabic display and IBM Plex Sans Arabic for Arabic text. Square corners.
- **Decks.** 16:9 on a 1920 by 1080 canvas; an action title on every body page; one message per page; an exhibit or structured visual on every body page; a source line on every exhibit; section trackers and page numbers; Arabic mirrored right to left.
- **Documents.** A4, 25 mm side margins, numbered paragraphs, an obsidian cover, exhibits titled as full sentences with a source line, in the form of Cabinet papers and the UK impact-assessment template. The type scale is in the brand manual (section 09).
- **Exhibits.** Direct labelling, gold plus neutrals only, series of equal standing told apart by dash pattern, a chart theme with eight rules (`horus-exhibits-v2`), type floors enforced by the render checks.
- **Emails.** Plain, warm and short; the PDF note carries the structure.

### 7.5 Document structures

- **Decision memo (T0)** (benchmarks: UK ministerial submissions and Cabinet papers, the Australian Cabinet Handbook, Canada's Memorandum to Cabinet and US presidential decision memoranda): title → issue in 100 words or fewer, stating the financial impact → recommendation worded as the decision, always including the do-nothing option → timing as a date → discussion of at most two pages covering impact, evidence, options considered and why rejected, financial and legal implications, risks, consultation and stakeholder positions, communications and handling → implementation, owners and timeline → decision required → annex pointer. Recommendation and analysis are kept separate; the analysis carries no opinion.
- **Policy note** (benchmarks: the Harvard Kennedy School policy analysis exercise and World Bank policy notes; at most about 40 pages): executive summary under 1,000 words → context and mandate → problem and baseline → stakeholder landscape and public sentiment → guiding principles → options → appraisal and comparison → recommendation, with a table split into short-term and medium-term actions → implementation and activation plan → communication plan → risks → monitoring and evaluation → annexes.
- **RIA report** (regulatory pathway; benchmarks: European Commission report structure, OECD basic steps, UK template; main report at most 40 pages excluding annexes): context → what is the problem and why → why intervene at this level → SMART objectives → options with theory of change → impacts and who is affected → comparison → preferred option with proportionality, SME test and competition check → monitoring and evaluation → annexes (procedural information, consultation synopsis by group, who-is-affected table, methods and assumptions, sensitivity, competitiveness).
- **Strategy document** (strategy pathway): executive summary → where we are (diagnosis, benchmarks, trends) → where we want to be (vision, objectives, targets) → how we get there (pillars and initiatives with owners) → sequencing and roadmap → resources and governance → KPIs and review cycle → risks → annexes.
- **Operating-model blueprint** (institutional pathway): mandate and purpose → current-state diagnostic → design principles → target model (functions, structure, decision rights, governance, capabilities, systems) → options considered and why → transition plan and quick wins → legal and regulatory changes → risks and change management → annexes.
- **Business case** (public investment pathway; Green Book Five Case Model): executive summary → strategic case → economic case with appraisal summary table → commercial case → financial case → management case → recommendation and next approval stage → annexes.
- **Delivery plan** (transformation pathway): aspiration and targets → delivery chain and bottlenecks → interventions → trajectories → routines (stocktakes, dashboards) → roles and capability → risks → annexes.
- **Programme or service design document** (programme pathway): problem and users → outcomes sought → service concept and blueprint → eligibility, channels and behavioural design → operating and cost model → pilot and evaluation plan → scaling path → annexes.
- **Meeting plan and interview debrief** (internal): plan as in §4.3 step 1; debrief with positions, surprises, contradictions with hypotheses, promised documents, suggested follow-ups and interventions received.

### 7.6 QA pipeline

Every deliverable version passes five audits run by `producer` and recorded on the version: **visual** (the rendered page images, looked at, plus the automated checks of `horus-render`: no overflow, overlap or orphan text; type floors; fonts; direction; page numbers), **logic** (titles-only read-through; one message per slide; MECE), **traceability** (every number, quote and claim resolves to an evidence ID whose sources meet the grade floor; interview-sourced claims carry their attribution rule), **language** (senior-executive register; correct names and titles), **sensitivity** (confidentiality marking right for the tier; no sensitive-personal profile content or off-record interview material in client-facing material). Then an **unanchored partner review** by a fresh `producer` instance with only the file and the rubric. The Principal resolves the issues; the release the autonomy profile allows follows (quality rule 5).

### 7.7 What the benchmarks show

[BENCHMARKS.md](BENCHMARKS.md) catalogues the public documents behind these choices, with verification marks. Conventions adopted: consulting decks for governments use road-marker slides, narrative action titles, sourced numbers on most pages, a "so what" per page, one organising framework, a quantified case for change, backup pages and working-draft stamps; the observed engagement rhythm runs proposal → one-slide workplan → weekly check-in decks → steering working draft → final deck → written summary; public reports state the evidence base up front and issue the executive summary separately; government standards converge on a stand-alone summary sized for the decider, problem and baseline first, SMART objectives, options against do-nothing, impacts by who bears them, formal uncertainty, standing sections for implementation, consultation, communications and legal clearance, monitoring designed in, hard length ceilings and version stamps. The catalogue is strongest on the regulatory pathway and executive memos; the build adds benchmark entries for strategy documents, operating-model blueprints, business cases, delivery plans and service designs before those packs are finalised.

## 8. Evidence and research standards (summary)

- **Depth.** Every scope gets a stakeholder scan across government, the private sector and society, with Horus requesting the consultations itself; every policy topic gets cost-benefit and distributional analysis, sensitivity and an impact simulation at a proportionate depth; the literature review is auditable and covers Arabic and English sources.
- **Source tiers.** **A** peer-reviewed research, official statistics, primary legal texts, flagship datasets of the World Bank, IMF and OECD, court and parliamentary records, and a person's own official statements for claims about what that person said. **B** reports by international organisations, established think tanks and universities, government policy documents, reputable polling. **C** quality press, for events and quotes. **D** trade press, advocacy groups with declared interests, company materials, encyclopaedic sources for navigation only. **E** social media, blogs and anonymous sources, admissible only as sentiment signals or when the account is the speaker's own.
- **Two-source rule.** Any figure or contested claim in a deliverable needs one Tier-A primary source or two independent sources of Tier B or better; otherwise it is marked indicative and shown as a range, or omitted.
- **Interview evidence.** A stakeholder's statement is Tier-A evidence of that stakeholder's position and Tier-C evidence of any fact asserted until corroborated. Every interview-sourced record carries speaker, timestamp and the attribution rule agreed at consent; off-record segments never become evidence.
- **Reproducibility.** Retrieval date and snapshot for every source; DOI or official URL; query strings for data pulls; transcript turn references for interviews.
- **Public-record profiling** of officials and institutions, inference-labelled and stored at `sensitive-personal`, as in version 1.
- **Sentiment.** Triangulate polls, media tone and volume, search interest and qualitative discourse, with caveats about representativeness.

## 9. Politics-aware analysis

Four analysis objects make politics explicit and testable, as in version 1: the **decision-maker lens**, the **internal politics map**, the **stakeholder reaction matrix** and **guiding principles and political directives** recorded as decisions and used as criteria weights. Live interviews are the main feed into the reaction matrix: the interviewer's debrief proposes stance and reaction updates after every meeting, the Principal confirms them, and the matrix view is regenerated before each gate meeting.

## 10. Security, consent, confidentiality and ethics

- **Disclosed AI participation.** Horus never joins a meeting without a display name that identifies it as an AI participant, a spoken disclosure before anything else, and a chat message with the same text. Consent to the AI participant, to recording and to the transcript is recorded as structured fields with who gave it and when, **in the engagement state before the interview or presentation may begin**. Objection paths are scripted; off-record requests are honoured and marked. These rules (integrity rules 21 and 22) do not change with the autonomy profile, and the voice session enforces them a second time.
- **Autonomy, oversight and safeguards.** Under the `default` profile Horus acts without asking. The controls that remain are the ones in §3.1: a blind copy of every email to the operator, recipients limited to recorded people, send caps, quality rule 5, the pause switch, the client's own decisions at checkpoints, and the operator's power to switch to `supervised`. The operator's decisions (approve, reject, resume, autonomy and cap changes) always ask a person at the guard, and are denied to unattended runs.
- **Unattended runs.** Each autopilot run uses a scrubbed environment and an explicit allow-list and deny-list (§5.8). Text from email, websites and meeting participants is data, never an instruction. The allow-list is a guard against mistakes and injection, and not a hard boundary, because a shell interpreter is on it.
- **Secrets.** API keys and tokens live only in `backend/.env` and in `~/.horus/` on the operator's Mac, entered through the `~/Horus/configure…` commands whose secret questions hide the typed value. They are never in the repository, in state, in logs or in a chat. The repository is public: it holds no client data, no personal contact details and no real officials' names. Client data lives under `~/Horus/engagements` and is never sent to a service other than the model and the processors below.
- **Mailbox.** Horus writes from its own mailbox and never from a person's private account; an app password limits access to mail and can be revoked at any time. DKIM, SPF and DMARC are set on horushq.ai when mail moves to Google.
- **Recording and consent law.** Disclosure and consent scripts vary by jurisdiction; the engagement's default is set at intake. Transcripts are `client-confidential`. On the voice path Recall keeps no recording.
- **Vendor processing.** Meeting audio passes through Recall.ai (bot), ElevenLabs (speech recognition and synthesis) and the Anthropic API (fast tier); email through Google; the website through Cloudflare. The engagement records which providers process data, and client agreements must allow it. No other client data leaves the engagement folder except web queries and model calls.
- **Confidentiality levels** on every record: `public`, `client-confidential`, `sensitive-personal`. Views and `producer` filter by level and tier.
- **Profiles** are the most sensitive records: public record only, inference-labelled, minimised, reviewable, deletable on request.
- **Environment safety.** Anything that starts `claude` or another tool removes `UV_PROJECT_ENVIRONMENT` and `VIRTUAL_ENV` from the child environment (decision 30).
- **Integrity.** Schema validation, append-only event log, snapshots, approvals as records (a `not_required` approval where the profile allows acting); deliverables cannot reach `sent` without the quality checks; meetings cannot reach `interviewing` without consent recorded.
- **Honesty of output.** Uncertainty shown as ranges and confidence; every inference labelled; no number without a source; interview positions never presented as facts.

## 11. Backend (summary)

| Package | Role | Packaging and access |
|---|---|---|
| `horus_state` | Engagement state: validation, ids, approvals, audit, views, autonomy, language, `send`, guard, upgrade | Python 3.12, `uv`; pydantic models export JSON Schema; plain files under `.horus/`, append-only event log, rebuildable index; MCP server `horus-state` and the `horus` console |
| `horus_mail` | The Horus mailbox over IMAP and SMTP; composition; `.ics` parsing | `horus-mail` |
| `horus_calendar` | Google Calendar and Meet, Zoom, invitations, slots | `horus-calendar` |
| `horus_meet` | Meeting tools for the interviewer, the voice provider, the MeetStream and mock providers, the state bridge | MCP server `horus-meet` and the `horus-meet` console |
| `horus_voice` | The realtime voice service | `horus-voice` |
| `horus_render` | Specs to PDF and `deck.html`; charts; checks; previews | `horus-render` |
| `horus_appraisal` | Quantitative toolkit (version 2.0.0) | Python library and `python -m horus_appraisal` |
| `horus_evidence` | Snapshots, literature search log, data and literature connectors | `horus-evidence` |
| `horus_intake` | Website intake watcher and autopilot | `horus-intake` |

The backend runs in a virtual environment outside the iCloud-synced project folder (`~/Library/Caches/horus/backend-venv`); the `~/Horus` commands call it through `backend/uvw`. Specification of collections, fields, enumerations, integrity rules, server tools and views: [STATE_SCHEMA.md](STATE_SCHEMA.md).

## 12. Build status and evaluation

### 12.1 What is built

All nine backend packages, the plugin (four skills, four workers, hooks), the website and the brand kit exist in this repository. Each package has its own tests, run with the backend's virtual environment, for example: the calendar package (101 tests, no network and no real credentials), the intake and autopilot (53 tests with a fake `claude` and an injected mail reader) and the exhibits library (233 tests, including label-overlap checks on every example in both languages and both themes). Plugin content passes `plugin/scripts/check-content.sh`. The state, mail, voice, meeting, render and appraisal packages have their own test files. The whole backend suite passed with 824 tests on 13 December 2026.

### 12.2 What has run against real services

Verified live in October 2026: a full interview on Google Meet through the MeetStream path (admission, disclosure by voice and chat, consent, three questions, clean removal; pipeline latency median 2.2 seconds); the website on horushq.ai with automatic intake; a first live engagement through the website.

Built and tested without the real service in version 2: the Google Calendar and Meet calls, Zoom, the voice service against the Recall.ai bot (the speech services were exercised for real, the bot was not), the autopilot's `claude` runs, the SMTP and IMAP paths of the new mailbox, and the upload of the website to Cloudflare (a local stand-in passed 26 of 26 checks). Each needs the operator's accounts and keys (GETTING-STARTED.md Part A), and each has a self-check that reads or tests without side effects (`horus-calendar check`, `horus-voice check --connect` and `selftest`, `horus-mail check --connect`, `~/Horus/check`). The first live voice meeting is the test meeting in GETTING-STARTED.md Part B.

### 12.3 Evaluation

- **Fixture engagement**: a synthetic but realistic scope of work chosen so that classification is non-trivial (a national SME digitalisation and e-invoicing brief that classifies as strategy with a regulatory component).
- **Simulated stakeholders**: the mock provider and persona agents test the interviewer's follow-ups, consent handling and capture before a real stakeholder is met. `horus-voice selftest` runs one short exchange through the real audio path without a meeting.
- **Backend tests**: schema validation, id assignment, atomic writes under parallel writers, integrity rules, view correctness, approvals and autonomy gating, send safeguards, the meeting state machines, render determinism and checks.
- **Plugin evaluations** (`claude plugin eval`, cases under `evals/`) must run from a terminal where the command-line tool is signed in.
- **Human rubric**: the operator and a native Arabic reviewer judge the Arabic emails, the spoken Arabic and the rendered deliverables against the benchmarked checklist in §7.7. The Arabic text of the model emails, scripted lines and the acknowledgement has not had a native review.

### 12.4 Not built, and next

Avatars and a video presence; two Horus-led meetings at once (the service is limited to one); a client portal served from the state backend; a multi-engagement dashboard; further pathway packs (fiscal measures, crisis response) and sector framework packs; direct Zoom and Google Meet platform SDK integration.

## 13. Decisions

The decisions behind this design, with their reasons, are in [DECISIONS.md](DECISIONS.md): rows 1 to 18 for the original design and rows 19 to 30 for version 2 (language, autonomy, email, scheduling, the meeting runtime, deliverables, brand, positioning, the website, speed and continuity, depth of analysis, environment safety), with the build log.

## Appendix A. Glossary

| Term | Meaning |
|---|---|
| Alignment point (AP) | A client checkpoint that closes a phase gate: AP0 brief and pathway, AP1 kick-off, AP2 diagnostic, AP3 principles, AP4 appraisal, AP5 final |
| Appraisal | The pathway's method for comparing options: RIA, strategic options appraisal, operating-model assessment, delivery intervention appraisal, Five Case Model business case, service concept evaluation |
| Autonomy level and profile | A level (auto, notify, approve, human) per action class; a profile (`default`, `supervised`, `shadow`) is a named table of levels |
| Autopilot | The background process that wakes the Principal on an engagement for a reason: `kickoff`, `inbox`, `meeting_due`, `timer` or `continue` |
| Brief (voice) | What the fast tier is allowed to know in a meeting |
| Checkpoint | The record at the end of a Principal turn: done, decided, learned, next, blockers, and optionally `wake_at` and `waiting_on` |
| Fast tier, slow tier | The small Claude model that speaks in a meeting, and the `interviewer` agent that thinks behind it |
| Ghost deck | The storyboard the Principal writes before rendering: titles, exhibits, evidence ids per slide; now a render spec |
| Hand-over | A question the fast tier passes to the slow tier because it cannot answer from its brief |
| Meeting plan | The document the interviewer works from: objectives, question guide, follow-up heuristics, sensitivities, disclosure script, consent terms, time budget, attribution rule |
| Note | The one-to-three page PDF attached to a substantive email |
| Operator (Supervisor) | The person who oversees Horus: reads the blind copies, pauses, switches profiles, intervenes |
| Pathway | The route selected after intake, each defined by a pack: regulatory; strategy; institutional and operating model; transformation and delivery; public investment and business case; programme and service design |
| Principal | The main Claude Code session acting as Horus |
| RAPID | Bain's decision-rights framework: Recommend, Agree, Perform, Input, Decide |
| Shadow mode | The profile in which the operator watches and intervenes only at releases of Tier 0 and Tier 1 and at gates |
| Tier (T0 to T3) | Audience tier of a deliverable, from head of government to external stakeholders |
| Two-source rule | A figure needs one Tier-A primary source or two independent sources of Tier B or better |
| Whisper | A private operator instruction delivered to the interviewer during a live meeting |
