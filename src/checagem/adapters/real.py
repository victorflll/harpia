"""Adaptação de checagens publicadas e coleta independente das fontes citadas."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import random
import re
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from typing import Literal

import httpx
from pydantic import BaseModel, Field, TypeAdapter, model_validator
from trafilatura import extract

from ..domain import Case, Document, TemporalReference, Verdict
from .files import DATA, JsonRepository
from .temporal import extract_text, page_dates, source_temporal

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


# Sites de checagem publicam o veredito; trazê-los ao dossiê vazaria o gabarito.
FACT_CHECKERS = ("ranking.org.br", "aosfatos.org", "lupa.uol.com.br", "lupa.news", "boatos.org", "e-farsas.com",
                 "projetocomprova.com.br", "checamos.afp.com", "politifact.com", "factcheck.org", "snopes.com",
                 "debatometro.com.br", "verifiqueaverdade.com.br", "pentefinobrasil.app", "vitorpereira.ia.br")
CHECK_PATHS = ("fato-ou-fake", "checagem", "checamos", "verifica", "fact-check", "factcheck", "comprova",
               "debate", "selo=", "transcricao")


def clean_url(url: str) -> str:
    parts = urlsplit(url)
    query = [(key, value) for key, value in parse_qsl(parts.query) if not key.startswith("utm_")]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def blocked(url: str, event_date: str | None = None) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").removeprefix("www.")
    path = (parts.path + "?" + parts.query).lower()
    dates = []
    if event_date:
        year, month, day = event_date.split("-")
        dates = [f"{year}-{month}-{day}", f"{year}/{month}/{day}", f"{day}-{month}-{year}", f"{day}/{month}/{year}"]
    return (any(host == site or host.endswith("." + site) for site in FACT_CHECKERS)
            or any(word in host for word in ("check", "fake", "boato", "verifica"))
            or any(word in path for word in CHECK_PATHS) or any(date in path for date in dates))


def covers_event(text: str, names: list[str]) -> bool:
    """Página que fala do debate e cita os dois participantes: provável cobertura da fala checada."""
    lowered = text.lower()
    surnames = [name.split()[-1].lower() for name in names]
    return "debate" in lowered and len(surnames) > 1 and all(name in lowered for name in surnames)


SEARCH = """Você ajuda a montar o dossiê de uma checagem de fatos. Busque na web documentos que
permitam verificar cada parte da alegação: dados oficiais, leis, decisões, relatórios e
reportagens sobre os fatos mencionados. Use o context para saber quem falou e de quem fala.
Prefira fontes primárias (gov.br, leg.br, jus.br, IBGE, TCU) e veículos jornalísticos.
Não use agências ou seções de checagem de fatos nem matérias sobre o debate em que a frase
foi dita; queremos os fatos, não avaliações da fala. Liste as fontes encontradas."""


class SourceSearch:
    """Busca fontes extras uma vez por caso e guarda os links em cache."""

    def __init__(self, cache: Path = Path(".cache/checagem/buscas"), limit: int = 5):
        self.cache = cache
        self.limit = limit

    def discover(self, case: Case, cited: list[SourceReference], client=None, offline: bool = False) -> list[SourceReference]:
        target = self.cache / f"{case.id}.json"
        context = case.context or {}
        if target.exists():
            # O filtro vale também para buscas antigas em cache.
            return [item for item in TypeAdapter(list[SourceReference]).validate_json(target.read_bytes())
                    if not blocked(item.url, context.get("data_do_evento"))]
        if offline or client is None:
            return []
        query = json.dumps({"alegacao": case.publication, "context": context}, ensure_ascii=False)
        if context.get("data_do_evento"):
            query += f"\nUse fontes publicadas antes de {context['data_do_evento']}."
        seen = {clean_url(reference.url) for reference in cited}
        found = []
        for link in client.search(SEARCH, query):
            url = clean_url(link["url"])
            if url in seen or blocked(url, context.get("data_do_evento")):
                continue
            try:
                found.append(SourceReference(titulo=link["titulo"], url=url, origem="busca"))
            except ValueError:
                continue
            seen.add(url)
            if len(found) == self.limit:
                break
        self.cache.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps([item.model_dump() for item in found], ensure_ascii=False, indent=2))
        return found


def published_on(snapshot: dict) -> str | None:
    dates = [row["value"] for row in snapshot.get("temporal_metadata", [])
             if row.get("kind") == "publicacao" and row.get("status") == "explicito"]
    return dates[0][:10] if dates else None


class SourceCollector:
    """Snapshots locais com metadados explícitos ou desconhecidos."""

    def __init__(self, cache: Path = Path(".cache/checagem/fontes")):
        self.cache = cache

    def read(self, reference: SourceReference, client: httpx.Client, refresh: bool = False, offline: bool = False) -> dict:
        target = self.cache / (sha256(reference.url.encode()).hexdigest() + ".json")
        cached = {}
        if target.exists():
            try:
                cached = json.loads(target.read_text())
            except (ValueError, OSError):
                cached = {}
            if (
                cached.get("status") == "ok" and (not refresh or offline)
                or offline and cached.get("status") == "erro"
            ):
                return cached
        if offline:
            return {"url": reference.url, "titulo": reference.titulo, "status": "pendente",
                    "error": "Fonte ainda não coletada."}
        snapshot = {"url": reference.url, "titulo": reference.titulo,
                    "retrieved_at": datetime.now(timezone.utc).isoformat(), "text": ""}
        try:
            with client.stream("GET", reference.url) as response:
                response.raise_for_status()
                snapshot["final_url"] = str(response.url)
                if "html" not in response.headers.get("content-type", "").lower():
                    raise ValueError("Formato sem suporte nesta etapa. A coleta aceita páginas HTML.")
                chunks, length = [], 0
                for chunk in response.iter_bytes():
                    length += len(chunk)
                    if length > 2_000_000:
                        raise ValueError("Página excedeu o limite de 2 MB.")
                    chunks.append(chunk)
            content = b"".join(chunks)
            metadata = page_dates(content)
            text = extract(content, url=snapshot["final_url"], include_comments=False,
                           include_tables=True, favor_precision=True)
            if not text or len(text.strip()) < 150:
                raise ValueError("A página não forneceu um corpo de texto utilizável.")
            snapshot.update(status="ok", text=text[:20000], truncated=len(text) > 20000,
                            temporal_metadata=[asdict(mention) for mention in metadata])
        except httpx.HTTPStatusError as exc:
            snapshot.update(status="erro", error=f"Fonte retornou HTTP {exc.response.status_code}.")
        except (httpx.RequestError, ValueError) as exc:
            snapshot.update(status="erro", error=str(exc) or "Falha de conexão com a fonte.")
        if snapshot["status"] == "erro" and cached.get("status") == "ok":
            snapshot = {**cached, "refresh_error": snapshot["error"],
                        "refresh_failed_at": snapshot["retrieved_at"]}
        self.cache.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.cache, delete=False) as file:
            json.dump(snapshot, file, ensure_ascii=False)
            temporary = Path(file.name)
        temporary.replace(target)
        return snapshot

    def materialize(self, case: Case, references: list[SourceReference], refresh: bool = False,
                    client: httpx.Client | None = None, offline: bool = False) -> tuple[Case, list[dict]]:
        if client is None:
            with httpx.Client(timeout=15, follow_redirects=True,
                              headers={"User-Agent": "ChecagemAcademica/0.1"}) as http:
                return self.materialize(case, references, refresh, http, offline)
        cutoff = (case.context or {}).get("data_do_evento")
        with ThreadPoolExecutor(max_workers=4) as pool:
            snapshots = list(pool.map(lambda reference: self.read(reference, client, refresh, offline), references))
        documents = []
        for index, (reference, snapshot) in enumerate(zip(references, snapshots, strict=True), 1):
            snapshot["document"] = f"D{index}"
            metadata = TypeAdapter(tuple[TemporalReference, ...]).validate_python(
                snapshot.get("temporal_metadata", [])
            )
            temporal = source_temporal(snapshot.get("text", ""), reference.titulo, reference.url, metadata)
            if reference.period != "não informado":
                temporal += (TemporalReference("periodo_anotado", reference.period, reference.period,
                                               "anotacao", "periodo"),)
            snapshot["temporal"] = [asdict(mention) for mention in temporal]
            snapshot["origem"] = reference.origem
            published = published_on(snapshot)
            reason = None
            if snapshot["status"] == "ok" and reference.origem == "busca":
                if cutoff and published and published >= cutoff:
                    reason = f"Publicada em {published}, depois do evento; descartada."
                elif covers_event(snapshot.get("text", ""), (case.context or {}).get("participantes", [])):
                    reason = "Trata do debate em que a fala foi feita; descartada para não trazer avaliações da fala."
            if reason:
                # Cobertura do próprio evento pode conter o veredito da checagem.
                snapshot = snapshot | {"status": "descartada", "error": reason}
                snapshots[index - 1] = snapshot
            if snapshot["status"] != "ok":
                continue
            host = urlsplit(snapshot.get("final_url", snapshot["url"])).hostname or ""
            official = any(host.endswith("." + suffix) for suffix in ("gov.br", "leg.br", "jus.br"))
            # O domínio indica a origem, sem atestar vigência nem o período do conteúdo.
            documents.append(Document(
                id=snapshot["document"], origin=host, kind=reference.kind or ("primaria" if official else "secundaria"),
                period=reference.period, version=reference.version, text=snapshot["text"],
                url=snapshot["url"], retrieved_at=snapshot["retrieved_at"], temporal=temporal,
                found_by=reference.origem,
            ))
        reports = [{key: value for key, value in snapshot.items() if key != "text"} for snapshot in snapshots]
        return replace(case, documents=tuple(documents),
                       temporal=case.temporal or extract_text(case.publication, "alegacao")), reports
