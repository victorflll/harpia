"""Busca web de fontes extras, sem sites de checagem."""
import json
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import TypeAdapter

from checagem.domain import Case

from .repository import SourceReference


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
