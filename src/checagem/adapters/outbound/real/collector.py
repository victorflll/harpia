"""Coleta das fontes citadas em snapshots locais."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

import httpx
from pydantic import TypeAdapter
from trafilatura import extract

from checagem.domain import Case, Document, TemporalReference

from .repository import SourceReference
from .search import covers_event
from .temporal import extract_text, page_dates, source_temporal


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
