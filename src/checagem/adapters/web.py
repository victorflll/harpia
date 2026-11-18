from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Literal
from secrets import randbelow

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..application import collect, compare_ablations
from ..sampling import SEED, sample
from .bayesian import BayesianAgent
from .files import JsonRepository
from .language import ChatClient
from .real import RealRepository, SourceCollector
from .runtime import agents_for
from .symbolic import RulesAgent

STATIC = Path(__file__).with_name("static")
app = FastAPI(title="Harpia", docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.mount("/static", StaticFiles(directory=STATIC), name="static")
repository = JsonRepository()
real_repository = RealRepository()
source_collector = SourceCollector()
BaseName = Literal["sintetica", "real"]


def selected_repository(base: BaseName):
    return real_repository if base == "real" else repository


def repository_for_id(case_id: str):
    return real_repository if case_id.startswith("R") else repository


def local_case(case):
    if case.category == "real":
        return source_collector.materialize(case, real_repository.references[case.id], offline=True)[0]
    return case


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/casos")
def cases(sortear: bool = False, base: BaseName = "sintetica"):
    repo = selected_repository(base)
    catalog = [repo.case(key) for key in repo.ids(True)]
    seed = randbelow(2**32) if sortear else SEED
    if sortear:
        selected = repo.sample(seed) if base == "real" else sample({case.id: case.category for case in catalog}, seed)
    else:
        selected = repo.ids()
    local = {"regras": RulesAgent(), "bayes": BayesianAgent()}
    with httpx.Client() as http:
        configured = ChatClient(http).configured
    return {
        "api_configurada": configured,
        "base": base,
        "descricao_amostra": ("Amostra proporcional aos rótulos da publicação: 6 verdadeiros, 1 falso e 3 imprecisos."
                             if base == "real" else "Amostra estratificada: 4 claros, 2 ambíguos, 2 com dados faltantes e 2 conflitos."),
        "previas": {key: collect(local_case(repo.case(key)), local) for key in selected},
        "amostra": selected,
        "semente": seed,
        "casos": [
            {"id": case.id, "category": case.category, "publication": case.publication}
            for case in catalog
        ],
    }


def get_case(case_id: str):
    try:
        return repository_for_id(case_id).case(case_id)
    except KeyError as exc:
        raise HTTPException(404, "Caso não encontrado.") from exc


def result_for(case_id: str, live: bool, collect_sources: bool = False):
    case = get_case(case_id)
    reports = []
    if case.category == "real":
        case, reports = source_collector.materialize(
            case, real_repository.references[case_id], refresh=collect_sources,
            offline=not (live or collect_sources),
        )
    with httpx.Client(timeout=90) as http:
        client = ChatClient(http)
        if live and not client.configured:
            raise HTTPException(409, "Configure a credencial da API no arquivo .env.")
        agents = agents_for(client)
        if not live:
            agents = {name: agents[name] for name in ("regras", "bayes")}
        opinions = collect(case, agents)
    variants = compare_ablations(case, opinions) if live else {}
    return {
        "caso": asdict(case),
        "base": "real" if case.category == "real" else "sintetica",
        "fontes": reports,
        "resultado": variants.get("completo"),
        "ablacoes": {
            name: {"veredito": result["veredito"], "justificativa": result["justificativa"]}
            for name, result in variants.items()
        },
        "agentes": opinions,
        "gabarito": asdict(repository_for_id(case_id).gold(case_id)),
        "api_configurada": client.configured,
        "modelos": sorted(client.models_used),
    }


@app.get("/api/casos/{case_id}")
def preview(case_id: str):
    return result_for(case_id, live=False)


@app.post("/api/casos/{case_id}/analisar")
def analyze(case_id: str, x_checagem_local: Annotated[str | None, Header()] = None):
    if x_checagem_local != "1":
        raise HTTPException(403, "Requisição fora do painel local.")
    return result_for(case_id, live=True)


@app.get("/api/gabaritos")
def answers(base: BaseName = "sintetica"):
    repo = selected_repository(base)
    return {key: repo.gold(key).source_label or repo.gold(key).verdict for key in repo.ids(True)}


@app.post("/api/casos/{case_id}/fontes")
def sources(case_id: str, x_checagem_local: Annotated[str | None, Header()] = None):
    if x_checagem_local != "1":
        raise HTTPException(403, "Requisição fora do painel local.")
    return result_for(case_id, live=False, collect_sources=True)
