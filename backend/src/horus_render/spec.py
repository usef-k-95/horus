"""The render spec: the storyboard made machine-readable.

A spec is one YAML or JSON file with `kind: deck | doc | note`. The models below are the schema;
`plugin/skills/horus-deliverables/references/render-spec.md` documents it with a complete example.
Validation errors are rewritten in plain language and name the slide and the field.

The schema makes a text-only body slide impossible to write by accident: every body slide type
carries a structured visual by construction (numbered rows, tiles, a table, a matrix, a flow, a
map, an exhibit), and the `exhibit` types refuse to validate without exhibit data.
"""

from __future__ import annotations

import datetime as _dt
import difflib
import json
from pathlib import Path
from typing import Annotated, Any, Literal, Union

from pydantic import AliasChoices, BaseModel, BeforeValidator, ConfigDict, Field, ValidationError, model_validator

Lang = Literal["ar", "en"]
Theme = Literal["obsidian", "paper"]
Numerals = Literal["latn", "arab"]
Status = Literal["working_draft", "draft_for_discussion", "final"]

TABLE_TYPES = ("table",)
IMAGE_TYPES = ("image",)


class SpecError(ValueError):
    """The spec cannot be rendered. `problems` holds one plain-language line per fault."""

    def __init__(self, problems: list[str], source: str | None = None):
        self.problems = list(problems)
        self.source = source
        head = f"{source}: " if source else ""
        super().__init__(head + "; ".join(self.problems))


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, populate_by_name=True)


def _text_or_none(value: Any) -> Any:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return value


Text = Annotated[str, BeforeValidator(_text_or_none), Field(min_length=1)]
OptText = Annotated[Union[str, None], BeforeValidator(_text_or_none)]


# ---- shared pieces ----------------------------------------------------------------------------

class Meta(_Model):
    """What the cover, the footer and the running header say about the deliverable."""

    title: Text
    subtitle: OptText = None
    kicker: OptText = None            # the kind of deliverable, above the title: "Kick-off pack"
    client: OptText = None            # the institution it is prepared for (never a private person's details)
    place: OptText = None
    date: Union[_dt.date, str, None] = None
    classification: OptText = "confidential"   # public | internal | confidential | restricted | the client's own marking
    status: Status = "working_draft"
    reference: OptText = None         # the deliverable id or the client's reference
    version: OptText = None
    short_title: OptText = None       # running header of documents; defaults to the title
    to: OptText = None                # notes: the addressee, as a role or an institution
    sender: OptText = Field(default=None, validation_alias=AliasChoices("sender", "from"))
    illustrative: bool = False        # sample or training content: every page says so


class Storyline(BaseModel):
    """The argument behind the deliverable. Kept with the spec for the logic audit; never rendered."""

    model_config = ConfigDict(extra="allow", str_strip_whitespace=True)

    question: OptText = None
    governing_thought: OptText = None
    situation: OptText = None
    complication: OptText = None
    answer: OptText = None
    audience: OptText = None
    tier: Union[Literal["T0", "T1", "T2", "T3"], None] = None
    deliverable: OptText = None
    meeting: OptText = None
    decisions_sought: list[str] = Field(default_factory=list)


class Figure(_Model):
    value: Text
    label: Text
    source: OptText = None


def _coerce_item(value: Any) -> Any:
    return {"text": value} if isinstance(value, (str, int, float)) else value


class Item(_Model):
    """A point: an optional bold lead and a line of text."""

    lead: OptText = None
    text: OptText = None

    @model_validator(mode="after")
    def _one_of(self):
        if not self.lead and not self.text:
            raise ValueError("give `lead`, `text` or both")
        return self


ItemT = Annotated[Item, BeforeValidator(_coerce_item)]


class _Slide(_Model):
    id: OptText = None
    notes: OptText = None             # what the presenter says; written to deck.notes.json, never into the page


