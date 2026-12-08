"""Adaptação das checagens publicadas para a base real."""
from dataclasses import asdict
import json
from pathlib import Path
import random
import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, TypeAdapter, model_validator

from checagem.domain import Verdict

from ..repositories.json_files import JsonRepository
from ..resources import DATA
from .temporal import extract_text

REAL_DATA = DATA / "real"
LABELS = {"Verdadeiro": Verdict.SUPPORTED, "Falso": Verdict.CONTRADICTED, "Impreciso": None}


class SourceReference(BaseModel):
    titulo: str
    url: str
    period: str = "não informado"
    version: Literal["vigente", "superada", "nao_verificada"] = "nao_verificada"
    kind: Literal["primaria", "secundaria"] | None = None
    # "checagem": link citado pela publicação; "busca": encontrado pela busca web.
    origem: Literal["checagem", "busca"] = "checagem"

    @model_validator(mode="after")
    def public_web_link(self):
        parts = urlsplit(self.url)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
            raise ValueError("Referência deve ser uma URL HTTP(S) sem credenciais.")
        return self


class PublishedCheck(BaseModel):
    id: int = Field(gt=0)
    frase: str = Field(min_length=1)
    veredito: str
    contexto: str = Field(min_length=1)
    fonte_url: str
    fontes: list[SourceReference]
    falante: str | None = None
    interlocutor: str | None = None
    tema: str | None = None
    resumo: str | None = None
    evento: dict | None = None
    checagem: dict | None = None


def real_sample(labels: dict[str, str], seed: int = 42, size: int = 10) -> list[str]:
    """Amostra proporcional por rótulo, com distribuição dos maiores restos."""
    size = min(size, len(labels))
    if not labels:
        return []
    groups = {label: sorted(key for key, value in labels.items() if value == label)
              for label in sorted(set(labels.values()))}
    quotas = {label: size * len(ids) // len(labels) for label, ids in groups.items()}
    remaining = size - sum(quotas.values())
    ranked = sorted(groups, key=lambda label: (-(size * len(groups[label]) % len(labels)), label))
    for label in ranked[:remaining]:
        quotas[label] += 1
    rng = random.Random(seed)
    selected = []
    for label, ids in groups.items():
        selected.extend(rng.sample(ids, quotas[label]))
    rng.shuffle(selected)
    return selected


def adapt(source: Path, destination: Path = REAL_DATA):
    rows = TypeAdapter(list[PublishedCheck]).validate_json(source.read_bytes())
    if len({row.id for row in rows}) != len(rows):
        raise ValueError("IDs duplicados na base real.")
    cases, answers, references = [], {}, {}
    for row in rows:
        if row.veredito not in LABELS:
            raise ValueError(f"Rótulo sem política de comparação: {row.veredito}")
        case_id = f"R{row.id:03}"
        years = set(re.findall(r"\b(?:19|20)\d{2}\b", row.frase))
        period = next(iter(years)) if len(years) == 1 else "não informado"
        evento = row.evento or {}
        participantes = evento.get("participantes", {})
        context = {
            "falante": participantes.get(row.falante, row.falante),
            "interlocutor": participantes.get(row.interlocutor, row.interlocutor),
            "evento": " · ".join(filter(None, (evento.get("nome"), evento.get("veiculo"), evento.get("data")))) or None,
            "data_do_evento": evento.get("data"),
            "participantes": list(participantes) or None,
            "tema": row.tema,
            "resumo_da_publicacao": row.resumo,
            "checagem_publicada_por": (row.checagem or {}).get("publicado_por"),
        }
        cases.append({"id": case_id, "category": "real", "publication": row.frase,
                      "period": period, "documents": [],
                      "temporal": [asdict(mention) for mention in extract_text(row.frase, "alegacao")],
                      "context": {key: value for key, value in context.items() if value} or None})
        answers[case_id] = {
            "verdict": LABELS[row.veredito], "rationale": row.contexto,
            "decisive": [], "missing": None, "source_label": row.veredito,
            "source_url": row.fonte_url,
        }
        references[case_id] = [reference.model_dump() for reference in row.fontes]
    manifest = real_sample({key: answer["source_label"] for key, answer in answers.items()})
    destination.mkdir(parents=True, exist_ok=True)
    for name, data in (("casos", cases), ("gabaritos", answers),
                       ("referencias", references), ("amostra", manifest)):
        (destination / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return len(cases)


class RealRepository(JsonRepository):
    def __init__(self, root: Path = REAL_DATA):
        super().__init__(root)
        self.references = TypeAdapter(dict[str, list[SourceReference]]).validate_json(
            (root / "referencias.json").read_bytes()
        )
        if set(self.references) != set(self.cases) or set(self.answers) != set(self.cases):
            raise ValueError("Referências, gabaritos e casos reais devem ter os mesmos IDs.")

    def sample(self, seed: int) -> list[str]:
        return real_sample({key: answer.source_label for key, answer in self.answers.items()}, seed)
