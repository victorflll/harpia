"""Motor CLIPS compartilhado pelos agentes de regras e neuro-simbólico."""
import clips

from .resources import DATA


def engine(filename: str) -> clips.Environment:
    env = clips.Environment()
    env.load(str(DATA / filename))
    return env


def trace(env: clips.Environment) -> list[dict]:
    return sorted(
        ({"regra": str(fact["regra"]), "documento": fact["id"]}
         for fact in env.facts() if fact.template.name == "rastro"),
        key=lambda row: (row["documento"], row["regra"]),
    )