class _Body(_Slide):
    """Fields every body slide shares."""

    title: Text                       # the action title: one sentence that states the conclusion
    section: OptText = None           # the eyebrow; inherited from the slide before when omitted
    tag: OptText = None               # a small boxed tag at the top (for example "Illustrative")
    source: OptText = None            # the source line in the footer
    takeaway: OptText = Field(default=None, validation_alias=AliasChoices("takeaway", "so_what"))
    evidence: list[str] = Field(default_factory=list)     # evidence ids; kept for traceability, not printed
    draws_on: list[str] = Field(default_factory=list)
    backup: bool = False              # a back-up page: the eyebrow says so


# ---- structural slides ------------------------------------------------------------------------

class CoverSlide(_Slide):
    type: Literal["cover"]
    title: OptText = None             # defaults to meta.title
    subtitle: OptText = None
    kicker: OptText = None


class SectionSlide(_Slide):
    type: Literal["section"]
    title: Text
    text: OptText = None


class ClosingSlide(_Slide):
    type: Literal["closing"]
    title: Text
    subtitle: OptText = None


class AgendaItem(_Model):
    title: Text
    text: OptText = None
    detail: OptText = None            # time, presenter or pages, at the end of the row


class AgendaSlide(_Body):
    type: Literal["agenda"]
    items: Annotated[list[AgendaItem], Field(min_length=2, max_length=8)]
    current: Union[int, None] = Field(default=None, ge=1)   # highlights one item: the agenda as a road-marker


# ---- body slides ------------------------------------------------------------------------------

class SummaryRow(_Model):
    label: Text
    text: Text


class ExecutiveSummarySlide(_Body):
    type: Literal["executive_summary"]
    rows: Annotated[list[SummaryRow], Field(min_length=2, max_length=5)]


class Panel(_Model):
    """The takeaway panel beside an exhibit."""

    label: OptText = None
    figure: Union[Figure, None] = None
    points: Annotated[list[ItemT], Field(min_length=1, max_length=4)]


class ExhibitSlide(_Body):
    type: Literal["exhibit"]
    exhibit: dict[str, Any]
    panel: Union[Panel, None] = None
    layout: Literal["side", "full"] = "side"


class TwoExhibitsSlide(_Body):
    type: Literal["two_exhibits"]
    exhibits: Annotated[list[dict[str, Any]], Field(min_length=2, max_length=2)]


class Tile(_Model):
    label: Text
    value: Text
    text: Text
    source: OptText = None
    highlight: bool = False


class StatTilesSlide(_Body):
    type: Literal["stat_tiles"]
    tiles: Annotated[list[Tile], Field(min_length=2, max_length=4)]


def _coerce_column(value: Any) -> Any:
    return {"title": value} if isinstance(value, (str, int, float)) else value


class TableColumn(_Model):
    title: Text
    key: OptText = None               # a large gold letter or number above the column title
    tag: OptText = None
    text: OptText = None


class TableRow(_Model):
    label: Text
    cells: Annotated[list[OptText], Field(min_length=1)]


class TableSlide(_Body):
    type: Literal["table"]
    caption: OptText = None
    columns: Annotated[list[Annotated[TableColumn, BeforeValidator(_coerce_column)]], Field(min_length=2, max_length=5)]
    rows: Annotated[list[TableRow], Field(min_length=2, max_length=7)]
    highlight: Union[int, None] = Field(default=None, ge=1)   # the column the title is about

    @model_validator(mode="after")
    def _shape(self):
        for i, row in enumerate(self.rows, 1):
            if len(row.cells) != len(self.columns):
                raise ValueError(f"row {i} ({row.label}) has {len(row.cells)} cells for {len(self.columns)} columns")
        if self.highlight and self.highlight > len(self.columns):
            raise ValueError(f"`highlight` is {self.highlight} but there are {len(self.columns)} columns")
        return self


class MatrixOption(_Model):
    name: Text
    key: OptText = None
    text: OptText = None
    recommended: bool = False
    baseline: bool = False            # the counterfactual or do-nothing column


class RatedCell(_Model):
    rating: Union[int, None] = Field(default=None, ge=0, le=4)
    text: OptText = None

    @model_validator(mode="after")
    def _one_of(self):
        if self.rating is None and not self.text:
            raise ValueError("give `rating` (0 to 4), `text` or both")
        return self


