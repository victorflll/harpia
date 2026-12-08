"""Leitura da rodada congelada em um formato próprio para o painel.

O histórico de reanálises continua separado. Prompts, respostas HTTP e demais
registros brutos da execução não são enviados ao navegador.
"""
from dataclasses import asdict
import json
from pathlib import Path


from ..resources import PROJECT_ROOT

EXPERIMENT = PROJECT_ROOT / "resultados/aurora_dossies_100_2026-12-07"


def read_experiment(repository, root: Path = EXPERIMENT) -> dict | None:
    path = root / "avaliacao.json"
    if not path.exists():
        return None
    bundle = json.loads(path.read_text(encoding="utf-8"))
    design = json.loads((root / "entradas/desenho.json").read_text(encoding="utf-8"))
    records = bundle["casos"]
    catalog = set(repository.ids(True))
    if len(records) != len(catalog) or {r["id"] for r in records} != catalog:
        raise ValueError("A rodada salva não corresponde aos casos do catálogo atual.")
    runs = {}
    for record in records:
        case_id = record["id"]
        # Impede associar resultados antigos a um caso que foi editado.
        current = json.loads(json.dumps(asdict(repository.case(case_id))))
        gold = json.loads(json.dumps(asdict(repository.gold(case_id))))
        if record["caso"] != current or record["gabarito"] != gold:
            raise ValueError(f"O caso ou gabarito {case_id} mudou desde a rodada salva.")
        if set(record["configuracoes"]) != {"completo", "sem_regras", "sem_bayes", "sem_llm", "sem_neuro"}:
            raise ValueError(f"Ablações incompletas no caso {case_id}.")
        runs[case_id] = {
            "caso": record["caso"], "base": "sintetica", "fontes": [],
            "resultado": record["configuracoes"]["completo"],
            "ablacoes": record["configuracoes"], "agentes": record["agentes"],
            "gabarito": record["gabarito"], "modelos": record["modelos"],
            "salvo_em": record["finalizado_em"], "origem": "experimento",
            "coordenacao": "independente",
            "proveniencia": repository.provenance_for(case_id),
        }
    metadata = bundle["metadados"]
    return {
        "id": root.name, "finalizado_em": metadata["finalizado_em"],
        "modelos": metadata["modelos_retornados"], "desenho": design,
        "casos": runs,
    }
