import json

from pgmpy.factors.discrete import TabularCPD
from pgmpy.inference import VariableElimination
from pgmpy.models import DiscreteBayesianNetwork

from ..domain import Case, Opinion, Verdict
from .files import DATA

STATES = [Verdict.SUPPORTED, Verdict.CONTRADICTED, Verdict.INSUFFICIENT]


class BayesianAgent:
    def __init__(self):
        config = json.loads((DATA / "rede.json").read_text())
        model = DiscreteBayesianNetwork((("verdict", key) for key in config if key != "prior"))
        model.add_cpds(TabularCPD("verdict", 3, [[value] for value in config["prior"]]))
        for key in ("quality", "corroboration", "contradiction"):
            model.add_cpds(TabularCPD(key, 2, config[key], evidence=["verdict"], evidence_card=[3]))
        model.check_model()
        self.inference = VariableElimination(model)

    def posterior(self, observations: dict[str, int]) -> dict:
        result = self.inference.query(["verdict"], evidence=observations, show_progress=False)
        return dict(zip(STATES, map(float, result.values), strict=True))

    def assess(self, case: Case) -> Opinion:
        observations = {}
        if case.documents:
            observations["quality"] = int(not any(doc.kind == "primaria" for doc in case.documents))
        signals = [doc for doc in case.documents if doc.signal]
        if signals:
            observations["corroboration"] = int(len({doc.origin for doc in signals if doc.signal == "apoia"}) < 2)
            observations["contradiction"] = int(not any(doc.signal == "contraria" for doc in signals))
        probabilities = self.posterior(observations)
        impacts = {key: self.posterior({k: v for k, v in observations.items() if k != key})
                   for key in observations}
        verdict = max(probabilities, key=probabilities.__getitem__) if observations else Verdict.INSUFFICIENT
        rationale = ("Probabilidades atualizadas com os sinais do dossiê." if observations else
                     "Dossiê sem sinais observáveis. As barras mostram apenas as probabilidades iniciais.")
        return Opinion(verdict, rationale,
                       {"posterior": probabilities, "observacoes": observations,
                        "posterior_sem_cada_observacao": impacts})
