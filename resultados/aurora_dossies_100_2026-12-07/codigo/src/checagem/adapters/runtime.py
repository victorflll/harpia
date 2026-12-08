from .bayesian import BayesianAgent
from .language import ChatClient, LanguageAgent, NeuroSymbolicAgent
from .symbolic import RulesAgent


def agents_for(client: ChatClient) -> dict:
    return {"regras": RulesAgent(), "bayes": BayesianAgent(),
            "llm": LanguageAgent(client), "neuro": NeuroSymbolicAgent(client)}
