# Exhibits: which chart proves which claim

Every quantitative exhibit in a Horus deck or document is a specification drawn by `horus_render.charts`. This file says which exhibit proves which kind of claim, the spec schema with one complete example per type, the rules the exhibits follow and why, and the Arabic rules.

**When Horus uses this:** when the Principal writes a storyboard (choosing the exhibit that proves each action title), when the analyst emits chart specifications from an appraisal, and when the producer checks a rendered exhibit against its title.

## Choosing the exhibit

The title is the claim; the exhibit is the proof. Pick by the claim, not by the data shape.

| The title says | Exhibit (`type`) | Gold marks |
|---|---|---|
| One option is best, or X is the largest | `bar`, sorted | the option or category the title names |
| Parts make up a whole, and who bears what | `stacked_bar` (`normalize` for shares) | the segment the title is about |
| Costs and benefits add up to a net result | `waterfall` | the end total |
| The result survives or breaks when one assumption moves | `tornado` | the top driver |
| Something grows, converges or diverges over time | `line` | the series the title names |
| The result is uncertain, and how likely it is positive | `line` with `bands` (fan), or `histogram` | the median, the probability |
| Burden or benefit falls unevenly across groups | `range` (dumbbell) | the "after" series |
| Two measures move together across cases | `scatter` (bubble for a third measure) | the case under appraisal |
| Options against criteria, or any grid of scores | `heatmap` | the preferred row |
| Where stakeholders or options sit on two dimensions | `matrix` (two by two) | the quadrant that needs action |
| What happens when, and what the client must decide | `gantt` | the critical phase and tasks |

One message per exhibit. If the title carries two claims, draw two exhibits. A pie chart does not exist here on purpose: shares go in a sorted bar or a 100 percent stacked bar, where they can be compared.

## Calling it

    from horus_render.charts import render_chart, validate, TYPES
    problems = validate(spec)          # plain-language problems; [] when drawable
    svg = render_chart(spec, width=1100, height=560, theme="obsidian", lang="ar", numerals="latn", header=False)

`theme` is `obsidian` or `paper`; `lang` is `ar` or `en`; `numerals` is `latn` (default) or `arab`, which applies to Arabic only. With `header=True` the title, unit, source and notes are drawn inside the SVG (documents); slides draw them in HTML and leave it off. `scale` (about 0.8 on an A4 page) multiplies type and marks; `surface="panel"` says the exhibit sits on a panel. Bad specs raise `ChartSpecError`, a `ValueError` whose `problems` lists every fault. The same spec gives the same bytes. Aliases are accepted (`column`, `stacked`, `bridge`, `sensitivity`, `fan`, `distribution`, `dumbbell`, `bubble`, `2x2`, `roadmap`).

## Spec schema

