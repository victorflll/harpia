import json
import re
from collections import Counter
from dataclasses import replace

import httpx
import pytest
from typer.testing import CliRunner

from checagem.adapters.outbound.agents.bayesian import BayesianAgent
from checagem.adapters.inbound.cli import app
from checagem.adapters.outbound.repositories.json_files import JsonRepository
from checagem.adapters.outbound.llm.chat_client import ChatClient
from checagem.adapters.outbound.agents.language import LanguageAgent
from checagem.adapters.outbound.agents.neurosymbolic import NeuroSymbolicAgent
from checagem.adapters.outbound.agents.rules import RulesAgent
from checagem.application import AgentUnavailable, collect, decide, evaluate
from checagem.domain import Verdict
from checagem.domain.sampling import QUOTAS, sample


def test_corpus():
    repo = JsonRepository()
    assert len({repo.case(case_id).publication for case_id in repo.ids(True)}) == 100
    assert set(repo.ids(True)) == set(repo.answers)
    categories = {case_id: repo.case(case_id).category for case_id in repo.ids(True)}
    assert Counter(categories.values()) == {key: count * 10 for key, count in QUOTAS.items()}
    assert repo.ids() == sample(categories)
    assert Counter(categories[case_id] for case_id in repo.ids()) == QUOTAS
    for case_id in repo.ids(True):
        gold = repo.gold(case_id)
        assert gold.rationale
        assert set(gold.decisive) <= {doc.id for doc in repo.case(case_id).documents}
        if gold.verdict == Verdict.INSUFFICIENT:
            assert gold.missing
        if gold.verdict in (Verdict.SUPPORTED, Verdict.CONTRADICTED):
            assert gold.decisive


class FixtureLanguage:
    """Extrai o formato controlado da base para testar o pipeline sem API."""

    pattern = re.compile(r"([^,.]+?) registrou (.+?) de (\d+) (.+?) em (\d{4})\.")

    def __init__(self):
        self.calls = 0

    def facts(self, text, doc_id):
        for match in self.pattern.finditer(text):
            entity, metric, value, unit, period = match.groups()
            yield {"document": doc_id, "quote": match[0], "entity": entity.strip(),
                   "metric": metric, "period": period, "unit": unit, "value": int(value)}

    def complete(self, instructions, payload):
        self.calls += 1
        assert "category" not in payload
        assert all("signal" not in document for document in payload["documents"])
        claim = next(self.facts(payload["publication"], "alegacao"), None)
        if '"title": "Extraction"' in instructions:
            return {"kind": "fato" if claim else "opiniao", "claim": claim,
                    "facts": [fact for doc in payload["documents"]
                              for fact in self.facts(doc["text"], doc["id"])]}
        return {"claim": payload["publication"],
                "verdict": str(Verdict.INSUFFICIENT if claim else Verdict.OPINION),
                "rationale": "Parecer de teste.", "missing": [], "citations": []}


def agents_for_fixture(client):
    return {"regras": RulesAgent(), "bayes": BayesianAgent(),
            "llm": LanguageAgent(client), "neuro": NeuroSymbolicAgent(client)}


def test_evaluation_and_ablations():
    repo = JsonRepository()
    client = FixtureLanguage()
    report = evaluate(repo, agents_for_fixture(client))
    assert client.calls == 20
    assert report["resumo"]["completo"]["acertos"] == 10
    assert set(report["resumo"]) == {"completo", "sem_regras", "sem_bayes", "sem_llm", "sem_neuro"}
    assert report["resumo"]["sem_regras"]["acertos"] == 5
    assert report["resumo"]["sem_neuro"]["acertos"] == 5
    assert report["resumo"]["sem_bayes"]["acertos"] == 10
    assert report["resumo"]["sem_llm"]["acertos"] == 10
    conflicts = [row for row in report["rodadas"]["completo"] if row["categoria"] == "conflito"]
    assert len(conflicts) == 2
    assert all(row["divergencia"]["bayes"] == Verdict.SUPPORTED for row in conflicts)
    assert {row["divergencia"]["neuro"] for row in conflicts} == {Verdict.CONTRADICTED, Verdict.INSUFFICIENT}
    print(json.dumps(report["resumo"], ensure_ascii=False))


def test_comparable_context_and_rules():
    case = JsonRepository().case("C009")
    rules = RulesAgent().assess(case)
    assert rules.details["admissible"] == ["D3"]
    assert {row["regra"] for row in rules.details["trace"]} == {
        "admitir-primaria-vigente", "excluir-secundaria"
    }
    agent = NeuroSymbolicAgent(FixtureLanguage())
    opinion = agent.assess(case)
    assert opinion.verdict == Verdict.CONTRADICTED
    assert len([row for row in opinion.details["relations"] if row["document"] == "D3"]) == 1
    assert {"comparar-mesmo-contexto", "inferir-contradicao"} <= {
        row["regra"] for row in opinion.details["trace"]
    }
    previous = JsonRepository().case("C090")
    assert "excluir-periodo" in {row["regra"] for row in RulesAgent().assess(previous).details["trace"]}
    assert agent.assess(previous).verdict == Verdict.INSUFFICIENT


