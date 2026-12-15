---
name: horus-deliverables
description: How Horus decks, documents and notes look and read, to the McKinsey, BCG and Bain standard: audience tiers, the answer-first storyline written as a render spec, slide types and exhibits, the brand design system, rendering with horus-render, document structures, the QA audits and the partner review.
---

# Horus deliverables standard

One storyline drives every tier. Tier 0 is for the head of government or the deciding minister: a two-page decision memo and a brief of five to eight slides, one decision asked. Tier 1 is for the sponsor and the steering committee: an executive deck of 10 to 15 slides and an executive summary under 1,000 words. Tier 2 is for the project manager and the technical teams: the full deck and the pathway's core documents. Tier 3 is for external stakeholders, scrubbed of client-confidential and sensitive-personal content.

## The rule behind every page

The founder rejected the last kick-off deck as "just text on slides". A senior official decides from evidence he can see: a chart, a table, a matrix or a map makes the claim checkable in seconds, while a page of sentences hands the analysis back to the reader. So every body slide argues with an exhibit, every page is rendered by the engine in the Horus brand, and every page is looked at before anyone else sees it.

## Division of labour

- The **Principal** writes the storyboard as the render spec (`references/storyline-and-ghost-deck.md`, `references/render-spec.md`): every action title, exhibit, panel, evidence id and speaker note. The argument is settled before anything is rendered; `scripts/storyboard_lint.py` checks the spec against the engagement state.
- The **producer** renders the spec with `horus-render` (deck, doc or note), opens every page image, fixes what the checks and the eye find and renders again until every page holds, runs the five audits (`references/qa-audits.md`) and registers the version. A fresh producer in review mode applies the partner-review rubric to the PDF and its page images.
- The Principal fixes the storyline or orders a re-render, then releases the version with `release_version`, which enforces QA and review. In the default profile a release is at `notify`: `request_approval` writes the audit record, and nothing waits for the operator. Rendering and exporting the PDF never need anyone's consent.

## Files

- `references/storyline-and-ghost-deck.md`: pyramid, SCQA, MECE, horizontal and vertical logic, the storyboard written as a render spec, with a worked example.
- `references/render-spec.md`: the `horus-render` commands, outputs and exit codes; the deck, document and note specs with complete examples; the PDF note attached to an email.
- `references/slide-archetypes.md`: the 23 slide types with their fields and word budgets, how to choose one, the older archetype names mapped to them, tier limits.
- `references/exhibits.md`: which chart proves which claim, the chart spec for every type, the exhibit rules and the Arabic rules.
- `references/design-system.md`: brand v2 for deliverables: themes, palette, typefaces, the slide frame, the A4 page, Arabic and right to left, stamps and marks.
- `references/document-structures.md`: decision memo, executive summary, policy note and short policy paper, RIA report, strategy document, operating-model blueprint, business case, delivery plan, service design document, debrief and the phase decks, with how each renders.
- `references/qa-audits.md`: the five audits, including the visual audit of every page image, and the partner review with severities.
- `references/formats-and-templates.md`: the email writing guide (four model emails in Arabic and English, the PDF note rule) and the meeting plan, pre-read, minutes, thank-you, weekly status and requirements list.
- `references/benchmarks-digest.md`: what the public benchmarks show, as rules.
- `assets/chart-theme.json`: the chart colours and type, generated from the brand tokens; `assets/README.md` says where the look comes from.
- `scripts/storyboard_lint.py`: the engine's static checks on a spec, plus every cited id against the state. Run with `horus-render lint <spec.yaml> --workspace <engagement folder>`.

## Hard rules

- An exhibit on every body slide and in every document section; never a body page of text alone.
- Every number has an evidence or analysis id and a source line. Titles are full sentences of at most two lines that tell the story read alone. One message per slide.
- Only the engine renders: no hand-made slides, no Word or PowerPoint templates. A render that fails its checks (exit 1, a `FAILED.pdf`) is never sent or registered, and every page image is looked at before the audits.
- Arabic by default, in formal Modern Standard Arabic; English only when the client chose it. The recommended option is «البديل الموصى به», the reference case «الوضع المرجعي»; «خط الأساس» is only the measured starting value of an indicator.
- Status stamp on every page: working draft until QA passes, draft for discussion when released for a meeting, final when the client approves. Training and sample content is marked illustrative on every page.
- Nothing from `profiles` or from off-record interview spans in any client-facing material. Horus recommends; the client decides.
