from collections import Counter
import json

import httpx
from fastapi.testclient import TestClient

from checagem.adapters.outbound.agents.language import LanguageAgent
from checagem.adapters.outbound.real.repository import RealRepository, SourceReference, adapt
from checagem.adapters.outbound.real.collector import SourceCollector
from checagem.adapters.outbound.agents.rules import RulesAgent
from checagem.adapters.inbound.web import app
from checagem.domain import Case, Verdict


def test_real_import_preserves_labels_and_keeps_answers_separate():
    repo = RealRepository()
    assert len(repo.ids(True)) == 137
    labels = {key: repo.gold(key).source_label for key in repo.ids(True)}
    assert Counter(labels.values()) == {"Verdadeiro": 76, "Falso": 14, "Impreciso": 47}
    assert Counter(labels[key] for key in repo.ids()) == {"Verdadeiro": 6, "Falso": 1, "Impreciso": 3}
    assert repo.sample(42) == repo.ids()
    assert repo.sample(123) != repo.ids()
    assert repo.gold("R001").verdict == Verdict.CONTRADICTED
    assert all(repo.gold(key).verdict is None for key, label in labels.items() if label == "Impreciso")
    assert all(not repo.case(key).documents for key in repo.ids(True))

    class Capture:
        def complete(self, instructions, payload):
            assert "rationale" not in payload and "source_label" not in payload
            assert repo.gold("R001").rationale not in json.dumps(payload, ensure_ascii=False)
            return {"claim": payload["publication"], "verdict": "insuficiente",
                    "rationale": "Faltam fontes", "missing": [], "citations": []}

    assert LanguageAgent(Capture()).assess(repo.case("R001")).verdict == Verdict.INSUFFICIENT


def test_import_rejects_unknown_label_and_duplicate_ids(tmp_path):
    rows = [{"id": 1, "frase": "Alegação", "veredito": "inventado",
             "contexto": "Explicação", "fonte_url": "https://example.org/check", "fontes": []}]
    path = tmp_path / "entrada.json"
    path.write_text(json.dumps(rows))
    import pytest

    with pytest.raises(ValueError, match="Rótulo sem política"):
        adapt(path, tmp_path / "saida")
    rows[0]["veredito"] = "Falso"
    path.write_text(json.dumps(rows * 2))
    with pytest.raises(ValueError, match="IDs duplicados"):
        adapt(path, tmp_path / "saida")


def test_source_snapshots_cache_failures_and_admissibility(tmp_path):
    paragraph = ("O relatório descreve os pagamentos registrados pelo órgão no exercício financeiro. "
                 "A comparação exige identificar o período e a unidade dos valores informados. ") * 12
    html = f"<html><body><main><article><h1>Relatório público</h1><p>{paragraph}</p></article></main></body></html>"
    calls = []

    def respond(request):
        calls.append(str(request.url))
        if request.url.path == "/blocked":
            return httpx.Response(403)
        if request.url.path == "/pdf":
            return httpx.Response(200, content=b"pdf", headers={"content-type": "application/pdf"})
        return httpx.Response(200, text=html, headers={"content-type": "text/html"})

    references = [SourceReference(titulo="Relatório", url="https://orgao.gov.br/article"),
                  SourceReference(titulo="Bloqueada", url="https://example.org/blocked"),
                  SourceReference(titulo="PDF", url="https://example.org/pdf")]
    collector = SourceCollector(tmp_path / "cache")
    case = Case("R900", "real", "O órgão pagou 100 reais em 2020.", "2020", ())
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        empty, pending = collector.materialize(case, references, client=client, offline=True)
        assert not empty.documents and all(source["status"] == "pendente" for source in pending)
        assert not calls
        loaded, reports = collector.materialize(case, references, client=client)
        assert len(loaded.documents) == 1
        assert [source["status"] for source in reports] == ["ok", "erro", "erro"]
        assert "403" in reports[1]["error"]
        assert all("text" not in source for source in reports)
        assert loaded.documents[0].kind == "primaria"
        assert loaded.documents[0].version == "nao_verificada"
        assert loaded.documents[0].period == "não informado"
        assert RulesAgent().assess(loaded).details["admissible"] == ["D1"]
        assert RulesAgent().assess(loaded).details["warnings"]
        offline, _ = collector.materialize(case, references, client=client, offline=True)
        assert offline.documents == loaded.documents
        assert len(calls) == 3
        reviewed = references[0].model_copy(update={"period": "2020", "version": "vigente", "kind": "primaria"})
        checked, _ = collector.materialize(case, [reviewed], client=client, offline=True)
        assert RulesAgent().assess(checked).details["admissible"] == ["D1"]


