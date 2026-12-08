"""Portas: o que a aplicação espera do mundo externo."""
from typing import Protocol

from checagem.domain import Case, Gold, Opinion

class Repository(Protocol):
    def case(self, case_id: str) -> Case: ...
    def gold(self, case_id: str) -> Gold: ...
    def ids(self, all_cases: bool = False) -> list[str]: ...


class Agent(Protocol):
    def assess(self, case: Case) -> Opinion: ...


class LLM(Protocol):
    def complete(self, instructions: str, payload: dict) -> dict: ...


class AgentUnavailable(Exception):
    pass
