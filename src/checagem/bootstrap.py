"""Raiz de composição: o único módulo que conhece os adaptadores concretos.

Os adaptadores de entrada (CLI e web) pedem daqui o que precisam e só falam
com a aplicação pelas portas.
"""
import httpx

from .adapters.outbound.agents.bayesian import BayesianAgent
from .adapters.outbound.agents.language import LanguageAgent
from .adapters.outbound.agents.neurosymbolic import NeuroSymbolicAgent
from .adapters.outbound.agents.rules import RulesAgent
from .adapters.outbound.llm.chat_client import ChatClient
from .adapters.outbound.real.collector import SourceCollector
from .adapters.outbound.real.repository import RealRepository
from .adapters.outbound.real.search import SourceSearch
from .adapters.outbound.repositories.experiments import EXPERIMENT, read_experiment
from .adapters.outbound.repositories.json_files import CaseInput, SyntheticRepository
from .application import LLM, Agent
from .domain import Case


def chat_client(http: httpx.Client) -> ChatClient:
    return ChatClient(http)


def agents_for(client: LLM) -> dict[str, Agent]:
    return {"regras": RulesAgent(), "bayes": BayesianAgent(),
            "llm": LanguageAgent(client), "neuro": NeuroSymbolicAgent(client)}


def local_agents() -> dict[str, Agent]:
    """Agentes que rodam sem API, usados nas prévias do painel."""
    return {"regras": RulesAgent(), "bayes": BayesianAgent()}


def parse_case(raw: bytes) -> Case:
    return CaseInput.model_validate_json(raw).domain()


def report_run(repository) -> dict | None:
    return read_experiment(repository, EXPERIMENT)


synthetic_repository = SyntheticRepository
real_repository = RealRepository
source_collector = SourceCollector
source_search = SourceSearch
