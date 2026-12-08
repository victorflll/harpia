import pytest

from checagem.adapters.inbound import web


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    """Testes não escrevem no histórico real de análises nem no cache de buscas."""
    monkeypatch.setattr(web, "RUNS", tmp_path / "analises.jsonl")
    monkeypatch.setattr(web.source_search, "cache", tmp_path / "buscas")
