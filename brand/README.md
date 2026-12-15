# Horus brand (v2, December 2026)

The identity of the November 2026 briefing deck, now the single system for the website, decks, documents and email notes. It replaces the October system (Saira, Source Serif, gold `#C9A24A`, the serekh seal). Horus is Arabic first: every rule below has an Arabic form, and the Arabic form is the default.

Positioning, in the product's own words:

> **An AI agent for government decision-making.** It does comprehensive policy analysis and gives decision makers the evidence, options and recommendations to act on.
>
> **وكيل ذكاء اصطناعي لدعم اتخاذ القرار الحكومي.** يُجري حورس تحليلًا شاملًا للسياسات العامة، ويضع بين يدي متخذ القرار الأدلة والبدائل والتوصيات التي يبني عليها قراره.

Horus is a product, an agent. It is never described as a consultancy, a firm or an advisory company.

## The idea

An instrument, not a brochure. An obsidian ground, one metal (gold), hairlines, square corners, mono labels, and large plain statements that say the conclusion. Nothing decorative: every mark on the page is a number, a label, a rule or an exhibit. Gold is scarce: it marks what matters (the eyebrow, the key figure, the chosen option, the client's decision), never more than about a tenth of the ink.

## Files

| Path | What |
|---|---|
| `assets/tokens.css` | Colour, type and shape tokens; obsidian and paper themes |
| `fonts/fonts.css` + `*.woff2` | The four families, self-hosted (SIL Open Font Licence 1.1) |
| `assets/horus-mark*.svg` | The eye: gold, ink, platinum, and `horus-mark.svg` in `currentColor` |
| `assets/horus-lockup-*.svg` | Mark with wordmark: bilingual, English, Arabic; on dark and on light; `-rtl` puts the mark on the right for Arabic layouts |
| `assets/horus-wordmark-*.svg` | `HORUS` and `حورس` alone, outlined, `currentColor` |
| `assets/horus-seal*.svg` | The instrument dial around the mark: covers and sealed final deliverables |
| `assets/favicon.svg` | Gold mark on an obsidian tile |
| `specimen/` | One slide in Arabic and in English, the reference for type and spacing |
| `tools/build_marks.py` | Rebuilds the marks and lockups from the source drawings and fonts |

## Colour

| Token | Value | Use |
|---|---|---|
| `--h-obsidian` | `#08090B` | Page ground |
| `--h-basalt` | `#111317` | Panels and cards, with a 1px `--h-rule` border |
| `--h-rule` / `--h-rule-strong` | `#262A31` / `#3A3F48` | Hairlines, dividers |
| `--h-white` | `#F1F2F4` | Titles, key figures |
| `--h-text` | `#D3D6DB` | Body |
| `--h-label` / `--h-muted` | `#9AA0AA` / `#6B7280` | Labels; sources and footers |
| `--h-gold` | `#D4AE5A` | The accent |
| `--h-gold-deep` | `#8A6A1F` | Gold for text and thin lines on paper |

Paper theme (A4 documents, anything printed): white ground, `--h-ink` titles, `--h-ink-2` body, `--h-gold-deep` accents, obsidian covers and section dividers. Sign and status colours exist for exhibits only.

## Type

| Role | Latin | Arabic |
|---|---|---|
| Titles | Archivo 700 | Alexandria 700 |
| Headings | Archivo 600 | Alexandria 600 |
| Text | Archivo 400 and 500 | IBM Plex Sans Arabic 400 and 500 |
| Big numerals, wordmark | Archivo 600 at 125% width | the same (numerals stay Latin) |
| Labels, data, sources, page numbers | IBM Plex Mono 400 and 500, capitals, tracked 0.3em | IBM Plex Sans Arabic 500, no tracking |

Arabic rules. Never letter-space Arabic and never fake italics or bold. Give it more leading than Latin (titles about 1.35, text about 1.6). Digits are Latin (0 to 9) unless an engagement asks for Arabic-Indic digits. Latin fragments inside Arabic text (links, record ids, units, acronyms) are isolated with `<bdi>` or `dir="ltr"` so they do not scramble. Layouts mirror: use logical CSS properties, put the first column on the right, run step sequences and timelines right to left. The mark itself is never mirrored. Charts with a time axis keep time running left to right; bar charts with category labels put the labels on the right.

## The slide (1920 by 1080 px canvas, printed as 1440 by 810 pt)

- Margins 86px. Eyebrow at 56px from the top: section number, a middle dot, section name, in gold mono.
- Action title at 104px: one sentence that states the conclusion, at most two lines, 56px Archivo 700 (Arabic 50px Alexandria 700).
- Content from about 290px. One message per slide, proved by an exhibit: a chart, a table, a map of actors, a timeline, a comparison, a set of sized figures. A slide of paragraphs is a failed slide.
- Footer at 38px from the bottom: small lockup, source line in mono, classification, page number in gold.
- Components in the system: numbered rows, card grid, stat tiles (large gold numeral, label, source under a hairline), comparison table with mono row labels, two-column "what we hear / how Horus answers", six-step timeline with square markers and a gold diamond for the client's decision, actor map, tags (`LIVE`, `IN BUILD`), gold square bullets, a bold-lead takeaway line, screenshots with numbered gold callouts.

## The mark

The eye, the brow bar above it, the two strokes below. Gold on obsidian is the primary form; ink on paper; platinum where gold would compete with a gold exhibit. Clear space: one brow-bar thickness times three on every side. Minimum height 18px. No descriptor line under the wordmark, no outline, no gradient, no shadow, no rotation.

The bilingual lockup (mark, `HORUS`, rule, `حورس`) is the signature form. On Arabic layouts use the `-rtl` arrangement, which reads mark, `حورس` from the right.

The seal (dial ring with ticks around the mark) appears on covers and on final deliverables that passed every quality check. It is not a decoration for interim work.
