# Horus deliverable assets

Horus renders every deck, document and note with the engine (`horus-render`, see `../references/render-spec.md`); there are no PowerPoint or Word templates to fill.

- The look comes from the brand kit in `brand/` (tokens, fonts, mark, dial), copied into the engine. `horus-render brand check` reports any drift and `horus-render brand sync` refreshes the copy. The rules are in `../references/design-system.md`.
- `chart-theme.json`: the colours and type every chart takes, derived from `brand/assets/tokens.css` by the exhibits library (`python -m horus_render.charts.theme --write`). Do not edit it by hand.
- Model specs: `horus-render examples` lists the shipped examples (an Arabic and an English deck, an Arabic policy paper, an Arabic and an English note); start a new spec from the nearest one.