def test_disagreeing_primary_evidence_abstains():
    repo = JsonRepository()
    case = next(repo.case(i) for i in repo.ids(True)
                if repo.case(i).category == "ambiguo" and len(repo.case(i).documents) == 2)
    result = decide(case, collect(case, agents_for_fixture(FixtureLanguage())))
    assert result["veredito"] == Verdict.INSUFFICIENT
    assert {row["verdict"] for row in result["evidencias"]} == {Verdict.SUPPORTED, Verdict.CONTRADICTED}


def test_prior_when_evidence_missing():
    case = replace(JsonRepository().case("C009"), documents=())
    opinion = BayesianAgent().assess(case)
    assert opinion.details["observacoes"] == {}
    assert sum(opinion.details["posterior"].values()) == pytest.approx(1.0)
    assert opinion.details["posterior"][Verdict.SUPPORTED] == pytest.approx(0.34)


def test_invalid_citation():
    class BadCitation:
        def complete(self, instructions, payload):
            return {"claim": payload["publication"], "verdict": "sustentada", "rationale": "Teste.",
                    "missing": [], "citations": [{"document": "D1", "quote": "citação inventada"}]}

    with pytest.raises(AgentUnavailable, match="citação inválida"):
        LanguageAgent(BadCitation()).assess(JsonRepository().case("C009"))


def test_http_error_is_reported(monkeypatch):
    monkeypatch.setenv("CHECAGEM_API_URL", "https://example.invalid/v1")
    monkeypatch.setenv("CHECAGEM_API_KEY", "test")
    monkeypatch.setenv("CHECAGEM_MODELO", "test")
    transport = httpx.MockTransport(lambda request: httpx.Response(503))
    case = JsonRepository().case("C009")
    with httpx.Client(transport=transport) as http:
        agents = {"regras": RulesAgent(), "neuro": NeuroSymbolicAgent(ChatClient(http))}
        result = decide(case, collect(case, agents))
    assert result["veredito"] == Verdict.INSUFFICIENT
    assert result["agentes"]["neuro"].status == "indisponível"
    assert "503" in result["agentes"]["neuro"].rationale


def test_cli_without_api(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("CHECAGEM_API_KEY", raising=False)
    runner = CliRunner()
    case = runner.invoke(app, ["caso", "C009", "--json"])
    assert case.exit_code == 0
    assert json.loads(case.stdout)["agentes"]["neuro"]["status"] == "indisponível"
    evaluation = runner.invoke(app, ["avaliar"])
    assert evaluation.exit_code == 2


def test_supported_claim_outside_sample():
    repo = JsonRepository()
    case = next(repo.case(case_id) for case_id in repo.ids(True)
                if repo.gold(case_id).verdict == Verdict.SUPPORTED)
    result = decide(case, collect(case, agents_for_fixture(FixtureLanguage())))
    assert result["veredito"] == Verdict.SUPPORTED


def test_extraction_cannot_borrow_value_from_another_sentence():
    class SwappedValue(FixtureLanguage):
        def complete(self, instructions, payload):
            extraction = super().complete(instructions, payload)
            primary = next(doc for doc in payload["documents"] if doc["id"] == "D3")
            extraction["facts"] = [dict(extraction["claim"], document="D3", quote=primary["text"])]
            return extraction

    case = JsonRepository().case("C009")
    opinion = NeuroSymbolicAgent(SwappedValue()).assess(case)
    assert opinion.verdict == Verdict.INSUFFICIENT
    assert opinion.details["rejected"] == ["D3"]


def test_factual_verdict_requires_document_even_when_publication_is_cited():
    class PublicationCitation:
        verdict = Verdict.OPINION

        def complete(self, instructions, payload):
            return {"claim": payload["publication"], "verdict": self.verdict, "rationale": "Teste.",
                    "missing": [], "citations": [{"document": "alegacao", "quote": payload["publication"]}]}

    client = PublicationCitation()
    case = JsonRepository().case("C047")
    assert LanguageAgent(client).assess(case).verdict == Verdict.OPINION
    assert BayesianAgent().assess(case).verdict == Verdict.INSUFFICIENT
    client.verdict = Verdict.SUPPORTED
    with pytest.raises(AgentUnavailable, match="sem citação"):
        LanguageAgent(client).assess(case)


def test_extraction_resolves_source_name_to_document_id():
    class SourceNames(FixtureLanguage):
        def complete(self, instructions, payload):
            result = super().complete(instructions, payload)
            names = {document["id"]: document["origin"] for document in payload["documents"]}
            for fact in result["facts"]:
                fact["document"] = names[fact["document"]]
            return result

    opinion = NeuroSymbolicAgent(SourceNames()).assess(JsonRepository().case("C009"))
    assert opinion.verdict == Verdict.CONTRADICTED
    assert {row["document"] for row in opinion.details["relations"]} == {"D1", "D2", "D3"}



def test_assessment_accepts_publication_and_document_citations():
    class TwoSources:
        def complete(self, instructions, payload):
            return {"claim": payload["publication"], "verdict": "insuficiente",
                    "rationale": "O documento tem outro período.", "missing": [],
                    "citations": [{"document": "alegacao", "quote": payload["publication"]},
                                  {"document": "D1"}]}

    opinion = LanguageAgent(TwoSources()).assess(JsonRepository().case("C092"))
    assert opinion.verdict == Verdict.INSUFFICIENT
    assert [citation["document"] for citation in opinion.details["citations"]] == ["alegacao", "D1"]