Common keys, every type: `type`; `title` (the exhibit title, not the slide's action title); `unit` (currency and scale go here, never in the numbers); `source`; `notes` (list; a note is attached to a label with `marks`: `{"Other": 1}` prints the footnote mark); `highlight` (a category, a series, a list of either, or `{"category","series"}`; `false` turns the default gold off); `value_format` (`auto`, `number`, `compact`, `percent`, `share` for fractions, `multiple`, or an object with `kind`, `decimals`, `prefix`, `suffix`, `scale`); `decimals`; `exact` (lifts the three-significant-figure cap); `sort` (`auto`, `none`, `desc`, `asc`); `labels` (`auto`, `all`, `none`, `ends`); `axis` (`true` to force the value axis); `legend` (`none` to drop); `annotations` (below).

Annotations: `{"type":"bracket","from":cat,"to":cat,"label":"auto:pct"}` (also `auto:diff`, `auto:multiple`, or text) between two bars; `{"type":"line","value":26.4,"label":"...","axis":"x","emphasis":true}` a reference line; `{"type":"event","at":cat,"label":"..."}` and `{"type":"region","from":cat,"to":cat,"label":"..."}` on a line chart; `{"type":"callout","at":cat,"series":name,"label":"...","position":"below"}` on a point.

### bar

Single or grouped (up to five series), vertical or horizontal (`orientation`: `auto` turns long labels horizontal), sorted by value unless the categories have a natural order (time, sizes, A to C).

    {"type":"bar","title":"Net present value by option","unit":"EGP billion, 2026 prices",
     "categories":["Option A","Option B","Option C"],"series":[{"name":"NPV","values":[1.9,4.2,3.1]}],
     "highlight":"Option B","annotations":[{"type":"bracket","from":"Option C","to":"Option B","label":"auto:pct"}],
     "source":"Horus cost-benefit model, central case","notes":["Discounted at 10 per cent a year."]}

### stacked_bar

Absolute with totals, or `"normalize": true` for shares (no negatives). `total` (default true for absolute), `total_label`, up to eight segments; segment names label the bars directly.

    {"type":"stacked_bar","title":"Cost by who bears it","unit":"EGP billion","categories":["Option A","Option B"],
     "series":[{"name":"Government","values":[1.1,1.3]},{"name":"Firms","values":[0.9,1.9]}],"highlight":"Firms","source":"Horus model"}

### waterfall

One series; a `null` value marks a subtotal or total, or give `measures` (`delta` or `total` per category) or `totals` (names). `steps`: `sign` (default) or `neutral`; `invert_colors` for items where up is bad.

    {"type":"waterfall","title":"Build-up of net present social value","unit":"EGP billion",
     "categories":["Time saved","Printing and postage avoided","Lower administration costs","Total benefits","Firms: set-up","Platform","Net present social value"],
     "series":[{"name":"Present value","values":[6.5,0.3,0.4,null,-1.6,-1.4,null]}],"source":"Horus model"}

Only resource benefits and costs build a social net present value: a transfer such as recovered tax never enters this waterfall and goes in a separate fiscal exhibit (revenue recovered, budget cost, payback).

### tornado

Two series, low then high value of each assumption; `base` is the central result; optional `labels` on each series show the assumption values.

    {"type":"tornado","title":"NPV when one assumption moves","unit":"EGP billion","base":4.2,
     "categories":["Adoption in 2031","Discount rate"],
     "series":[{"name":"Low value","values":[1.6,5.1],"labels":["60%","8%"]},{"name":"High value","values":[6.1,3.5],"labels":["92%","12%"]}],
     "annotations":[{"type":"line","value":0,"label":"Break-even"}],"source":"Horus model, one-way sensitivity"}

### line

Time axis left to right in both languages. Several series are named at the line end; with no highlight they take the categorical set (gold, then neutrals of clearly different lightness) and also differ by dash pattern (solid, long dash, dotted, dash-dot), so they stay apart in print. `dash: true` on a series draws a counterfactual; `bands` draw a fan (`[{"name","low":[...],"high":[...]}]`, widest first); `x` gives numeric positions; `forecast_from`; `zero`.

    {"type":"line","title":"Firms issuing e-invoices","unit":"Per cent of firms","value_format":"percent",
     "categories":["2026","2027","2028"],"series":[{"name":"Option B","values":[9,16,31]},{"name":"Counterfactual","values":[9,10,12],"dash":true}],
     "highlight":"Option B","annotations":[{"type":"event","at":"2028","label":"Mandate reaches micro firms"}],"source":"Horus adoption model"}

### histogram

`values` (the draws) or `bins` as `{"edges","counts"}`. `threshold` (default 0 when the data spans it) gives the probability figure; `probability` overrides; `percentiles` (default 10, 50, 90) or explicit `markers` `[{"value","label","emphasis"}]`; `bins` may also be an integer.

    {"type":"histogram","title":"Distribution of NPV, 4,000 simulations","unit":"EGP billion","threshold":0,
     "values":[4.2,8.7,2.6,3.4,4.9,-0.6,1.3,5.5],"percentiles":[10,50,90],"source":"Horus Monte Carlo model"}

### range

Two series per category (before, after); the second is gold. `difference` (`true` or `pct`) adds a change column; `difference_label`; an optional third series is a central value (two or three series are valid).

    {"type":"range","title":"Cost as a share of turnover","unit":"Per cent","value_format":"percent",
     "categories":["Micro","Small","Medium"],"series":[{"name":"Without support","values":[2.1,0.8,0.2]},{"name":"With support","values":[0.9,0.5,0.2]}],
     "difference":true,"sort":"none","source":"Horus distributional analysis"}

### scatter

`points` `[{"label","x","y","size","highlight","group"}]` (or series x, y, size over category labels). `x_title`, `y_title`, `size_title`, `x_format`, `y_format`, `x_zero`, `y_zero`, `labels`; reference lines with `axis`.

    {"type":"scatter","title":"Compliance against notice period","x_title":"Months of notice","y_title":"Compliance after three years, per cent",
     "points":[{"label":"A","x":6,"y":48,"size":2.1},{"label":"B","x":12,"y":63,"size":3.4},{"label":"Option B","x":27,"y":84,"size":3.2,"highlight":true}],"source":"Comparator data"}

### heatmap

`rows`, `cols`, `values` (rows of numbers; `null` for none); `labels` replaces cell text; `scale` (`auto`, `sequential`, `diverging`), `midpoint`, `reverse`; `highlight` a row name.

    {"type":"heatmap","title":"Options against criteria","unit":"Score 1 to 5","rows":["Option A","Option B"],"cols":["Revenue","Burden","Fairness"],
     "values":[[2,4,2],[4,4,4]],"highlight":"Option B","decimals":0,"source":"Horus multi-criteria assessment"}

### matrix

`points` with `x` and `y` between 0 and 1 (or `x_range`, `y_range`, `x_split`, `y_split`), `style` (`gold` supportive, `grey` neutral, `outline` concerned), `quadrants` (`tl`, `tr`, `bl`, `br` names), `highlight_quadrant`, `legend` `{"gold","grey","outline"}`, `x_title`, `y_title`, `x_low`, `x_high`, `y_low`, `y_high`. High and high is top right in both languages.

    {"type":"matrix","title":"Influence and interest","x_title":"Interest","y_title":"Influence","quadrants":{"tl":"Keep satisfied","tr":"Manage closely","bl":"Monitor","br":"Keep informed"},
     "highlight_quadrant":"tr","points":[{"label":"Tax authority","x":0.86,"y":0.9,"style":"gold"},{"label":"Retail federation","x":0.9,"y":0.66,"style":"outline"}],"source":"Horus interviews"}

### gantt

Dates as `2027`, `2027-Q3`, `2027-H1`, `2027-09` or `2027-09-15`. `phases` and `tasks` (`group`, `label`, `start`, `end`, `highlight`, `note`), `milestones` (`label`, `date`, `kind`: `milestone` or `decision`, `task`), `today`, `start`, `end`, `milestones_label`.

    {"type":"gantt","title":"Implementation roadmap","phases":[{"label":"Prepare","start":"2027-Q1","end":"2027-Q3"}],
     "tasks":[{"group":"Rules","label":"Ministerial decree","start":"2027-02","end":"2027-06"}],
     "milestones":[{"label":"Minister decides the sequence","date":"2027-03","kind":"decision"}],"today":"2027-01","source":"Horus implementation plan"}

## Rules and their reasons

- **Gold marks the one thing the title is about; the rest is neutral grey.** The eye lands on the proof without a legend. Gold is about a tenth of the ink.
- **Label the data; use a legend only when direct labels cannot fit.** A legend makes the reader look away and back.
- **Bars start at zero; no dual axes; no gridlines unless values must be read off.** Truncated bars exaggerate; bars with value labels need no axis.
- **Sort by value, largest first, unless the categories have a natural order** (time, firm size, A to C). "Other" is always last.
- **Numbers as a minister reads them.** Three significant figures at most; thousands separators; millions and billions as words (m, bn; مليون، مليار); one count of decimals for the whole exhibit; a real minus sign (U+2212); a small value beside a large one never prints as zero. Currency and scale are in the unit line.
- **Green and red only for gain and loss**, and with the sign printed, so colour-blind readers lose nothing. Gold is the only accent colour of the brand: no blue, teal or purple on a slide. Series of equal standing take gold, then neutrals of clearly different lightness (obsidian: body, muted, label; paper: ink-2, ink-3, ink), at most four; lines also differ by dash pattern and carry direct end labels. A highlight given as `{"category": X}` colours that category's marks gold, not only its label.
- **Parts show their total.** Stacked bars carry totals; share bars carry segment percentages.
- **No label under 15 px on the slide canvas; no rotated text.** Long labels wrap, then the chart turns to horizontal bars; dense lines thin their labels; labels that cannot be placed without overlap are dropped before they are crowded.
- **Footnote marks, not footnote clutter.** Detail goes in `notes`, attached by `marks`.
- **Illustrative data says so** in the source line.

The palette is in `assets/chart-theme.json`, built from `brand/assets/tokens.css` with the contrast and colour-vision checks stored beside it; rebuild with `python -m horus_render.charts.theme --write`. `validate()` reports a key that is not part of the spec ("unknown key 'categores'; did you mean 'categories'?"), so a misspelling is an error rather than a silent default. Review every change with `python -m horus_render.charts.gallery --out <folder>`.

## Arabic rules

- Text is real, selectable, shaped Arabic; every Arabic element carries its own direction. Latin names, codes and numbers inside Arabic labels are isolated so they do not scramble; a number keeps its sign and percent sign together.
- Latin digits by default; `numerals="arab"` gives Arabic-Indic digits with ٫ ٬ and ٪ (the percent sign sits on the left of its digits, as Arabic readers expect).
- Words and units are Arabic: ألف، مليون، مليار، تريليون with a no-break space.
- Horizontal bars put category labels on the right and grow leftwards, away from their labels. Columns and waterfall steps without a time meaning run right to left.
- **Judged differently, by brand rule:** anything on a time axis (lines, time-ordered columns, heatmap columns that are years, the roadmap) runs left to right in both languages. Numeric axes with ticks (histogram, scatter, tornado, range, matrix) increase left to right in both languages, as Cartesian axes do; only the labels mirror. The two by two keeps high and high at the top right.
- Never letter-space Arabic. Never rotate text.

Source: Horus exhibit library (`horus_render.charts`) and the Horus brand kit; conventions follow the published chart practice of the major strategy consultancies (action titles, labelled data, one highlight) and the Financial Times Visual Vocabulary for choosing a chart by claim.
