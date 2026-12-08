from dataclasses import asdict
from hashlib import sha256
import json

import httpx

from checagem.adapters.outbound.repositories.json_files import CaseInput
from checagem.adapters.outbound.agents.language import LanguageAgent
from checagem.adapters.outbound.real.collector import SourceCollector
from checagem.adapters.outbound.real.repository import SourceReference, adapt
from checagem.adapters.outbound.real.temporal import extract_text, normalize, page_dates, source_temporal
from checagem.domain import Case, TemporalReference, Verdict


def test_publication_data_period_and_policy_effective_date_are_distinct():
    metadata = page_dates(b"""<html><head>
      <meta property="article:published_time" content="2026-01-20T12:00:00-03:00">
      <script type="application/ld+json">{"datePublished":"2026-01-20","dateModified":"2026-01-21"}</script>
    </head></html>""")
    text = "A tabela está em vigor desde 2024. Os hospitais registraram mais cirurgias em 2025."
    result = source_temporal(text, "Notícia", "https://example.org/artigo", metadata)
    assert {(row.kind, row.value) for row in result} == {
        ("publicacao", "2026-01-20"), ("atualizacao", "2026-01-21"),
        ("inicio_vigencia", "2024"), ("periodo_dados", "2025"),
    }
    assert sum(row.kind == "publicacao" for row in result) == 1
    assert all(row.quote in text for row in result if row.origin == "texto_fonte")


def test_ranges_incomplete_dates_relative_dates_and_invalid_dates():
    text = ("Dados de 2022 a 2024. Entrevista em 15/10. Hoje houve anúncio. "
            "Registro de 31/02/2023. Balanço em março de 2024.")
    rows = extract_text(text)
    assert any(row.value == "2022–2024" and row.precision == "intervalo" for row in rows)
    assert any(row.value == "15/10" and row.status == "ambiguo" for row in rows)
    assert any(row.value == "Hoje" and row.status == "ambiguo" for row in rows)
    assert any(row.value == "31/02/2023" and row.status == "ambiguo" for row in rows)
    assert any(row.value == "2024-03" and row.precision == "mes" for row in rows)
    assert all(row.quote in text for row in rows)
    assert normalize("ontem") is None


def test_reference_title_and_url_are_hints_and_conflicts_remain_visible():
    rows = source_temporal("", "TCU (18/10/2023)", "https://example.org/2024/01/02/noticia")
    assert {row.value for row in rows} == {"2023-10-18", "2024-01-02"}
    assert all(row.kind == "publicacao" and row.status == "ambiguo" for row in rows)
    matched = source_temporal("", "TCU (18/10/2023)", "https://example.org/noticia")
    assert matched[0].status == "indicio"
    assert matched[0].origin == "titulo_referencia"


def test_legal_number_and_counts_are_not_interpreted_as_year_ranges():
    text = "O Acórdão 2134/2023 trata das contas. Foram comprados 2024 livros por R$ 2025."
    rows = extract_text(text)
    assert len(rows) == 1
    assert rows[0].kind == "ano_referencia_legal"
    assert rows[0].value == "2023"


def test_old_cached_sources_are_enriched_without_network_or_gold_leakage(tmp_path):
    reference = SourceReference(titulo="Notícia (18/10/2023)", url="https://example.org/noticia")
    collector = SourceCollector(tmp_path)
    text = "A tabela está em vigor desde 2024. Os pagamentos ocorreram em 2025."
    cache = {"url": reference.url, "titulo": reference.titulo, "status": "ok",
             "retrieved_at": "2026-11-17T12:00:00+00:00", "text": text}
    path = tmp_path / (sha256(reference.url.encode()).hexdigest() + ".json")
    path.write_text(json.dumps(cache))
    case = Case("R900", "real", "Em 2025 foram feitos pagamentos.", "2025", ())

    def no_network(request):
        raise AssertionError("A migração do cache não deve fazer requisições.")

    with httpx.Client(transport=httpx.MockTransport(no_network)) as client:
        loaded, reports = collector.materialize(case, [reference], client=client, offline=True)
    assert loaded.documents[0].version == "nao_verificada"
    assert loaded.documents[0].period == "não informado"
    assert any(row.kind == "inicio_vigencia" and row.value == "2024" for row in loaded.documents[0].temporal)
    assert reports[0]["temporal"]
    restored = CaseInput.model_validate(asdict(loaded)).domain()
    assert restored == loaded

    class Capture:
        def complete(self, instructions, payload):
            assert payload["documents"][0]["temporal"]
            assert all(row["value"] != "2099" for row in payload["documents"][0]["temporal"])
            return {"claim": payload["publication"], "verdict": "insuficiente",
                    "rationale": "A documentação não basta.", "missing": [], "citations": []}

    assert LanguageAgent(Capture()).assess(loaded).verdict == Verdict.INSUFFICIENT

    entry = {"id": 1, "frase": "O hospital abriu em 2025.", "veredito": "Verdadeiro",
             "contexto": "A justificativa editorial menciona 2099.", "fonte_url": "https://example.org/check",
             "fontes": []}
    raw = tmp_path / "base.json"
    raw.write_text(json.dumps([entry]))
    adapt(raw, tmp_path / "adaptada")
    cases = json.loads((tmp_path / "adaptada/casos.json").read_text())
    assert {row["value"] for row in cases[0]["temporal"]} == {"2025"}


def test_failed_refresh_preserves_previous_source_text_and_metadata(tmp_path):
    reference = SourceReference(titulo="Notícia", url="https://example.org/noticia")
    old = {"url": reference.url, "titulo": reference.titulo, "status": "ok",
           "retrieved_at": "2023-10-18T12:00:00+00:00", "text": "Conteúdo já coletado em 2023.",
           "temporal_metadata": [asdict(TemporalReference("publicacao", "2023-10-18", "2023-10-18",
                                                         "metadados_html", "dia"))]}
    cache = tmp_path / (sha256(reference.url.encode()).hexdigest() + ".json")
    cache.write_text(json.dumps(old))
    collector = SourceCollector(tmp_path)
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(403))) as client:
        snapshot = collector.read(reference, client, refresh=True)
    assert snapshot["status"] == "ok"
    assert snapshot["text"] == old["text"]
    assert snapshot["retrieved_at"] == old["retrieved_at"]
    assert snapshot["temporal_metadata"] == old["temporal_metadata"]
    assert "403" in snapshot["refresh_error"]
