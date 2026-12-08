import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, TypeAdapter, model_validator

from ..domain import Case, Document, Gold, TemporalReference

DATA = Path(__file__).resolve().parents[1] / "data"
ACTIVE_SYNTHETIC = DATA / 'sintetica_debate'


class DocumentInput(BaseModel):
    id: str
    origin: str
    kind: Literal["primaria", "secundaria"]
    period: str
    version: Literal["vigente", "superada", "nao_verificada"]
    text: str = Field(min_length=1)
    signal: Literal["apoia", "contraria"] | None = None
    url: str | None = None
    retrieved_at: str | None = None
    temporal: tuple[TemporalReference, ...] = ()
    reliability: float | None = Field(default=None, ge=0, le=1)
    independence_group: str | None = None


class CaseInput(BaseModel):
    id: str
    category: Literal["claro", "ambiguo", "dados_faltantes", "conflito", "real"]
    publication: str = Field(min_length=1)
    period: str
    documents: list[DocumentInput]
    temporal: tuple[TemporalReference, ...] = ()
    context: dict | None = None

    @model_validator(mode="after")
    def unique_documents(self):
        if len({doc.id for doc in self.documents}) != len(self.documents):
            raise ValueError("IDs de documentos duplicados.")
        return self

    def domain(self) -> Case:
        return Case(self.id, self.category, self.publication, self.period, tuple(
            Document(**{**doc.model_dump(exclude={"temporal"}), "temporal": doc.temporal})
            for doc in self.documents
        ), self.temporal, self.context)


class JsonRepository:
    def __init__(self, root: Path = DATA):
        entries = TypeAdapter(list[CaseInput]).validate_json((root / "casos.json").read_bytes())
        self.cases = {entry.id: entry.domain() for entry in entries}
        if len(self.cases) != len(entries):
            raise ValueError("IDs de casos duplicados.")
        self.answers = TypeAdapter(dict[str, Gold]).validate_json((root / "gabaritos.json").read_bytes())
        self.manifest = TypeAdapter(list[str]).validate_json((root / "amostra.json").read_bytes())
        self.provenance = json.loads((root / 'proveniencia.json').read_text()) if (root / 'proveniencia.json').exists() else {}

    def provenance_for(self, case_id: str) -> dict | None:
        source = self.provenance.get(case_id)
        if source is None:
            return None
        # O histórico da checagem original pode revelar seu rótulo. A interface
        # recebe somente a referência de origem, sem esse rótulo ou contexto.
        return {key: source[key] for key in ['original_id', 'original_publication', 'original_speaker', 'source_url', 'adaptation']}

    def case(self, case_id: str) -> Case:
        return self.cases[case_id]

    def gold(self, case_id: str) -> Gold:
        return self.answers[case_id]

    def ids(self, all_cases: bool = False) -> list[str]:
        return list(self.cases) if all_cases else list(self.manifest)


class SyntheticRepository(JsonRepository):
    """Catálogo adaptado, mantendo leitura dos IDs históricos Sxxx e Cxxx."""

    def __init__(self):
        root = ACTIVE_SYNTHETIC
        super().__init__(root if root.exists() else DATA)
        self.history = {}

    def historical(self, case_id: str):
        root = DATA / 'sintetica_v2' if case_id.startswith('S') else DATA
        if root not in self.history:
            self.history[root] = JsonRepository(root)
        return self.history[root]

    def case(self, case_id: str) -> Case:
        if case_id not in self.cases and case_id.startswith(("C", "S")):
            return self.historical(case_id).case(case_id)
        return super().case(case_id)

    def gold(self, case_id: str) -> Gold:
        if case_id not in self.answers and case_id.startswith(("C", "S")):
            return self.historical(case_id).gold(case_id)
        return super().gold(case_id)
