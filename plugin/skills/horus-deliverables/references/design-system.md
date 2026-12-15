# Design system (brand v2)

How a Horus deliverable looks: two themes, one metal, four typefaces, the slide frame, the A4 page, Arabic typography and the floors no page may break.
The engine (`horus-render`) applies all of it; this file is what the Principal and the producer check the pages against.

When Horus uses this: when writing a storyboard (to know what a page can hold), when the producer looks at the rendered pages, and in the visual audit.

## Where the system lives

- The brand kit in `brand/` is the source: `brand/assets/tokens.css` (colours, type, themes), the fonts, the mark, the lockups and the dial. The brand manual (`brand/horus-brand-manual.html`) shows every rule with examples; section 09 defines the A4 page.
- The engine keeps a copy of the kit. `horus-render brand check` says whether the copy matches `brand/`; `horus-render brand sync` refreshes it. A render with a stale copy is a defect.
- Charts take their colours and type from the chart theme (`assets/chart-theme.json`, owned by the exhibits library); never restyle a chart by hand.
- Nothing is drawn outside the engine. No hand-made slides in PowerPoint, no Word templates, no screenshots of a chart pasted onto a page.

## Themes

| Theme | Used for | Ground | Titles | Body | Accent |
|---|---|---|---|---|---|
| Obsidian (default) | Decks, document covers, the website | Obsidian #08090B, panels basalt #111317 | White #F1F2F4 | #D3D6DB | Gold #D4AE5A |
| Paper | A4 documents and notes, anything printed in volume | White, panels #F5F4F0 | Ink #08090B | Ink 2 #2A2E35 | Deep gold #8A6A1F |

- Gold is the one metal. It marks the single thing the reader must see: the highlighted bar, the recommended option, the key figure, the page number. Two golds on one exhibit means two messages; cut one.
- On paper, gold text and thin gold lines use deep gold; bright gold appears only as a fill, because it fails contrast as text on white.
- Green and red (`positive`, `negative`) are for sign and status inside exhibits only: gain and loss, on track and at risk. Never decoration, never a theme colour.
- Corners are square. Hairlines are 1 px. No gradients, shadows, glows, photographs of people, clip art or icons used as decoration.

## Typefaces

| Face | Role |
|---|---|
| Archivo | Latin titles, text and numbers; at 125% width for big figures and the wordmark |
| Alexandria | Arabic titles and display figures |
| IBM Plex Sans Arabic | Arabic text, labels and tables |
| IBM Plex Mono | Latin labels: eyebrows, stamps, units, sources, footers (capitals, tracked 0.2 to 0.3 em) |

Arabic is never letter-spaced and never set in capitals; Arabic labels use Plex Sans Arabic in place of the mono. Latin words inside Arabic text keep Archivo. Digits are Latin by default (`numerals: latn`); `numerals: arab` sets Arabic-Indic digits throughout, including charts.

## The slide frame

The canvas is 1920 by 1080 px (16:9), printed as 1440 by 810 pt.

| Zone | Position | Content |
|---|---|---|
| Eyebrow | Top 56 px, start side | Section number and name in gold mono (Arabic: Plex Sans Arabic) |
| Top end | Top 50 px, end side | Section tracker squares, the illustrative badge when it applies, the status stamp |
| Action title | From 104 px (Arabic 106 px), at most two lines | 56 px Archivo bold (Arabic 50 px Alexandria bold) |
| Content zone | 296 px to 96 px from the bottom, 86 px side margins | The exhibit and its panel, or the structured visual of the slide type |
| Footer | Bottom 34 px | Lockup, the source line, the classification, the page number in gold |

- Body text on slides is 24 to 29 px, labels 18 to 22 px; nothing below 16 px, chart text not below 15 px.
- The highlighted words of a title (`**bold**`) turn gold: use it for the one number the title rests on, at most once.
- The cover and the section dividers carry the dial (the instrument ring with the mark at its centre); the closing page repeats the cover. Body slides carry only the small lockup in the footer.
- The illustrative badge and the footer note appear on every page of sample and training content (`meta.illustrative: true`).

## The A4 page

Documents and notes are paginated by the engine into A4 sheets (brand manual section 09).

- Margins 25 mm each side; text column 160 mm. Running header 11 mm from the top: the status line in the accent at the start, the classification at the end, a hairline below. Footer 10 mm from the bottom: the lockup, the illustrative mark when it applies, "Page x of y".
- Type scale in points: document title 20 (Arabic 18), section heading 14, subheading 11 semibold, body 10.5 on 1.5 (Arabic 11 on 1.85), lead paragraph 10.6 in the title colour, tables 9 (Arabic 9.6), exhibit title 10 bold, sources 8 mono (Arabic 9). Nothing below 8 pt.
- Paragraphs are numbered continuously through the document in a 7 mm column (`numbered_paragraphs: true`), so a minister can cite "paragraph 14".
- Every section opens a new page by default (`section_breaks`); a heading never ends a page; exhibits are full width, numbered "Exhibit n" or "Table n" (Arabic «شكل»، «جدول») with a title, unit and source line.
- The callout is the only tinted panel: paper panel, a 2.2 pt accent rule on the start side, a mono label. Use it for the decision sought, the recommendation, a key finding or a risk.
- The cover is obsidian: bilingual lockup, the dial on the end side, the horizontal crosshair, the document type in gold, the title (about three lines), the subtitle (about two), the meta block (prepared for, version, date, place, reference) and the classification line.
- The note has no cover: the first line is the document type and the title, which states the decision needed and its date.

## Arabic and right to left

- Arabic pages mirror: the start side is the right, charts mirror their category order, the tracker and the page number move to the left.
- Formal Modern Standard Arabic in writing, as a senior Egyptian policy adviser writes it. Vocabulary is fixed: the recommended option is «البديل الموصى به», the counterfactual or reference case is «الوضع المرجعي»; «خط الأساس» is only the measured starting value of an indicator.
- Mixed runs (a Latin acronym, a number with a unit, a source code) are isolated by the engine so they do not reorder. Do not add direction marks by hand.
- English is used only when the client chose it; the English twin of an Arabic deck is written natively, not translated line by line.

## Status and marks

- Status stamp on every page: `working_draft` until QA passes, `draft_for_discussion` when released for a meeting, `final` when the client approves.
- Classification on every page: public, internal, confidential or restricted, or the client's own marking.
- The source line names the evidence behind the page; "Horus analysis" is added when Horus computed the figure.

## What the old system taught that is now wrong

The neutral October system is retired: no blue sequential ramp, no warm grey #F0EFEC pages, no "nothing below 10 pt" rule (the A4 floor is 8 pt, the slide floor 16 px), no Word or PowerPoint masters. A page that still shows any of these was not rendered by the engine.