def _coerce_cell(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return {"rating": value}
    if isinstance(value, (str, float)):
        return {"text": str(value)}
    return value


class Criterion(_Model):
    name: Text
    weight: OptText = None
    cells: Annotated[list[Annotated[RatedCell, BeforeValidator(_coerce_cell)]], Field(min_length=2)]


class OptionsMatrixSlide(_Body):
    type: Literal["options_matrix"]
    options: Annotated[list[MatrixOption], Field(min_length=2, max_length=5)]
    criteria: Annotated[list[Criterion], Field(min_length=2, max_length=7)]
    verdict: Union[list[OptText], None] = None      # one closing cell per option

    @model_validator(mode="after")
    def _shape(self):
        n = len(self.options)
        for crit in self.criteria:
            if len(crit.cells) != n:
                raise ValueError(f"criterion '{crit.name}' has {len(crit.cells)} cells for {n} options")
        if self.verdict is not None and len(self.verdict) != n:
            raise ValueError(f"`verdict` has {len(self.verdict)} cells for {n} options")
        if sum(1 for o in self.options if o.recommended) > 1:
            raise ValueError("only one option can be marked `recommended`")
        return self


class Column(_Model):
    label: Text
    items: Annotated[list[ItemT], Field(min_length=1, max_length=6)]
    style: Literal["bullets", "numbers"] = "bullets"


class TwoColumnSlide(_Body):
    type: Literal["two_column"]
    left: Column                      # the first column in reading order (on the right in Arabic)
    right: Column


class TimelineStep(_Model):
    title: Text
    label: OptText = None             # a date or a step number; numbered automatically when omitted
    text: OptText = None
    decision: OptText = None          # what the client decides at this step: drawn as a gold diamond
    state: Union[Literal["done", "current", "next"], None] = None


class TimelineSlide(_Body):
    type: Literal["timeline"]
    steps: Annotated[list[TimelineStep], Field(min_length=3, max_length=7)]


class RoadmapBar(_Model):
    start: int = Field(ge=1)          # first period covered, counted from 1
    end: int = Field(ge=1)            # last period covered
    label: OptText = None
    emphasis: bool = False

    @model_validator(mode="after")
    def _order(self):
        if self.end < self.start:
            raise ValueError("`end` is before `start`")
        return self


class RoadmapMarker(_Model):
    at: int = Field(ge=1)             # the period it falls in
    label: Text


class RoadmapLane(_Model):
    name: Text
    owner: OptText = None
    bars: list[RoadmapBar] = Field(default_factory=list)
    milestones: list[RoadmapMarker] = Field(default_factory=list)


class PeriodGroup(_Model):
    label: Text
    span: int = Field(ge=1)


class RoadmapSlide(_Body):
    type: Literal["roadmap"]
    periods: Annotated[list[Text], Field(min_length=2, max_length=16)]
    groups: Union[list[PeriodGroup], None] = None
    lanes: Annotated[list[RoadmapLane], Field(min_length=1, max_length=6)]
    decisions: list[RoadmapMarker] = Field(default_factory=list)   # the client's decision points: gold diamonds
    today: Union[int, None] = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _shape(self):
        n = len(self.periods)
        for lane in self.lanes:
            if not lane.bars and not lane.milestones:
                raise ValueError(f"lane '{lane.name}' has neither bars nor milestones")
            for bar in lane.bars:
                if bar.end > n:
                    raise ValueError(f"lane '{lane.name}': a bar ends at period {bar.end} but there are {n} periods")
            for m in lane.milestones:
                if m.at > n:
                    raise ValueError(f"lane '{lane.name}': milestone '{m.label}' is at period {m.at} but there are {n} periods")
        for d in self.decisions:
            if d.at > n:
                raise ValueError(f"decision '{d.label}' is at period {d.at} but there are {n} periods")
        if self.groups and sum(g.span for g in self.groups) != n:
            raise ValueError(f"`groups` span {sum(g.span for g in self.groups)} periods but there are {n}")
        if self.today and self.today > n:
            raise ValueError(f"`today` is {self.today} but there are {n} periods")
        return self


class ProcessStep(_Model):
    title: Text
    label: OptText = None
    text: OptText = None
    items: list[Text] = Field(default_factory=list, max_length=4)


class BandCard(_Model):
    title: Text
    text: OptText = None


class Band(_Model):
    label: Text
    cards: Annotated[list[BandCard], Field(min_length=2, max_length=5)]


class ProcessSlide(_Body):
    type: Literal["process"]
    steps: Annotated[list[ProcessStep], Field(min_length=2, max_length=5)]
    band: Union[Band, None] = None    # a row of small cards under the flow (safeguards, conditions, owners)


def _coerce_weight(value: Any) -> Any:
    if isinstance(value, str):
        return {"low": 1, "medium": 3, "high": 5}.get(value.strip().lower(), value)
    return value


class Actor(_Model):
    name: Text                        # an institution or a group; a named person only when on the record
    stance: Literal["supportive", "conditional", "neutral", "opposed"]
    weight: Annotated[int, BeforeValidator(_coerce_weight), Field(ge=1, le=5)] = 3
    position: OptText = None          # what they said, in one line
    heard: OptText = None             # how they were heard: "2 interviews", "roundtable, 9 firms"


class StakeholderMapSlide(_Body):
    type: Literal["stakeholder_map"]
    actors: Annotated[list[Actor], Field(min_length=3, max_length=12)]
    basis: OptText = None             # the consultation base: "14 interviews and 3 roundtables, October to November 2026"


class Card(_Model):
    title: Text
    text: OptText = None
    items: list[Text] = Field(default_factory=list, max_length=4)
    label: OptText = None             # replaces the automatic number
    figure: Union[Figure, None] = None   # one large number at the foot of the card, with its label
    footer: OptText = None
    highlight: bool = False

    @model_validator(mode="after")
    def _body(self):
        if not self.text and not self.items:
            raise ValueError(f"card '{self.title}' needs `text` or `items`")
        return self


class CardsSlide(_Body):
    type: Literal["cards"]
    cards: Annotated[list[Card], Field(min_length=2, max_length=8)]
    columns: Union[int, None] = Field(default=None, ge=2, le=4)
    numbered: bool = True


class Voice(_Model):
    quote: Text
    who: Text                         # role or group, by the attribution rule agreed with the speaker
    stance: Union[Literal["supportive", "conditional", "neutral", "opposed"], None] = None
    theme: OptText = None


class VoicesSlide(_Body):
    type: Literal["voices"]
    voices: Annotated[list[Voice], Field(min_length=2, max_length=6)]
    basis: OptText = None


class Risk(_Model):
    title: Text
    likelihood: int = Field(ge=1, le=5)
    impact: int = Field(ge=1, le=5)
    owner: OptText = None
    mitigation: OptText = None


class RiskMatrixSlide(_Body):
    type: Literal["risk_matrix"]
    risks: Annotated[list[Risk], Field(min_length=2, max_length=8)]


class DecisionOption(_Model):
    name: Text
    key: OptText = None
    text: OptText = None
    recommended: bool = False


class NextItem(_Model):
    what: Text
    when: OptText = None


class DecisionSlide(_Body):
    type: Literal["decision"]
    decisions: Annotated[list[Text], Field(min_length=1, max_length=4)]   # worded so they can be minuted unchanged
    options: list[DecisionOption] = Field(default_factory=list, max_length=4)
    recommendation: OptText = None
    next: Annotated[list[Annotated[NextItem, BeforeValidator(lambda v: {"what": v} if isinstance(v, str) else v)]], Field(max_length=5)] = Field(default_factory=list)
    deadline: OptText = None

    @model_validator(mode="after")
    def _visual(self):
        if not self.options and not self.next:
            raise ValueError("a decision slide shows the options, what happens next, or both: give `options` or `next`")
        return self


class NextStep(_Model):
    action: Text
    owner: Text
    due: Text
    status: OptText = None


class NextStepsSlide(_Body):
    type: Literal["next_steps"]
    steps: Annotated[list[NextStep], Field(min_length=2, max_length=8)]


class AppendixItem(_Model):
    title: Text
    text: Text


class AppendixSlide(_Body):
    type: Literal["appendix"]
    items: Annotated[list[AppendixItem], Field(min_length=2, max_length=8)]


class SourcesSlide(_Body):
    type: Literal["sources"]
    sources: Annotated[list[Text], Field(min_length=1, max_length=24)]


class TreeBranch(_Model):
    title: Text
    text: OptText = None
    leaves: Annotated[list[Text], Field(min_length=1, max_length=4)]


class IssueTreeSlide(_Body):
    type: Literal["issue_tree"]
    root: Text
    branches: Annotated[list[TreeBranch], Field(min_length=2, max_length=4)]


Slide = Annotated[
    Union[
        CoverSlide, SectionSlide, ClosingSlide, AgendaSlide, ExecutiveSummarySlide, ExhibitSlide, TwoExhibitsSlide,
        StatTilesSlide, TableSlide, OptionsMatrixSlide, TwoColumnSlide, TimelineSlide, RoadmapSlide, ProcessSlide,
        StakeholderMapSlide, CardsSlide, VoicesSlide, RiskMatrixSlide, DecisionSlide, NextStepsSlide, AppendixSlide,
        SourcesSlide, IssueTreeSlide,
    ],
    Field(discriminator="type"),
]

SLIDE_TYPES: tuple[str, ...] = (
    "cover", "section", "agenda", "executive_summary", "exhibit", "two_exhibits", "stat_tiles", "table",
    "options_matrix", "two_column", "timeline", "roadmap", "process", "issue_tree", "stakeholder_map", "cards",
    "voices", "risk_matrix", "decision", "next_steps", "appendix", "sources", "closing",
)
# Pages that frame the deck rather than argue: no action title, no exhibit expected.
STRUCTURAL_TYPES = ("cover", "section", "closing")
# Textual by nature, and structured by construction (numbered rows, a table, a list in two columns).
TEXTUAL_TYPES = ("agenda", "executive_summary", "two_column", "decision", "next_steps", "appendix", "sources")
# Carry data exhibits: a chart, a table or an image drawn from exhibit data.
EXHIBIT_TYPES = ("exhibit", "two_exhibits")


class DeckSpec(_Model):
    kind: Literal["deck"] = "deck"
    lang: Lang = "ar"
    theme: Theme = "obsidian"
    numerals: Numerals = "latn"
    meta: Meta
    storyline: Union[Storyline, None] = None
    slides: Annotated[list[Slide], Field(min_length=1)]

    @model_validator(mode="after")
    def _deck_rules(self):
        if self.slides[0].type != "cover":
            raise ValueError("the first slide must be the cover (`type: cover`)")
        if sum(1 for s in self.slides if s.type == "cover") > 1:
            raise ValueError("a deck has one cover")
        return self


# ---- documents --------------------------------------------------------------------------------

class TextBlock(_Model):
    type: Literal["text"] = "text"
    text: Text                        # Markdown: paragraphs, **bold**, lists, `###` sub-headings


class BulletsBlock(_Model):
    type: Literal["bullets"]
    items: Annotated[list[ItemT], Field(min_length=1)]
    numbered: bool = False


class ExhibitBlock(_Model):
    type: Literal["exhibit"]
    exhibit: dict[str, Any]


class CalloutBlock(_Model):
    type: Literal["callout"]
    kind: Literal["decision", "recommendation", "finding", "note", "risk", "ask"] = "finding"
    title: OptText = None
    text: OptText = None
    items: list[ItemT] = Field(default_factory=list)

    @model_validator(mode="after")
    def _body(self):
        if not self.text and not self.items:
            raise ValueError("a callout needs `text` or `items`")
        return self


class FiguresBlock(_Model):
    type: Literal["figures"]
    figures: Annotated[list[Figure], Field(min_length=2, max_length=4)]


class QuoteBlock(_Model):
    type: Literal["quote"]
    quote: Text
    who: Text


class PageBreakBlock(_Model):
    type: Literal["page_break"]


def _coerce_block(value: Any) -> Any:
    if isinstance(value, str):
        return {"type": "text", "text": value}
    if isinstance(value, dict) and "type" not in value and "text" in value and len(value) == 1:
        return {"type": "text", **value}
    return value


def _coerce_blocks(value: Any) -> Any:
    """A plain string or `{text: ...}` in a list of blocks is a text block (runs before the type is read)."""
    return [_coerce_block(v) for v in value] if isinstance(value, list) else value


class SubsectionBlock(_Model):
    type: Literal["subsection"]
    title: Text
    blocks: Annotated[list["Block"], BeforeValidator(_coerce_blocks), Field(min_length=1)]


Block = Annotated[
    Union[TextBlock, BulletsBlock, ExhibitBlock, CalloutBlock, FiguresBlock, QuoteBlock, PageBreakBlock, SubsectionBlock],
    Field(discriminator="type"),
]
Blocks = Annotated[list[Block], BeforeValidator(_coerce_blocks), Field(min_length=1)]
SubsectionBlock.model_rebuild()


class DocSection(_Model):
    title: Text                       # the section's conclusion, set as the page title
    label: OptText = None             # a short name for the tracker above the title: "02 · The options"
    lead: OptText = None              # one or two sentences under the title, in the title colour
    blocks: Blocks


class DocSummary(_Model):
    """The executive summary: it must make sense read alone."""

    title: OptText = None
    headline: Text                    # the governing thought
    blocks: Blocks


class DocSpec(_Model):
    kind: Literal["doc"] = "doc"
    doc_type: str = "policy_paper"    # a `deliverables.type` (policy_note, ria_report, business_case, ...) or the label itself
    lang: Lang = "ar"
    theme: Theme = "paper"
    numerals: Numerals = "latn"
    meta: Meta
    storyline: Union[Storyline, None] = None
    summary: DocSummary
    sections: Annotated[list[DocSection], Field(min_length=1)]
    annexes: list[DocSection] = Field(default_factory=list)
    references: list[Text] = Field(default_factory=list)
    contents: bool = True             # a contents list before the summary, when there are four sections or more
    numbered_paragraphs: bool = True  # paragraphs numbered continuously, so a reader can cite "paragraph 13"
    section_breaks: bool = True       # every section opens a new page, with its tracker and title at the top
    max_pages: Union[int, None] = Field(default=None, ge=2, le=200)   # fail the render when the paper runs longer

    @model_validator(mode="after")
    def _known_doc_type(self):
        """A key the engine cannot label would print as `ria_reprot` on the cover: refuse it, suggest the closest."""
        from . import i18n

        value = (self.doc_type or "").strip()
        known = i18n.DOC_TYPES["en"]
        if value and value.replace("_", "").isascii() and value.replace("_", "").isalnum() and value == value.lower() and value not in known:
            close = difflib.get_close_matches(value, list(known), n=1)
            hint = f" Did you mean '{close[0]}'?" if close else ""
            raise ValueError(f"unknown doc_type '{value}'.{hint} Use a document type of the deliverable record (policy_note, ria_report, business_case, ...) or write the cover label itself")
        return self


class NoteBlock(_Model):
    heading: Text
    text: OptText = None
    items: list[ItemT] = Field(default_factory=list)

    @model_validator(mode="after")
    def _body(self):
        if not self.text and not self.items:
            raise ValueError(f"block '{self.heading}' needs `text` or `items`")
        return self


class AskItem(_Model):
    what: Text
    who: OptText = None
    by: OptText = None


class Ask(_Model):
    """What is asked of the reader, and by when."""

    title: OptText = None
    text: OptText = None
    items: Annotated[list[Annotated[AskItem, BeforeValidator(lambda v: {"what": v} if isinstance(v, str) else v)]], Field(min_length=1, max_length=6)]
    if_late: OptText = None           # what moves if the reader misses the date: set as the closing callout


class NoteSpec(_Model):
    kind: Literal["note"] = "note"
    lang: Lang = "ar"
    theme: Theme = "paper"
    numerals: Numerals = "latn"
    meta: Meta                        # meta.title is the headline: a sentence that states the point
    storyline: Union[Storyline, None] = None
    lede: Text                        # the answer in two or three sentences
    figures: list[Figure] = Field(default_factory=list, max_length=4)
    blocks: Annotated[list[NoteBlock], Field(min_length=2, max_length=5)]
    exhibit: dict[str, Any]           # one exhibit or table: required
    ask: Ask
    sources: list[Text] = Field(default_factory=list)
    max_pages: int = Field(default=3, ge=1, le=3)    # a note is one to three pages


SPEC_MODELS = {"deck": DeckSpec, "doc": DocSpec, "note": NoteSpec}
AnySpec = Union[DeckSpec, DocSpec, NoteSpec]


# ---- loading and plain-language errors --------------------------------------------------------

def read_spec_file(path: Path | str) -> dict:
    path = Path(path)
    if not path.is_file():
        raise SpecError([f"the spec file does not exist: {path}"])
    raw = path.read_text(encoding="utf-8")
    try:
        if path.suffix.lower() == ".json":
            data = json.loads(raw)
        else:
            import yaml

            data = yaml.safe_load(raw)
    except Exception as exc:  # the parser's message names the line
        raise SpecError([f"the file is not valid {'JSON' if path.suffix.lower() == '.json' else 'YAML'}: {exc}"], str(path)) from exc
    if not isinstance(data, dict):
        raise SpecError(["the spec must be a mapping with `kind`, `meta` and the content"], str(path))
    return data


def load_spec(source: Path | str | dict, *, kind: str | None = None, lang: str | None = None, theme: str | None = None) -> AnySpec:
    """Read and validate a spec. `kind`, `lang` and `theme` override what the file says (CLI flags)."""
    origin = None
    if isinstance(source, dict):
        data = dict(source)
    else:
        origin = str(source)
        data = read_spec_file(source)
    declared = data.get("kind")
    if kind and declared and declared != kind:
        raise SpecError([f"this spec says `kind: {declared}`; render it with `horus-render {declared}`"], origin)
    data["kind"] = kind or declared
    if data["kind"] not in SPEC_MODELS:
        raise SpecError(["the spec needs `kind: deck`, `kind: doc` or `kind: note`"], origin)
    if lang:
        data["lang"] = lang
    if theme:
        data["theme"] = theme
    try:
        return SPEC_MODELS[data["kind"]].model_validate(data)
    except ValidationError as exc:
        raise SpecError(explain(exc, data), origin) from exc


def _slide_label(data: dict, index: int) -> str:
    slides = data.get("slides") if isinstance(data, dict) else None
    kind = None
    if isinstance(slides, list) and index < len(slides) and isinstance(slides[index], dict):
        kind = slides[index].get("type")
    return f"Slide {index + 1}" + (f" ({kind})" if kind else "")


def _path(loc: tuple, data: dict) -> str:
    """('slides', 6, 'stat_tiles', 'tiles', 2, 'value') -> 'Slide 7 (stat_tiles), tiles, item 3, value'."""
    parts: list[str] = []
    items = list(loc)
    i = 0
    if len(items) >= 2 and items[0] == "slides" and isinstance(items[1], int):
        parts.append(_slide_label(data, items[1]))
        i = 2
        if i < len(items) and isinstance(items[i], str) and items[i] in SLIDE_TYPES:
            i += 1  # the discriminator tag repeats the slide type
    while i < len(items):
        item = items[i]
        if isinstance(item, int):
            parts.append(f"item {item + 1}")
        elif isinstance(item, str) and (item.startswith("function-") or item in _TAG_NOISE or "[" in item):
            pass
        else:
            parts.append(f"`{item}`")
        i += 1
    return ", ".join(parts) if parts else "the spec"


_TAG_NOISE = {"text", "bullets", "exhibit", "callout", "figures", "quote", "page_break", "subsection", "RatedCell", "Item", "TableColumn", "NextItem", "AskItem"}


def _known_fields(loc: tuple, data: dict) -> list[str]:
    """Field names valid at the place an unknown field was found, for a 'did you mean' hint."""
    if len(loc) >= 3 and loc[0] == "slides" and isinstance(loc[1], int):
        slides = data.get("slides")
        if isinstance(slides, list) and loc[1] < len(slides) and isinstance(slides[loc[1]], dict):
            kind = slides[loc[1]].get("type")
            model = _SLIDE_MODELS.get(kind)
            if model is not None and len(loc) <= 4:
                return list(model.model_fields) + ["so_what"]
    if len(loc) == 2 and loc[0] == "meta":
        return list(Meta.model_fields)
    if len(loc) == 1:
        top = {"deck": DeckSpec, "doc": DocSpec, "note": NoteSpec}.get(str(data.get("kind") or "deck"))
        return list(top.model_fields) if top is not None else []
    return []


def explain(exc: ValidationError, data: dict) -> list[str]:
    """Pydantic's errors, rewritten so a person can act on them."""
    lines: list[str] = []
    for err in exc.errors():
        loc, kind, ctx = tuple(err.get("loc", ())), err.get("type", ""), err.get("ctx") or {}
        where = _path(loc, data)
        if kind == "missing":
            msg = "is required and is missing"
            field = loc[-1] if loc else ""
            where = _path(loc[:-1], data)
            lines.append(f"{where}: the field `{field}` {msg}.")
            continue
        if kind == "extra_forbidden":
            field = str(loc[-1]) if loc else ""
            where = _path(loc[:-1], data)
            hint = ""
            close = difflib.get_close_matches(field, _known_fields(loc, data), n=1)
            if close:
                hint = f" Did you mean `{close[0]}`?"
            lines.append(f"{where}: `{field}` is not a field here.{hint}")
            continue
        if kind == "union_tag_invalid":
            tags = [t.strip(" '") for t in str(ctx.get("expected_tags", "")).split(",") if t.strip(" '")]
            close = difflib.get_close_matches(str(ctx.get("tag")), tags, n=1)
            hint = f" Did you mean '{close[0]}'?" if close else ""
            lines.append(f"{where}: unknown type '{ctx.get('tag')}'.{hint} The types are: {ctx.get('expected_tags', '')}.")
            continue
        if kind == "union_tag_not_found":
            lines.append(f"{where}: every item here needs a `type`.")
            continue
        if kind in ("too_short", "too_long"):
            bound = ctx.get("min_length") if kind == "too_short" else ctx.get("max_length")
            word = "at least" if kind == "too_short" else "at most"
            lines.append(f"{where}: needs {word} {bound} items (it has {ctx.get('actual_length')}).")
            continue
        if kind == "string_too_short":
            lines.append(f"{where}: is empty.")
            continue
        if kind == "literal_error":
            lines.append(f"{where}: must be one of {ctx.get('expected')}.")
            continue
        if kind in ("string_type", "int_type", "bool_type", "int_parsing", "bool_parsing", "list_type", "dict_type", "model_type", "model_attributes_type"):
            want = {"string_type": "text", "int_type": "a whole number", "int_parsing": "a whole number", "bool_type": "true or false", "bool_parsing": "true or false", "list_type": "a list", "dict_type": "a mapping", "model_type": "a mapping of fields", "model_attributes_type": "a mapping of fields"}[kind]
            lines.append(f"{where}: must be {want}.")
            continue
        if kind in ("greater_than_equal", "less_than_equal"):
            bound = ctx.get("ge") if kind == "greater_than_equal" else ctx.get("le")
            lines.append(f"{where}: must be {'at least' if kind == 'greater_than_equal' else 'at most'} {bound}.")
            continue
        if kind == "value_error":
            reason = str(ctx.get("error") or err.get("msg", "")).removeprefix("Value error, ")
            lines.append(f"{where}: {reason}.")
            continue
        lines.append(f"{where}: {err.get('msg', 'is not valid')}.")
    seen: set[str] = set()
    return [line for line in lines if not (line in seen or seen.add(line))]


_SLIDE_MODELS = {
    "cover": CoverSlide, "section": SectionSlide, "closing": ClosingSlide, "agenda": AgendaSlide,
    "executive_summary": ExecutiveSummarySlide, "exhibit": ExhibitSlide, "two_exhibits": TwoExhibitsSlide,
    "stat_tiles": StatTilesSlide, "table": TableSlide, "options_matrix": OptionsMatrixSlide,
    "two_column": TwoColumnSlide, "timeline": TimelineSlide, "roadmap": RoadmapSlide, "process": ProcessSlide,
    "issue_tree": IssueTreeSlide, "stakeholder_map": StakeholderMapSlide, "cards": CardsSlide, "voices": VoicesSlide,
    "risk_matrix": RiskMatrixSlide, "decision": DecisionSlide, "next_steps": NextStepsSlide,
    "appendix": AppendixSlide, "sources": SourcesSlide,
}