def test_real_catalog_and_source_action_without_api(monkeypatch, tmp_path):
    from checagem.adapters.inbound import web

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("CHECAGEM_API_KEY", raising=False)
    monkeypatch.setattr(web, "source_collector", SourceCollector(tmp_path / "cache"))

    def mocked_materialize(case, references, **kwargs):
        return case, [{"document": "D1", "status": "erro", "error": "Fonte retornou HTTP 403.",
                       "url": "https://example.org", "titulo": "Fonte"}]

    with TestClient(app, base_url="http://localhost") as client:
        catalog = client.get("/api/casos?base=real").json()
        assert len(catalog["casos"]) == 137
        assert len(catalog["amostra"]) == 10
        assert set(catalog["previas"]) == set(catalog["amostra"])
        answers = client.get("/api/gabaritos?base=real").json()
        assert answers["R001"] == "Falso" and "Impreciso" in answers.values()
        assert client.get("/api/casos?base=outra").status_code == 422
        preview = client.get("/api/casos/R001").json()
        assert preview["base"] == "real" and preview["gabarito"]["source_label"] == "Falso"
        assert all(source["status"] == "pendente" for source in preview["fontes"])
        assert client.post("/api/casos/R001/fontes").status_code == 403
        monkeypatch.setattr(web.source_collector, "materialize", mocked_materialize)
        result = client.post("/api/casos/R001/fontes", headers={"X-Checagem-Local": "1"}).json()
        assert result["fontes"][0]["status"] == "erro"
        assert result["resultado"] is None


def test_real_language_citations_show_original_documents():
    from dataclasses import replace
    import pytest
    from checagem.application import AgentUnavailable
    from checagem.domain import Document

    case = replace(RealRepository().case("R003"), documents=(
        Document("D1", "Fonte", "secundaria", "não informado", "nao_verificada",
                 "Texto independente coletado da fonte citada."),
    ))

    class ReferenceOnly:
        document = "D1"

        def complete(self, instructions, payload):
            assert "Não gere trechos." in instructions
            return {"claim": payload["publication"], "verdict": "insuficiente",
                    "rationale": "O período precisa ser esclarecido.", "missing": [],
                    "citations": [{"document": self.document}]}

    client = ReferenceOnly()
    opinion = LanguageAgent(client).assess(case)
    assert opinion.details["citations"][0]["quote"] == case.documents[0].text
    client.document = "inexistente"
    with pytest.raises(AgentUnavailable, match="citação inválida"):
        LanguageAgent(client).assess(case)


def test_real_cases_carry_speech_context_without_answers():
    repo = RealRepository()
    context = repo.case("R042").context
    assert context["falante"].startswith("Luiz Inácio Lula da Silva")
    assert "filho do ex-presidente Jair Bolsonaro" in context["interlocutor"]
    assert "TV Globo" in context["evento"]
    speakers = Counter(repo.case(key).context["falante"].split(",")[0] for key in repo.ids(True))
    assert speakers == {"Luiz Inácio Lula da Silva": 63, "Flávio Bolsonaro": 74}
    for key in repo.ids(True):
        text = json.dumps(repo.case(key).context, ensure_ascii=False)
        assert repo.gold(key).rationale not in text and repo.gold(key).source_label not in text


def test_search_drops_fact_checkers_and_cited_links(tmp_path):
    from checagem.adapters.outbound.real.search import SourceSearch, blocked, covers_event

    assert blocked("https://www.aosfatos.org/noticias/x/")
    assert blocked("https://g1.globo.com/fato-ou-fake/noticia/x.ghtml")
    assert not blocked("https://www.gov.br/cnj/pt-br/resolucao-213")
    assert blocked("https://www.debatometro.com.br/e/globo?selo=verdadeiro")
    assert blocked("https://fakechecker.82-112-245-57.sslip.io/")
    assert blocked("https://exemplo.com/noticia/2026/10/23/x", "2026-10-23")
    assert covers_event("No debate, Lula rebateu Flávio Bolsonaro.", ["Lula", "Flávio Bolsonaro"])
    assert not covers_event("Lula vetou a saidinha em 2024.", ["Lula", "Flávio Bolsonaro"])

    class FakeSearch:
        calls = 0

        def search(self, instructions, query):
            self.calls += 1
            assert "Use fontes publicadas antes de 2026-10-23" in query
            return [{"url": "https://ranking.org.br/artigos/checagem", "titulo": "Checagem"},
                    {"url": "https://www.cnj.jus.br/resolucao?utm_source=openai", "titulo": "CNJ"},
                    {"url": "https://exemplo.com/citado", "titulo": "Já citado"}]

    repo = RealRepository()
    case = repo.case("R071")
    cited = [SourceReference(titulo="Citado", url="https://exemplo.com/citado")]
    client = FakeSearch()
    search = SourceSearch(tmp_path)
    found = search.discover(case, cited, client)
    assert [item.url for item in found] == ["https://www.cnj.jus.br/resolucao"]
    assert found[0].origem == "busca"
    assert search.discover(case, cited, client) == found and client.calls == 1
