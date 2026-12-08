import httpx
from fastapi.testclient import TestClient

from checagem.adapters.outbound.llm.chat_client import ChatClient
from checagem.adapters.inbound.web import app


def test_panel_and_preview_without_api(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("CHECAGEM_API_KEY", raising=False)
    with TestClient(app, base_url="http://localhost") as client:
        assert "Harpia" in client.get("/").text
        assert client.get("/static/panel.js").is_success
        catalog = client.get("/api/casos").json()
        assert len(catalog["casos"]) == 100
        assert len(catalog["amostra"]) == 10
        preview = client.get("/api/casos/C009").json()
        assert set(preview["agentes"]) == {"regras", "bayes"}
        assert preview["resultado"] is None
        assert preview["api_configurada"] is False
        assert client.get("/api/casos/inexistente").status_code == 404
        assert client.post("/api/casos/C009/analisar").status_code == 403
        response = client.post("/api/casos/C009/analisar", headers={"X-Checagem-Local": "1"})
        assert response.status_code == 409


def test_dotenv_openai_key_is_not_used_for_custom_providers(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for key in ("OPENAI_API_KEY", "CHECAGEM_API_KEY", "CHECAGEM_API_URL", "CHECAGEM_MODELO"):
        monkeypatch.delenv(key, raising=False)
    (tmp_path / ".env").write_text("OPENAI_API_KEY=test-placeholder\n")
    with httpx.Client() as http:
        client = ChatClient(http)
        assert client.configured and client.model == "gpt-5-mini"
        monkeypatch.setenv("CHECAGEM_API_URL", "https://example.invalid/v1")
        client = ChatClient(http)
        assert not client.configured and client.key is None


def test_panel_ablations_reuse_opinions(monkeypatch):
    from checagem.adapters.inbound import web
    from checagem.domain import Opinion, Verdict

    calls = []

    class FixedAgent:
        def __init__(self, name, opinion):
            self.name = name
            self.opinion = opinion

        def assess(self, case):
            calls.append((self.name, case.id))
            return self.opinion

    opinions = {
        "regras": Opinion(Verdict.INSUFFICIENT, "Filtro", {"admissible": ["D3"]}),
        "bayes": Opinion(Verdict.SUPPORTED, "Posterior"),
        "llm": Opinion(Verdict.CONTRADICTED, "Parecer"),
        "neuro": Opinion(Verdict.CONTRADICTED, "Comparação", {
            "relations": [{"document": "D3", "verdict": Verdict.CONTRADICTED}]
        }),
    }
    monkeypatch.setenv("CHECAGEM_API_KEY", "test")
    monkeypatch.setenv("CHECAGEM_API_URL", "https://example.invalid/v1")
    monkeypatch.setenv("CHECAGEM_MODELO", "test")
    monkeypatch.setattr(web, "agents_for", lambda _: {
        key: FixedAgent(key, opinion) for key, opinion in opinions.items()
    })
    with TestClient(app, base_url="http://localhost") as client:
        catalog = client.get("/api/casos").json()
        assert set(catalog["previas"]) == set(catalog["amostra"])
        response = client.post("/api/casos/C009/analisar", headers={"X-Checagem-Local": "1"})
        assert response.is_success
        data = response.json()
    assert sorted(calls) == sorted((key, "C009") for key in opinions)
    assert len(data["ablacoes"]) == 5
    assert data["ablacoes"]["completo"]["veredito"] == "contradita"
    assert data["ablacoes"]["sem_neuro"]["veredito"] == "evidência insuficiente"


def test_random_sample_and_answer_column(monkeypatch):
    from collections import Counter

    from checagem.adapters.inbound import web
    from checagem.domain.sampling import QUOTAS, sample

    monkeypatch.setattr(web, "randbelow", lambda _: 123456)
    with TestClient(app, base_url="http://localhost") as client:
        data = client.get("/api/casos?sortear=true").json()
        categories = {case["id"]: case["category"] for case in data["casos"]}
        assert data["semente"] == 123456
        assert data["amostra"] == sample(categories, 123456)
        assert len(set(data["amostra"])) == 10
        assert Counter(categories[key] for key in data["amostra"]) == QUOTAS
        assert set(data["previas"]) == set(data["amostra"])
        answers = client.get("/api/gabaritos").json()
        assert set(answers) == set(categories)
        assert all(key.startswith('B') for key in answers)


def test_every_analysis_is_appended_and_latest_is_served(monkeypatch):
    from checagem.adapters.inbound import web
    stamps = iter(["primeira", "segunda"])
    monkeypatch.setattr(web, "result_for", lambda case_id, live: {"caso": {"id": case_id}, "base": "sintetica",
                                                                    "versao": next(stamps)})
    with TestClient(app, base_url="http://localhost") as client:
        for _ in range(2):
            assert client.post("/api/casos/C009/analisar", headers={"X-Checagem-Local": "1"}).status_code == 200
        latest = client.get("/api/analises?base=sintetica").json()
    assert latest["C009"]["versao"] == "segunda"
    assert len(web.RUNS.read_text().splitlines()) == 2


def test_frozen_experiment_includes_all_failures_and_ablations_without_api(monkeypatch):
    from checagem.adapters.inbound import web

    def no_inference(*args, **kwargs):
        raise AssertionError("Consultar a rodada salva não executa agentes.")

    monkeypatch.setattr(web, "collect", no_inference)
    monkeypatch.setattr(web, "compare_ablations", no_inference)
    with TestClient(app, base_url="http://localhost") as client:
        response = client.get("/api/experimento")
        assert response.is_success
        experiment = response.json()
    runs = list(experiment["casos"].values())
    assert len(runs) == 100
    assert sum(r["agentes"]["neuro"]["status"] == "indisponível" for r in runs) == 34
    assert sum(r["agentes"]["neuro"]["status"] == "não se aplica" for r in runs) == 51
    assert experiment["modelos"] == ["gpt-5-mini-2025-08-07"]
    assert not web.RUNS.exists()
    for partition, scores in [(None, [89, 85, 89, 48, 87]), ("teste", [60, 57, 60, 33, 59])]:
        selected = [r for r in runs if partition is None or experiment["desenho"][r["caso"]["id"]]["particao"] == partition]
        assert len(selected) == (100 if partition is None else 70)
        for variant, expected in zip(["completo", "sem_regras", "sem_bayes", "sem_llm", "sem_neuro"], scores):
            assert sum(r["ablacoes"][variant]["veredito"] == r["gabarito"]["verdict"] for r in selected) == expected
    for run in runs:
        for variant in ["sem_regras", "sem_llm", "sem_neuro"]:
            assert run["ablacoes"][variant]["bayes_posterior"] == run["ablacoes"]["completo"]["bayes_posterior"]
    # Registros brutos e credenciais não integram o contrato do painel.
    assert all(not {"chamadas", "respostas_http", "api_key"} & r.keys() for r in runs)


def test_experiment_is_separate_from_latest_analyses(monkeypatch):
    from checagem.adapters.inbound import web
    import json

    new_run = {"caso": {"id": "B084"}, "base": "sintetica", "versao": "reanalisada"}
    web.RUNS.write_text(json.dumps(new_run) + "\n")
    original = web.RUNS.read_bytes()
    with TestClient(app, base_url="http://localhost") as client:
        frozen = client.get("/api/experimento").json()
        latest = client.get("/api/analises?base=sintetica").json()
    assert latest["B084"] == new_run
    assert frozen["casos"]["B084"]["resultado"]["veredito"] == "evidência insuficiente"
    assert frozen["casos"]["B084"]["ablacoes"]["sem_neuro"]["veredito"] == "contradita"
    assert web.RUNS.read_bytes() == original


def test_experiment_rejects_mismatched_current_catalog(monkeypatch):
    from checagem.adapters.inbound import web
    from dataclasses import replace

    original = web.repository.case
    monkeypatch.setattr(web.repository, "case", lambda case_id: replace(original(case_id), publication="Caso alterado"))
    with TestClient(app, base_url="http://localhost") as client:
        response = client.get("/api/experimento")
    assert response.status_code == 409
    assert "mudou desde a rodada salva" in response.json()["detail"]
