"""Core classes and the wire models for POST /api/analyze.

The wire models are pydantic; Python names are snake_case and JSON is camelCase.
`Note` doubles as the internal note: its extra fields are excluded from JSON.
"""
from dataclasses import dataclass, field
from typing import Annotated, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from .config import COL_TOL

Box = tuple[int, int, int, int]


# ---------- wire models ----------

class Wire(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class ImageInfo(Wire):
    width: int
    height: int
    data_url: str


class Staff(Wire):
    line_ys: list[float]
    x0: float
    x1: float
    gap: float


class Instrument(Wire):
    name: Literal["guitar", "bass"]
    strings: int
    label: str
    tuning: list[int]


class Summary(Wire):
    notes: int
    events: int
    measures: int
    flags: int
    elapsed_ms: int
    corrected: int


class Note(Wire):
    id: str
    string: int
    fret: int
    midi: int
    pitch: str
    box: Box
    conf: float
    flagged: bool = False
    picked: bool = True
    glyph_id: str | None = None   # null for a note R11 made by splitting
    corrected: bool = False
    # internal only
    x: float = Field(0.0, exclude=True)
    col_x: float = Field(0.0, exclude=True)
    split_of: str | None = Field(None, exclude=True)


class Technique(Wire):
    kind: Literal["hammer_on", "pull_off", "slide_up", "slide_down"]
    from_note_id: str
    to_note_id: str


class ScoreEvent(Wire):
    id: str
    t: float
    dur: float
    measure: int
    x: float
    note_ids: list[str]
    chord: bool
    technique: Technique | None = None


class SymbolMark(Wire):
    id: str
    value: Literal["h", "p", "/", "\\"]
    box: Box
    conf: float
    flagged: bool = False


class TraceEntry(Wire):
    step: int
    rule: str
    saw: str
    concluded: str
    note_ids: list[str]
    boxes: list[Box]
    staff_wide: bool


class Flag(Wire):
    id: str
    rule: str
    note_id: str | None
    box: Box | None
    where: str
    read_as: str
    conf: float | None
    action: str


class Stage(Wire):
    id: Literal["binary", "lines", "symbols"]
    title: str
    caption: str
    data_url: str


class AnalyzeResponse(Wire):
    filename: str
    image: ImageInfo
    staff: Staff
    instrument: Instrument
    summary: Summary
    total_beats: float
    events: list[ScoreEvent]
    notes: list[Note]
    symbols: list[SymbolMark]
    bars: list[float]
    trace: list[TraceEntry]
    flags: list[Flag]
    stages: Annotated[list[Stage], Field(min_length=3, max_length=3)]


# ---------- engine classes ----------

@dataclass
class ImageFact:
    id: str
    type: str
    attrs: dict
    origin: str = "vision"
    derived_from: list[str] = field(default_factory=list)


@dataclass
class Activation:
    rule_id: str
    key: tuple
    bindings: dict = field(default_factory=dict)


@dataclass
class FireResult:
    new_facts: list[ImageFact]
    saw: str
    concluded: str
    note_ids: list[str] = field(default_factory=list)
    boxes: list[Box] = field(default_factory=list)
    staff_wide: bool = False


@dataclass
class ExpertRule:
    id: str
    name: str
    statement: str
    salience: int
    match: Callable[["WorkingMemory"], list[Activation]]
    fire: Callable[[Activation, "WorkingMemory"], FireResult]


class WorkingMemory:
    """The fact base. Facts are only ever added, never changed or removed."""

    def __init__(self, facts: list[ImageFact] = ()):
        self.facts: dict[str, ImageFact] = {}
        self._n = 0
        self.add(list(facts))

    def add(self, facts: list[ImageFact]) -> None:
        for f in facts:
            assert f.id not in self.facts, f"fact {f.id} already exists"
            self.facts[f.id] = f

    def new_id(self) -> str:
        """A fresh fact id (`f{n}`) for a fact a rule is about to add."""
        self._n += 1
        while f"f{self._n}" in self.facts:
            self._n += 1
        return f"f{self._n}"

    def get(self, fact_id: str) -> ImageFact:
        return self.facts[fact_id]

    def by_type(self, type_: str) -> list[ImageFact]:
        return [f for f in self.facts.values() if f.type == type_]

    def first(self, type_: str) -> ImageFact | None:
        return next((f for f in self.facts.values() if f.type == type_), None)

    def columns(self) -> list[list[ImageFact]]:
        """Note facts clustered by `col_x` within COL_TOL, left to right; each column
        ordered by string, then x (so the parts of a split number play left to right)."""
        cols: list[list[ImageFact]] = []
        for n in sorted(self.by_type("note"), key=lambda f: f.attrs["col_x"]):
            if cols and n.attrs["col_x"] - cols[-1][0].attrs["col_x"] <= COL_TOL:
                cols[-1].append(n)
            else:
                cols.append([n])
        return [sorted(c, key=lambda f: (f.attrs["string"], f.attrs["x"])) for c in cols]


@dataclass
class TabScore:
    instrument: Instrument
    staff: Staff
    events: list[ScoreEvent]
    notes: list[Note]
    symbols: list[SymbolMark]
    bars: list[float]
    trace: list[TraceEntry]
    flags: list[Flag]
    total_beats: float

    def to_response(self, filename: str, image: ImageInfo, stages: list[Stage],
                    elapsed_ms: int) -> AnalyzeResponse:
        measures = len({e.measure for e in self.events})
        return AnalyzeResponse(
            filename=filename, image=image, staff=self.staff, instrument=self.instrument,
            summary=Summary(notes=len(self.notes), events=len(self.events), measures=measures,
                            flags=len(self.flags), elapsed_ms=elapsed_ms,
                            corrected=sum(n.corrected for n in self.notes)),
            total_beats=self.total_beats, events=self.events, notes=self.notes,
            symbols=self.symbols, bars=self.bars, trace=self.trace, flags=self.flags,
            stages=stages)
