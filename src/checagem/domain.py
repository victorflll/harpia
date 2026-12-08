from dataclasses import dataclass, field
from enum import StrEnum


class Verdict(StrEnum):
    SUPPORTED = "sustentada"
    CONTRADICTED = "contradita"
    INSUFFICIENT = "evidência insuficiente"
    OPINION = "fora do escopo factual"


@dataclass(frozen=True)
class TemporalReference:
    kind: str
    value: str
    quote: str
    origin: str
    precision: str
    status: str = "explicito"


@dataclass(frozen=True)
class Document:
    id: str
    origin: str
    kind: str
    period: str
    version: str
    text: str
    signal: str | None = None
    url: str | None = None
    retrieved_at: str | None = None
    temporal: tuple[TemporalReference, ...] = ()
    # "checagem": link citado pela publicação; "busca": encontrado pela busca web.
    found_by: str = "checagem"
    reliability: float | None = None
    independence_group: str | None = None


@dataclass(frozen=True)
class Case:
    id: str
    category: str
    publication: str
    period: str
    documents: tuple[Document, ...]
    temporal: tuple[TemporalReference, ...] = ()
    # Quem falou, para quem, em qual evento e quem publicou a checagem.
    context: dict | None = None


@dataclass(frozen=True)
class Gold:
    verdict: Verdict | None
    rationale: str
    decisive: tuple[str, ...]
    missing: str | None
    source_label: str | None = None
    source_url: str | None = None


@dataclass(frozen=True)
class Opinion:
    verdict: Verdict
    rationale: str
    details: dict = field(default_factory=dict)
    status: str = "ok"
