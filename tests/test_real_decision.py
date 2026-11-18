from dataclasses import replace

import pytest

from checagem.adapters.language import NeuroSymbolicAgent
from checagem.adapters.symbolic import RulesAgent
from checagem.application import compare_ablations, decide
from checagem.domain import Case, Document, Opinion, Verdict


def real_case(kind="secundaria"):
    return Case("R900", "real", "A escola abriu novas salas.", "não informado", (
        Document("D1", "Fonte", kind, "não informado", "nao_verificada",
                 "A escola inaugurou duas salas para receber novas turmas."),
    ))


def llm_opinion(case, verdict=Verdict.SUPPORTED):
    return Opinion(verdict, "A inauguração descrita fundamenta a alegação.", {
        "claim": case.publication,
        "citations": [{"document": "D1", "quote": case.documents[0].text}],
    })


@pytest.mark.parametrize("kind", ["primaria", "secundaria"])
@pytest.mark.parametrize("verdict", [Verdict.SUPPORTED, Verdict.CONTRADICTED])
def test_unknown_metadata_and_unsupported_numeric_extraction_do_not_force_abstention(kind, verdict):
    case = real_case(kind)
    opinions = {
        "regras": RulesAgent().assess(case),
        "llm": llm_opinion(case, verdict),
        "neuro": Opinion(Verdict.INSUFFICIENT, "Alegação fora do comparador numérico."),
    }
    result = decide(case, opinions)
    assert result["veredito"] == verdict
    assert result["avisos"]
    assert result["evidencias"][0]["document"] == "D1"
    assert "inauguração" in result["justificativa"]
    variants = compare_ablations(case, opinions)
    assert variants["sem_neuro"]["veredito"] == verdict
    assert variants["sem_llm"]["veredito"] == Verdict.INSUFFICIENT


@pytest.mark.parametrize("document", [
    Document("D1", "Fonte", "primaria", "2020", "superada", "Conteúdo"),
    Document("D1", "Fonte", "primaria", "2019", "vigente", "Conteúdo"),
])
def test_explicit_document_conflicts_are_still_excluded(document):
    case = replace(real_case(), period="2020", documents=(document,))
    rules = RulesAgent().assess(case)
    assert rules.details["admissible"] == []
    result = decide(case, {"regras": rules, "llm": llm_opinion(case)})
    assert result["veredito"] == Verdict.INSUFFICIENT
    assert not result["evidencias"]


def test_probability_and_unknown_metadata_alone_cannot_decide():
    case = real_case()
    result = decide(case, {"regras": RulesAgent().assess(case),
                           "bayes": Opinion(Verdict.SUPPORTED, "Posterior alto.")})
    assert result["veredito"] == Verdict.INSUFFICIENT


@pytest.mark.parametrize("citation", [
    {"document": "D9", "quote": "Documento inexistente"},
    {"document": "D1", "quote": "Trecho inventado"},
    {"document": "alegacao", "quote": "A escola abriu novas salas."},
])
def test_unusable_citations_cannot_support_a_categorical_decision(citation):
    case = real_case()
    opinion = Opinion(Verdict.SUPPORTED, "Parecer", {"citations": [citation]})
    assert decide(case, {"llm": opinion})["veredito"] == Verdict.INSUFFICIENT


def test_primary_numeric_comparison_has_priority_over_conflicting_language_opinion():
    case = real_case("primaria")
    relation = {"document": "D1", "quote": case.documents[0].text, "verdict": Verdict.CONTRADICTED}
    opinions = {"regras": RulesAgent().assess(case),
                "llm": llm_opinion(case),
                "neuro": Opinion(Verdict.CONTRADICTED, "Comparação", {"relations": [relation]})}
    result = decide(case, opinions)
    assert result["veredito"] == Verdict.CONTRADICTED
    assert "fonte primária" in result["justificativa"]
    assert result["divergencia"]


def test_unresolved_secondary_comparison_conflict_abstains():
    case = real_case("secundaria")
    relation = {"document": "D1", "quote": case.documents[0].text, "verdict": Verdict.CONTRADICTED}
    opinions = {"llm": llm_opinion(case),
                "neuro": Opinion(Verdict.CONTRADICTED, "Comparação", {"relations": [relation]})}
    result = decide(case, opinions)
    assert result["veredito"] == Verdict.INSUFFICIENT
    assert len(result["evidencias"]) == 2


def test_numeric_agent_uses_literal_year_when_real_document_metadata_is_unknown():
    claim = "Escola Cedro registrou salas entregues de 135 salas em 2021."
    quote = "Escola Cedro registrou salas entregues de 133 salas em 2021."
    case = Case("R901", "real", claim, "2021", (
        Document("D1", "Fonte", "primaria", "não informado", "nao_verificada", quote),
    ))

    class Extraction:
        def complete(self, instructions, payload):
            common = {"entity": "Escola Cedro", "metric": "salas entregues", "period": "2021", "unit": "salas"}
            return {"kind": "fato",
                    "claim": {**common, "document": "alegacao", "quote": claim, "value": 135},
                    "facts": [{**common, "document": "D1", "quote": quote, "value": 133}]}

    neuro = NeuroSymbolicAgent(Extraction()).assess(case)
    assert neuro.verdict == Verdict.CONTRADICTED
    assert neuro.details["relations"]
    assert decide(case, {"regras": RulesAgent().assess(case), "neuro": neuro})["veredito"] == Verdict.CONTRADICTED


def test_abstention_preserves_the_documental_reason_and_considered_sources():
    case = real_case()
    opinion = llm_opinion(case, Verdict.INSUFFICIENT)
    opinion = replace(opinion, rationale="O documento não identifica a escola mencionada.")
    result = decide(case, {"regras": RulesAgent().assess(case), "llm": opinion})
    assert result["veredito"] == Verdict.INSUFFICIENT
    assert result["justificativa"] == opinion.rationale
    assert result["evidencias"][0]["document"] == "D1"
