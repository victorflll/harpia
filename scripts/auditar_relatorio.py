"""Confere agentes, coordenação e ablações usando os registros, sem acessar a API."""
from collections import Counter
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import json
import math
from pathlib import Path

from checagem.adapters.outbound.agents.bayesian import BayesianAgent
from checagem.adapters.outbound.repositories.json_files import JsonRepository
from checagem.adapters.outbound.agents.language import LanguageAgent
from checagem.adapters.outbound.agents.neurosymbolic import NeuroSymbolicAgent
from checagem.adapters.outbound.agents.rules import RulesAgent
from checagem.application import collect, compare_ablations

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "resultados/aurora_dossies_100_2026-12-07"


def normalized(value):
    return json.loads(json.dumps(value, ensure_ascii=False))


def equal(left, right, path=""):
    if isinstance(left, float) and isinstance(right, (float, int)):
        assert math.isclose(left, right, rel_tol=1e-12, abs_tol=1e-12), path
    elif isinstance(left, dict):
        assert set(left) == set(right), path
        for key in left:
            equal(left[key], right[key], f"{path}/{key}")
    elif isinstance(left, list):
        assert len(left) == len(right), path
        for index, (a, b) in enumerate(zip(left, right)):
            equal(a, b, f"{path}/{index}")
    else:
        assert left == right, (path, left, right)


class RecordedClient:
    """Reapresenta as duas respostas originais às mesmas instruções e entrada.

    Os esquemas distintos identificam as respostas no registro concorrente.
    Uma associação ambígua interrompe a auditoria, sem selecionar respostas.
    """
    def __init__(self, record):
        self.record = record
        self.responses = {}
        for response in record["respostas_http"]:
            body = json.loads(response["escolhas"][0]["message"]["content"])
            task = "neuro" if "kind" in body else "llm"
            assert task not in self.responses, record["id"]
            self.responses[task] = body
        assert set(self.responses) == {"llm", "neuro"}

    def complete(self, instructions, payload):
        task = "neuro" if '"title": "Extraction"' in instructions else "llm"
        matches = [call for call in self.record["chamadas"]
                   if call["instrucoes"] == instructions and call["payload"] == normalized(payload)]
        assert len(matches) == 1, (self.record["id"], task, "Instruções ou entrada modificadas")
        assert "category" not in payload
        assert all(not {"signal", "reliability", "independence_group"} & doc.keys()
                   for doc in payload["documents"])
        return deepcopy(self.responses[task])


def main():
    raw = (RUN / "avaliacao.json").read_bytes()
    bundle = json.loads(raw)
    repository = JsonRepository(RUN / "entradas")
    records = bundle["casos"]
    assert len(records) == len(repository.ids(True)) == 100
    decisions = 0
    for record in records:
        case = repository.case(record["id"])
        assert normalized(asdict(case)) == record["caso"]
        gold = repository.gold(case.id)
        assert normalized(asdict(gold)) == record["gabarito"]
        assert all(doc_id in {d.id for d in case.documents} for doc_id in gold.decisive)
        if gold.verdict == "evidência insuficiente":
            assert gold.missing
        client = RecordedClient(record)
        agents = {"regras": RulesAgent(), "bayes": BayesianAgent(),
                  "llm": LanguageAgent(client), "neuro": NeuroSymbolicAgent(client)}
        opinions = collect(case, agents)
        equal(normalized({name: asdict(op) for name, op in opinions.items()}), record["agentes"], case.id)
        assert not opinions["bayes"].details["upstream_agents"]
        for variant, result in compare_ablations(case, opinions).items():
            assert all(op is opinions[name] for name, op in result["agentes"].items())
            expected = record["configuracoes"][variant]
            for key in ["veredito", "justificativa", "evidencias", "avisos", "divergencia", "arbitragem", "rota"]:
                equal(normalized(result[key]), expected[key], f"{case.id}/{variant}/{key}")
            decisions += 1
    sample_conflicts = [r["id"] for r in records if r["id"] in repository.ids()
                        and r["categoria"] == "conflito" and r["configuracoes"]["completo"]["divergencia"]]
    summary = {"registro_sha256": sha256(raw).hexdigest(), "casos": len(records),
               "pareceres_reconstruidos": 4 * len(records), "decisoes_conferidas": decisions,
               "chamadas_api_novas": 0, "respostas_neurais_originais_reapresentadas": 2 * len(records),
               "distribuicao": dict(Counter(r["categoria"] for r in records)),
               "conflitos_na_amostra": sorted(sample_conflicts),
               "conflitos_planejados_na_amostra": sorted(r['id'] for r in records if r['id'] in repository.ids() and r['categoria'] == 'conflito'),
               "entradas_e_instrucoes_identicas": True, "pareceres_mantidos_identicos": True}
    (ROOT / "report/Tabelas/auditoria.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
