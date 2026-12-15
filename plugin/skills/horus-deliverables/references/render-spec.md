# The render spec and horus-render

How to write the spec that the engine turns into a deck, a document or a note, and how to call `horus-render`: commands, outputs, checks and what a failure means.
The spec is the storyboard made machine-readable: one YAML file per deliverable, kept beside it in the engagement folder.

When Horus uses this: whenever a deliverable is drafted, rendered, checked or re-rendered, including the one-page PDF note attached to an email.

## Commands

Run with the Horus Python: `horus-render <command> ...` (written `horus-render` below).

| Command | Does |
|---|---|
| `horus-render deck spec.yaml --out DIR [--pptx]` | Renders a deck: `deck.pdf`, `deck.html`, `deck.notes.json`, `deck.outline.json`, page images, `report.json`; `--pptx` adds an image-backed `deck.pptx` |
| `horus-render doc spec.yaml --out DIR` | Renders an A4 document: `document.pdf`, page images, `report.json` |
| `horus-render note spec.yaml --out DIR` | Renders an A4 note: `note.pdf`, page images, `report.json` |
| `horus-render check spec.yaml [--previews DIR] [--static] [--titles]` | Runs every check and writes no deliverable; `--static` checks the spec only, without Chrome; `--titles` prints the titles alone, in order |
| `horus-render preview file.pdf --out DIR` | Writes a PNG of every page of any PDF, and contact sheets |
| `horus-render brand check` and `brand sync` | Compares the engine's copy of the brand kit with `brand/`, and refreshes it |
| `horus-render types`, `horus-render examples` | Lists slide types, document blocks and exhibit types; lists the example specs |

Render flags: `--lang` and `--theme` override the spec, `--name` sets the file name, `--json` prints the report as JSON, `--keep-html` keeps the HTML source (of a document or note, or of a deck that failed).

Exit status: 0 rendered and every check passed; 1 a check failed; 2 the spec is not valid (the message names the slide and the field, and suggests the closest name when one is mistyped); 3 Chrome is missing or did not answer. `HORUS_CHROME` points the engine at a Chrome binary when it is not in the usual place.

## What a failure means

The engine fails loudly. When a check fails it writes `<name>.FAILED.pdf`, the page images and the report, deletes any earlier file under the deliverable's own name, and exits 1. Nothing is sent or registered from a failed render. The report lists each problem with its slide or page: text that overflows its zone or the page, type below the floor, a title over two lines, a body slide without its exhibit, an exhibit without a source line, a chart too small to read, a character missing from the brand fonts, a face outside the brand embedded in the PDF, the wrong direction for the language, more pages than `max_pages`, and crowded slides against their word budget.

A passed render is not a finished deliverable: open every page image in `preview/` and look at it (the visual audit in `references/qa-audits.md`).

## The deck spec

```yaml
kind: deck
lang: ar                     # ar (default) or en
theme: obsidian              # obsidian (default) or paper
numerals: latn               # latn (default) or arab
meta:
  title: "الفاتورة الإلكترونية للمنشآت الصغيرة: إلزام متدرّج تسنده أداة مجانية"
  subtitle: "نتائج تقييم البدائل والتوصية المرفوعة إلى اللجنة التوجيهية"
  kicker: "عرض نتائج التقييم"
  client: "اللجنة التوجيهية لبرنامج الفاتورة الإلكترونية"   # an institution, never a private person
  place: "القاهرة"
  date: 2026-12-13
  classification: confidential       # public | internal | confidential | restricted | the client's marking
  status: draft_for_discussion       # working_draft | draft_for_discussion | final
  reference: "DEL-014"
  version: "0.3"
  illustrative: false                # true for samples and training: every page says so
storyline:                           # for the logic audit; not rendered
  question: "..."
  governing_thought: "..."
  decisions_sought: ["..."]
slides:
  - type: cover
    notes: "What the presenter says."
  - type: executive_summary
    title: "إلزام متدرّج تسنده أداة مجانية يُدخل تسعًا من كل عشر منشآت صغيرة في المنظومة بحلول 2029"
    rows:
      - {label: "المشكلة", text: "تصدر **18%** فقط من المنشآت الصغيرة فواتير إلكترونية."}
      - {label: "التوصية", text: "البديل الموصى به يحقق أعلى صافي قيمة حالية: **4.1 مليار جنيه**."}
    notes: "..."
  - type: exhibit
    title: "لا تبلغ الفاتورة الإلكترونية خُمس المنشآت الصغيرة ومتناهية الصغر بعد أربع سنوات"
    exhibit:
      type: bar
      title: "المنشآت التي أصدرت فاتورة إلكترونية في 2025، حسب فئة الحجم"
      unit: "% من المنشآت المسجلة"
      categories: ["متناهية الصغر", "صغيرة", "متوسطة", "كبيرة"]
      series: [{name: "2025", values: [16, 23, 71, 96]}]
      highlight: ["متناهية الصغر", "صغيرة"]
      sort: none
      source: "سجل الفاتورة الإلكترونية لدى مصلحة الضرائب، ديسمبر 2025؛ تحليل حورس"
    panel:
      figure: {value: "18%", label: "من المنشآت الصغيرة ومتناهية الصغر"}
      points:
        - {lead: "الفجوة في القاعدة.", text: "742 ألف منشأة، نحو 610 آلاف منها خارج المنظومة."}
    evidence: [EVD-0101, EVD-0102]
    notes: "..."
  - type: decision
    title: "المطلوب من اللجنة اليوم ثلاثة قرارات تفتح الطريق لبدء الموجة الأولى في يوليو 2027"
    decisions: ["اعتماد البديل «ب».", "تكليف الوزارة بإعداد القرار الوزاري خلال 30 يومًا."]
    recommendation: "نوصي بالبديل «ب»."
    next: [{when: "خلال 30 يومًا", what: "مسودة القرار الوزاري"}]
    notes: "..."
  - type: closing
    title: "شكرًا لكم"
```

