# Storyline and the ghost deck

How the Principal builds an answer-first storyline and writes the ghost deck that every rendering follows. Covers the pyramid, SCQA openings, MECE, the logic tests, and the storyboard written as a render spec, with a worked example.

When Horus uses this: before any deliverable is rendered (step 1 of the alignment-point protocol), when restructuring after client feedback, and whenever the logic audit or the partner review questions the argument.

## Answer first: the pyramid

1. **Governing thought.** One sentence that answers the client's question. At AP1 it is the approach, at AP2 the diagnosis, at AP3 the shortlist and principles, at AP4 the preferred option, at AP5 the recommendation. Write it before anything else; if it cannot be written, the work is not ready to be shown.
2. **Key line.** Three to five statements that together make the governing thought true. Inductive key lines give parallel reasons of the same kind (three findings, four benefits). Deductive key lines run situation, complication, therefore. Prefer inductive for decks: each statement stands alone as a slide title.
3. **Supports.** Under each key-line statement sit the slides or paragraphs that prove it, each resting on evidence IDs from the ledger.
4. **Question and answer dialogue.** Every statement raises exactly one question in the reader's mind (why? how? how much?). The level below answers that question and nothing else.
5. **Direction.** Build top-down from the question; verify bottom-up from the evidence. Never render slides first and look for the story afterwards.

## SCQA openings

- **Situation**: what the reader already knows and accepts, taken from `brief.context_summary` and the mandate.
- **Complication**: what changed or is failing, taken from the baseline analysis and the gap it shows.
- **Question**: the question the complication forces, phrased as the decision maker would ask it.
- **Answer**: the governing thought.

Choose the order by audience. Tier 0 is answer-first: the recommendation is the first sentence and the situation and complication are compressed into the issue paragraph. Tier 1 steering decks use the standard order on the executive-summary slide (`executive_summary`). When the audience disputes that there is a problem (a sceptical diagnostic readout), open with the complication and its evidence before the answer.

## MECE

Every grouping in the storyline (issue tree, option long list, pillars, risk categories, stakeholder groups, audiences) is mutually exclusive and collectively exhaustive.

- Overlap test: could any item sit in two buckets? If yes, redraw the buckets.
- Gap test: ask "what else?" against a standard frame from the pathway pack (an instrument typology, the Five Case Model, the delivery chain) rather than against intuition.
- Shape: two to five items per level, parallel grammar, the same level of abstraction, each label meaningful on its own.
- Do not invent a taxonomy where the pathway pack supplies one.

## Horizontal and vertical logic tests

| Test | Procedure | Pass criterion |
|---|---|---|
| Horizontal (titles only) | Extract every action title in order into a list; read it aloud | The list alone states the governing thought and its key line; each title is a complete sentence making one claim; no title restates another; removing any title breaks the argument; adding none is needed; the executive-summary statements and the titles match word for word |
| Vertical (body proves title) | For each slide, compare title, body and exhibit | Every claim and number in the title is shown in the exhibit or body; the highlighted data point is the title's number; nothing on the slide is unrelated to the title; the title would be false if the exhibit showed different data |
| MECE | At each grouping, apply the overlap and gap tests | No overlaps, no gaps, two to five items, parallel form |

Failing patterns: label titles ("Market overview"); description titles ("This chart shows take-up by size class"); two-claim titles joined by "and"; a body that proves a different claim; a "so what" that introduces a claim the slide does not prove; numbers in the title that differ from the exhibit.

## The ghost deck

The ghost deck is the storyboard the Principal writes before anything is rendered, and it is written directly as the render spec (`references/render-spec.md`): one YAML file per deliverable at `deliverables/<DEL>/spec.yaml`, registered as `deliverables.storyboard_path`. There is no separate storyboard to translate. The words in the spec are the words on the page, so the producer renders them as written and the logic audit reads the same file.

Procedure:

