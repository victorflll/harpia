from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Annotated, Literal
from secrets import randbelow

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..application import AgentUnavailable, collect, compare_ablations
from ..sampling import SEED, sample
from .bayesian import BayesianAgent
from .files import SyntheticRepository
from .experiments import EXPERIMENT, read_experiment
from .language import ChatClient
from .real import RealRepository, SourceCollector, SourceSearch
from .runtime import agents_for
from .symbolic import RulesAgent

STATIC = Path(__file__).with_name("static")
app = FastAPI(title="Harpia", docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.mount("/static", StaticFiles(directory=STATIC), name="static")
repository = SyntheticRepository()
real_repository = RealRepository()
source_collector = SourceCollector()
source_search = SourceSearch()
# Histórico append-only: cada análise vira uma linha; o painel usa a mais recente de cada caso.
RUNS = Path("resultados/analises.jsonl")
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
                             if base == "real" else "100 cenários fictícios adaptados de 100 alegações do debate. Amostra: 4 claros, 2 ambíguos, 2 com dados faltantes e 2 conflitos."),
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
    with httpx.Client(timeout=90) as http:
        client = ChatClient(http)
        if live and not client.configured:
            raise HTTPException(409, "Configure a credencial da API no arquivo .env.")
        if case.category == "real":
            cited = real_repository.references[case_id]
            try:
                found = source_search.discover(case, cited, client, offline=not live)
            except AgentUnavailable:
                found = []  # Sem busca, a análise segue só com os links citados.
            case, reports = source_collector.materialize(
                case, cited + found, refresh=collect_sources, offline=not (live or collect_sources),
            )
        agents = agents_for(client)
        if not live:
            agents = {name: agents[name] for name in ("regras", "bayes")}
        opinions = collect(case, agents)
    variants = compare_ablations(case, opinions) if live else {}
    return {
        "caso": asdict(case),
        "base": "real" if case.category == "real" else "sintetica",
        "coordenacao": "independente",
        "proveniencia": repository.provenance_for(case_id) if case.category != 'real' else None,
        "fontes": reports,
        "resultado": variants.get("completo"),
        "ablacoes": {
            name: {**{key: value for key, value in result.items() if key != "agentes"},
                   "bayes_posterior": result["agentes"]["bayes"].details.get("posterior") if "bayes" in result["agentes"] else None}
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
    result = jsonable_encoder(result_for(case_id, live=True))
    result["salvo_em"] = datetime.now(timezone.utc).isoformat()
    RUNS.parent.mkdir(parents=True, exist_ok=True)
    with RUNS.open("a", encoding="utf-8") as file:
        file.write(json.dumps(result, ensure_ascii=False) + "\n")
    return result


@app.get("/api/analises")
def saved_runs(base: BaseName = "sintetica"):
    """Análise mais recente de cada caso; as anteriores continuam no arquivo."""
    latest = {}
    if RUNS.exists():
        for line in RUNS.read_text(encoding="utf-8").splitlines():
            if line.strip():
                run = json.loads(line)
                if run.get("base") == base:
                    latest[run["caso"]["id"]] = run
    return latest


@app.get("/api/experimento")
def experiment():
    """Rodada do relatório, preservada mesmo depois de reanálises pelo painel."""
    try:
        result = read_experiment(repository, EXPERIMENT)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    if result:
        with httpx.Client() as http:
            configured = ChatClient(http).configured
        for run in result["casos"].values():
            run["api_configurada"] = configured
    return result


@app.get("/api/gabaritos")
def answers(base: BaseName = "sintetica"):
    repo = selected_repository(base)
    return {key: repo.gold(key).source_label or repo.gold(key).verdict for key in repo.ids(True)}


@app.post("/api/casos/{case_id}/fontes")
def sources(case_id: str, x_checagem_local: Annotated[str | None, Header()] = None):
    if x_checagem_local != "1":
        raise HTTPException(403, "Requisição fora do painel local.")
    return result_for(case_id, live=False, collect_sources=True)