Slide fields by type are in `references/slide-archetypes.md`. Inline markup in slide text is `**bold**` only (bold words in a title turn gold).

## Exhibits

An exhibit is a mapping with a `type`. Charts take `title`, `unit`, `categories`, `series` (each with `name`, `values` and optional `labels`), `highlight` (a category or series name, a list, or `{category, series}`), `sort` (`none` keeps your order), `source`, `notes`, and the options of their type (for example `base` for a tornado, `axis: true` for a range); `references/exhibits.md` gives every chart type and its rules. A `range` chart takes exactly two series. A `table` takes `columns`, `rows` (lists of cells; a cell may be `{text, rating: 0..4, tone, strong}`), `highlight_row`, `highlight_col`, `total_row`, `source`. An `image` takes `path` (relative to the spec), `alt`, `frame` and numbered `callouts`. In documents and notes, `height` sets a chart's height in pixels of the 160 mm column.

## The document spec

```yaml
kind: doc
doc_type: policy_paper      # policy_paper | options_paper | business_case | report | impact_assessment | strategy
lang: ar
theme: paper
numbered_paragraphs: true   # continuous numbers through the document
section_breaks: true        # every section opens a page
contents: false             # a contents list, drawn only with four sections or more
max_pages: 8                # the render fails above it
meta: {title: "...", subtitle: "...", client: "...", date: 2026-12-13, classification: confidential, status: draft_for_discussion, version: "0.3", reference: "DEL-015"}
summary:
  headline: "The governing thought, as the summary's title"
  blocks:
    - "A paragraph of Markdown (a plain string is a text block)."
    - {type: figures, figures: [{value: "91%", label: "..."}, {value: "4.1 bn", label: "..."}]}
    - {type: callout, kind: decision, title: "...", items: ["...", "..."]}
sections:
  - label: "The problem"          # the tracker above the title: "01 · The problem"
    title: "The section's conclusion as a sentence"
    lead: "One or two sentences under the title."
    blocks:
      - "Text."
      - {type: exhibit, exhibit: {type: bar, title: "...", source: "...", height: 240}}
      - {type: quote, quote: "...", who: "a role, never a private name"}
      - {type: bullets, items: ["...", "..."], numbered: false}
      - {type: subsection, title: "...", blocks: ["..."]}
      - {type: page_break}
annexes: [{label: "Assumptions", title: "...", blocks: ["..."]}]
references: ["Source one (SRC-0022).", "Source two."]
```

Callout kinds: `decision`, `recommendation`, `finding`, `note`, `risk`, `ask`. The summary must make sense read alone. Exhibits are numbered by the engine ("Exhibit n", "Table n").

## The note spec, and the PDF note attached to an email

A note is one to three A4 pages without a cover; one page or two is the norm. The email that carries it stays short and names the note and its length (`references/formats-and-templates.md`).

```yaml
kind: note
lang: en
theme: paper
max_pages: 2
meta:
  kicker: "Decision note"
  title: "We need the committee to approve the phased mandate on 22 December so that the first wave can start in July 2027"
  to: "Members of the steering committee"
  from: "Horus"
  date: 2026-12-13
  classification: confidential
  status: draft_for_discussion
lede: "The answer and the ask in two or three sentences."
figures: [{value: "18%", label: "..."}, {value: "91%", label: "..."}]     # optional, at most four
blocks:                                   # two to five
  - heading: "Why the decision is needed now"
    items: ["A numbered point.", "Another."]
  - heading: "What we recommend"
    text: "Or a paragraph."
exhibit: {type: bar, title: "...", unit: "...", categories: [...], series: [...], source: "..."}   # required
ask:
  title: "What we ask, and by when"
  items:                                  # one to six rows: item, owner, date
    - {what: "**Decision:** approve option B", who: "Steering committee", by: "22 December 2026"}
  if_late: "What moves if the date is missed."
sources: ["...", "..."]
```

The title states the decision needed and its date. The exhibit sits under the lede and the figures, so the first page carries the proof; the points follow, numbered continuously; the ask table and the "what moves if it is late" callout close the note.

## Working rules

- The English twin of an Arabic deck is its own spec, written in English, with the same slides and numbers.
- The shipped examples are the model of a finished spec: `horus-render examples` lists them (Arabic and English decks of 31 slides, an Arabic policy paper, Arabic and English notes).
- Run `horus-render check spec.yaml --static` while writing, a full render when the text is settled, then look at every page.