1. Write the `storyline` block: the question, the governing thought, the situation and complication, the audience and tier, the meeting, the decisions sought.
2. Draft every action title in order, then read the titles alone (`horus-render check spec.yaml --static --titles` prints them in order and flags a title too long for two lines). This is the horizontal test.
3. Give each slide its type (`references/slide-archetypes.md`) and its exhibit (`references/exhibits.md`): the chart that proves the title, its unit, its highlight on the title's number, its source line. Where the evidence is missing, write the slide anyway with `tag: "GAP"` (or `GAP` in the field itself) and raise a research brief; the engine refuses to render a spec that still contains `GAP`.
4. Write the `evidence` and `draws_on` ids on every body slide, the panel or takeaway (the "so what", at most 25 words), and the speaker notes.
5. Run the vertical test on every slide, and reconcile the tiers: each Tier 0 paragraph maps to a Tier 1 slide, each Tier 1 slide to a Tier 2 section.
6. Run `scripts/storyboard_lint.py spec.yaml --workspace <engagement folder>` (the engine's static checks, plus every cited id against the state), fix what it reports, and brief the producer.

Documents follow the same rule: the document spec is the outline, with the summary and the section titles written first; the note spec is the decision note. The memo, the deck and the report make one argument with one set of evidence ids.

## What the spec must carry

| Storyboard element | Where it goes in the spec |
|---|---|
| Deliverable id, version, date, classification, status | `meta.reference`, `meta.version`, `meta.date`, `meta.classification`, `meta.status` |
| Question, governing thought, SCQA, audience, tier, meeting, decisions sought | `storyline` (kept for the audits, never printed) |
| Language and theme | `lang` (Arabic unless the client chose English), `theme` |
| Section label | `section` on the first slide of the section, carried to the slides after it; `section` slides open each part |
| Action title | `title`; `**bold**` on the one number the title rests on |
| Archetype | `type` |
| Exhibit (type, series, units, highlight, source line) | `exhibit` or `exhibits`, with `unit`, `highlight` and `source` |
| So what | the `panel` of an exhibit slide, or `takeaway` |
| Evidence and analyses | `evidence` (EVD ids) and `draws_on` (ANA, APL, OPT, DEC, ASM ids) |
| Speaker notes | `notes`: what the presenter says in 30 to 60 seconds, the likely question and its answer |

Rules: titles have no terminal full stop; every number in a title, panel or table maps to an EVD id in `evidence` or to an APL or ASM id in `draws_on`; `evidence` holds evidence ids only; body slides never go without them, while the cover, the section dividers, the agenda, the decision and the closing may. The engine writes every slide's ids to `deck.outline.json`, which the traceability audit and `deliverables.evidence_used` read.

## Worked example (illustrative)

Fictional engagement on an e-invoicing mandate for small firms; every figure is invented and must not be reused as data. The cover and three slides of the shipped example `deck-ar.yaml` (31 slides; `horus-render examples`), shortened.

```yaml
kind: deck
lang: ar
meta:
  title: "الفاتورة الإلكترونية للمنشآت الصغيرة: إلزام متدرّج تسنده أداة مجانية"
  kicker: "عرض نتائج التقييم"
  client: "اللجنة التوجيهية لبرنامج الفاتورة الإلكترونية"
  date: 2026-12-13
  classification: confidential
  status: draft_for_discussion
  reference: "DEL-014"
  version: "0.3"
  illustrative: true
storyline:
  question: "أيّ أداة تُدخل المنشآت الصغيرة ومتناهية الصغر في منظومة الفاتورة الإلكترونية بأقل كلفة عليها؟"
  governing_thought: "إلزام متدرّج على ثلاث موجات تسنده أداة مجانية يبلغ هدف 90% في 2029 بأقل كلفة على المنشآت."
  complication: "الانضمام الطوعي للمنشآت الصغيرة توقف عند 18% منذ مطلع 2025."
  tier: T1
  meeting: "MTG-012"
  decisions_sought: ["اعتماد البديل «ب»", "التكليف بإعداد القرار الوزاري", "تخصيص ميزانية 2027"]
slides:
  - type: cover
    notes: "نعرض نتائج تقييم ثلاثة بدائل، وننتهي بثلاثة قرارات مطلوبة من اللجنة."
  - type: exhibit
    section: "المشكلة"
    title: "بعد أربع سنوات، لا تبلغ الفاتورة الإلكترونية **خُمس** المنشآت الصغيرة ومتناهية الصغر"
    exhibit:
      type: bar
      title: "المنشآت التي أصدرت فاتورة إلكترونية في 2025، حسب فئة الحجم"
      unit: "% من المنشآت المسجلة"
      categories: ["متناهية الصغر", "صغيرة", "متوسطة", "كبيرة"]
      series: [{name: "2025", values: [16, 23, 71, 96]}]
      highlight: ["متناهية الصغر", "صغيرة"]
      sort: none
      source: "سجل الفاتورة الإلكترونية، مصلحة الضرائب، 2025 (SRC-0022)؛ تحليل حورس"
    panel:
      figure: {value: "18%", label: "من المنشآت الصغيرة ومتناهية الصغر"}
      points:
        - {lead: "الفجوة في القاعدة.", text: "نحو 610 آلاف منشأة من 742 ألفًا خارج المنظومة."}
        - {lead: "النظام يعمل.", text: "تغطية كبار الممولين 96%، فالعائق كلفة الانضمام لا التقنية."}
    evidence: [EVD-0047, EVD-0052]
    draws_on: [ANA-007]
    notes: "النسبة ثابتة منذ ثلاث سنوات. السؤال المتوقع: هل ترتفع؟ الجواب: لا، بحسب السجل (EVD-0052)."
  - type: options_matrix
    section: "البدائل"
    title: "أمام المعايير الخمسة المتفق عليها، البديل «ب» هو الوحيد الذي لا يخفق في أيٍّ منها"
    options:
      - {name: "الانضمام الطوعي", text: "استمرار الوضع القائم", baseline: true}
      - {key: "أ", name: "إلزام فوري شامل"}
      - {key: "ب", name: "إلزام متدرّج مع أداة مجانية", recommended: true}
      - {key: "ج", name: "حوافز دون إلزام"}
    criteria:
      - name: "الشمول المتحقق في 2029"
        weight: "30%"
        cells: [{rating: 1, text: "31%"}, {rating: 3, text: "88%"}, {rating: 4, text: "91%"}, {rating: 2, text: "52%"}]
      - name: "الكلفة على المنشآت"
        weight: "25%"
        cells: [{rating: 4, text: "لا كلفة جديدة"}, {rating: 1, text: "6.8 مليار"}, {rating: 3, text: "3.9 مليار"}, {rating: 4, text: "1.2 مليار"}]
    verdict: ["لا يبلغ الهدف", "يبلغه بكلفة أعلى", "الموصى به", "لا يبلغ الهدف"]
    source: "تقييم حورس وفق المعايير التي اعتمدتها اللجنة (APL-004 إلى APL-007)"
    evidence: [EVD-0047, EVD-0063, EVD-0071]
    draws_on: [APL-004, APL-005, APL-006, APL-007, ANA-014]
    notes: "اقرأ الجدول صفًّا صفًّا. السؤال المتوقع: لماذا لا «ج» وهو الأرخص؟ الجواب: لا يبلغ الهدف."
  - type: decision
    section: "القرارات"
    title: "المطلوب من اللجنة اليوم ثلاثة قرارات تفتح الطريق لبدء الموجة الأولى في يوليو 2027"
    decisions:
      - "اعتماد البديل «ب»: إلزام متدرّج على ثلاث موجات مع أداة مجانية ودعم ميداني."
      - "تكليف الوزارة بإعداد القرار الوزاري ولائحته التنفيذية خلال 30 يومًا."
      - "تخصيص 310 ملايين جنيه في موازنة 2027 للمنصة والأداة والدعم."
    recommendation: "نوصي بالبديل «ب»: يبلغ هدف 90% بأقل كلفة على المنشآت."
    next:
      - {when: "خلال 30 يومًا", what: "مسودة القرار الوزاري واللائحة"}
      - {when: "يوليو 2027", what: "بدء الموجة الأولى"}
    draws_on: [DEC-021, DEC-022]
    notes: "اقرأ كل قرار واطلب الموافقة عليه منفردًا، ثم سجّل النتيجة على MTG-012."
```

Read the titles alone: the gap, the only option that passes every criterion, the three decisions. Each would be false if its exhibit showed other data, and each panel says why the number matters for the decision.

Source: Barbara Minto, The Pyramid Principle: Logic in Writing and Thinking (Minto International; third edition, Pearson, 2009). MECE and the ghost deck are McKinsey working practice with no single canonical document; the deck conventions observed in BENCHMARKS.md A3 are the public evidence for them.
