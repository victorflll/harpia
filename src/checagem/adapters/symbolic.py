import clips

from ..domain import Case, Opinion, Verdict
from .files import DATA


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


class RulesAgent:
    def assess(self, case: Case) -> Opinion:
        real = case.category == "real"
        env = engine("fontes_reais.clp" if real else "admissibilidade.clp")
        for doc in case.documents:
            env.find_template("documento").assert_fact(
                id=doc.id, tipo=doc.kind, periodo=doc.period, alvo=case.period, versao=doc.version
            )
        env.run()
        admissible = sorted(fact["id"] for fact in env.facts() if fact.template.name == "admissivel")
        details = {"admissible": admissible, "trace": trace(env)}
        if real:
            details["warnings"] = [
                {"document": fact["id"], "message": fact["motivo"]}
                for fact in env.facts() if fact.template.name == "aviso"
            ]
        return Opinion(Verdict.INSUFFICIENT,
                       "Filtro de fontes disponíveis para análise." if real else "Filtro de admissibilidade documental.",
                       details)
