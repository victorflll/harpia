"""Camada de aplicação: casos de uso e portas."""
from .coordinator import decide, resolve_real, resolve_synthetic_independent
from .ports import LLM, Agent, AgentUnavailable, Repository
from .service import collect, compare_ablations, evaluate

__all__ = ["LLM", "Agent", "AgentUnavailable", "Repository", "collect", "compare_ablations", "decide",
           "evaluate", "resolve_real", "resolve_synthetic_independent"]
