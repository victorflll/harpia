from dataclasses import replace

import pytest

from checagem.adapters.outbound.agents.neurosymbolic import NeuroSymbolicAgent
from checagem.adapters.outbound.agents.rules import RulesAgent
from checagem.application import collect, compare_ablations, decide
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
                    "claim": {**common, "document": "alegacao", "quote": claim, "value": 135, "value_text": "135"},
                    "facts": [{**common, "document": "D1", "quote": quote, "value": 133, "value_text": "133"}]}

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


def test_parse_number_reads_abbreviations_and_rounding():
    from checagem.adapters.outbound.agents.neurosymbolic import parse_number
    assert parse_number("6 mil") == (6000, 500)
    assert parse_number("8,6 mil") == (8600, 50)
    assert parse_number("52,9%") == (52.9, 0.05)
    assert parse_number("33 milhões") == (33_000_000, 500_000)
    assert parse_number("11.000") == (11000, 0)
    assert parse_number("muitas") is None


def numeric_case(document_text):
    claim = "Nós herdamos 6 mil obras paradas."
    return Case("R902", "real", claim, "não informado", (
        Document("D1", "tcu.gov.br", "primaria", "não informado", "nao_verificada", document_text),
    ))


class AbbreviatedExtraction:
    def __init__(self, observed):
        self.observed = observed

    def complete(self, instructions, payload):
        common = {"entity": "Brasil", "metric": "obras paradas", "unit": "obras"}
        value_text, value = self.observed
        quote = payload["documents"][0]["text"]
        return {"kind": "fato",
                "claim": {**common, "document": "alegacao", "quote": payload["publication"], "period": "2023",
                          "period_inferred": True, "value": 6000, "value_text": "6 mil"},
                "facts": [{**common, "document": "D1", "quote": quote, "period": "2023",
                           "value": value, "value_text": value_text}]}


def test_abbreviated_claim_uses_rounding_tolerance_and_inferred_year():
    supported = numeric_case("Em 2023 o país tinha 6.120 obras paradas, segundo o tribunal.")
    neuro = NeuroSymbolicAgent(AbbreviatedExtraction(("6.120", 6120))).assess(supported)
    assert neuro.verdict == Verdict.SUPPORTED
    contradicted = numeric_case("Em 2023 o país tinha 8,6 mil obras paradas, segundo o tribunal.")
    neuro = NeuroSymbolicAgent(AbbreviatedExtraction(("8,6 mil", 8600))).assess(contradicted)
    assert neuro.verdict == Verdict.CONTRADICTED


def test_document_fact_without_written_year_is_rejected():
    case = numeric_case("O país tinha 8,6 mil obras paradas, segundo o tribunal.")
    neuro = NeuroSymbolicAgent(AbbreviatedExtraction(("8,6 mil", 8600))).assess(case)
    assert neuro.verdict == Verdict.INSUFFICIENT and neuro.details["rejected"] == ["D1"]


def test_qualitative_real_claim_is_not_a_vote():
    class Qualitative:
        def complete(self, instructions, payload):
            return {"kind": "indeterminado", "claim": None, "facts": []}

    neuro = NeuroSymbolicAgent(Qualitative()).assess(numeric_case("Texto qualquer."))
    assert neuro.status == "não se aplica"
    assert collect(numeric_case("x"), {"neuro": NeuroSymbolicAgent(Qualitative())})["neuro"].status == "não se aplica"


def test_real_rules_exclude_late_unrelated_and_off_period_sources():
    from checagem.domain import TemporalReference as T

    def doc(doc_id, text, found_by="busca", publication=None, years=()):
        temporal = tuple(T("periodo_dados", year, year, "texto_fonte", "ano") for year in years)
        if publication:
            temporal += (T("publicacao", publication, publication, "metadados_html", "dia"),)
        return Document(doc_id, "site", "secundaria", "não informado", "nao_verificada", text,
                        temporal=temporal, found_by=found_by)

    claim = "Em 2023 o governo entregou 40 institutos federais novos."
    case = Case("R903", "real", claim, "2023", (
        doc("D1", "Os institutos federais novos foram entregues em 2023.", publication="2024-03-12", years=("2023",)),
        doc("D2", "Os institutos federais entregues no debate de ontem.", publication="2026-10-24", years=("2023",)),
        doc("D3", "Receita de bolo de cenoura com cobertura.", publication="2024-01-01", years=("2023",)),
        doc("D4", "Os institutos federais novos de 2010.", publication="2011-01-01", years=("2010",)),
        doc("D5", "Bolo de cenoura.", found_by="checagem"),
    ), (T("periodo_dados", "2023", "2023", "alegacao", "ano"),),
        {"data_do_evento": "2026-10-23", "resumo_da_publicacao": "Afirma que entregou institutos federais."})
    rules = RulesAgent().assess(case)
    assert rules.details["admissible"] == ["D1", "D5"]
    fired = {(row["documento"], row["regra"]) for row in rules.details["trace"]}
    assert ("D2", "excluir-publicacao-posterior") in fired
    assert ("D3", "excluir-busca-sem-relacao") in fired
    assert ("D4", "excluir-anos-citados-incompativeis") in fired
    assert {row["document"] for row in rules.details["excluded"]} == {"D2", "D3", "D4"}


def test_real_claim_extraction_without_period_is_not_a_vote():
    class NoPeriod(AbbreviatedExtraction):
        def complete(self, instructions, payload):
            result = super().complete(instructions, payload)
            result["claim"].update(period="não informado", period_inferred=False)
            return result

    neuro = NeuroSymbolicAgent(NoPeriod(("6.120", 6120))).assess(numeric_case("Em 2023 havia 6.120 obras paradas."))
    assert neuro.status == "não se aplica" and neuro.details["rejected"] == ["alegacao"]
