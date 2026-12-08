"""Casos de uso: coletar pareceres, decidir, comparar ablações e avaliar a base."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from checagem.domain import Case, Opinion, Verdict

from .coordinator import decide
from .ports import Agent, AgentUnavailable, Repository


def collect(case: Case, agents: dict[str, Agent]) -> dict[str, Opinion]:
    """Todos recebem apenas o caso. A sincronização ocorre no coordenador."""
    if not agents:
        return {}
    opinions = {}
    with ThreadPoolExecutor(max_workers=len(agents)) as executor:
        futures = {name: executor.submit(agent.assess, case) for name, agent in agents.items()}
        for name, future in futures.items():
            try:
                opinions[name] = future.result()
            except AgentUnavailable as exc:
                opinions[name] = Opinion(Verdict.INSUFFICIENT, str(exc), status="indisponível")
    return opinions


def compare_ablations(case: Case, opinions: dict[str, Opinion]) -> dict:
    """Remover um agente não altera nem reexecuta os pareceres dos demais."""
    results = {'completo': decide(case, opinions)}
    for name in opinions:
        retained = {key: item for key, item in opinions.items() if key != name}
        results[f'sem_{name}'] = decide(case, retained)
    return results


def evaluate(repo: Repository, agents: dict[str, Agent], all_cases: bool = False) -> dict:
    runs = {variant: [] for variant in ("completo", *(f"sem_{name}" for name in agents))}
    for case_id in repo.ids(all_cases):
        case = repo.case(case_id)
        gold = repo.gold(case_id)
        opinions = collect(case, agents)
        for variant, result in compare_ablations(case, opinions).items():
            result.update(categoria=case.category, esperado=gold.verdict,
                          acerto=result["veredito"] == gold.verdict if gold.verdict is not None else None)
            runs[variant].append(result)
    summary = {}
    for variant, rows in runs.items():
        summary[variant] = {
            "acertos": sum(row["acerto"] is True for row in rows),
            "casos_com_gabarito_comparavel": sum(row["acerto"] is not None for row in rows),
            "abstencoes": sum(row["veredito"] == Verdict.INSUFFICIENT for row in rows),
            "divergencias": sum(bool(row["divergencia"]) for row in rows),
            "explicacoes_disponiveis": dict(Counter(
                name for row in rows for name, item in row["agentes"].items() if item.status == "ok"
            )),
            "falhas": sum(item.status not in {"ok", "não se aplica"} for row in rows for item in row["agentes"].values()),
        }
    return {"resumo": summary, "rodadas": runs}
