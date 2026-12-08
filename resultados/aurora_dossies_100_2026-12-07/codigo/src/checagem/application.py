from collections import Counter
from typing import Protocol
from concurrent.futures import ThreadPoolExecutor

from .domain import Case, Gold, Opinion, Verdict


class Repository(Protocol):
    def case(self, case_id: str) -> Case: ...
    def gold(self, case_id: str) -> Gold: ...
    def ids(self, all_cases: bool = False) -> list[str]: ...


class Agent(Protocol):
    def assess(self, case: Case) -> Opinion: ...


class LLM(Protocol):
    def complete(self, instructions: str, payload: dict) -> dict: ...


class AgentUnavailable(Exception):
    pass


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


def resolve_synthetic_independent(case: Case, valid: dict[str, Opinion]) -> Opinion:
    documents = {doc.id: doc for doc in case.documents}
    allowed = set(valid['regras'].details['admissible']) if 'regras' in valid else set(documents)
    details = {'evidencias': [], 'avisos': [] if 'regras' in valid else ['Filtro de regras removido.'],
               'arbitragem': [], 'rota': 'abstencao'}
    llm, neuro, bayes = (valid.get(name) for name in ['llm', 'neuro', 'bayes'])

    def finish(verdict, reason, evidence, route):
        details.update(evidencias=evidence, rota=route)
        return Opinion(verdict, reason, details)

    def grounded(row):
        return row.get('document') in allowed and row.get('document') in documents and row.get('quote') and row['quote'] in documents[row['document']].text

    relations = [row for row in (neuro.details.get('relations', []) if neuro else []) if grounded(row)]
    primary = [row for row in relations if documents[row['document']].kind == 'primaria']
    conclusions = {Verdict(row['verdict']) for row in primary}
    if len(conclusions) > 1:
        return finish(Verdict.INSUFFICIENT, 'Provas numéricas primárias admissíveis divergem. O coordenador não resolve o conflito por votação.', primary, 'conflito_formal')
    if len(conclusions) == 1:
        details['arbitragem'].append('Comparação formal em fonte primária prevalece sobre interpretações e probabilidades.')
        return finish(next(iter(conclusions)), 'O coordenador priorizou prova numérica primária admissível e comparável.', primary, 'prova_primaria')
    if llm and llm.verdict == Verdict.OPINION and not (neuro and neuro.details.get('claim')):
        return finish(Verdict.OPINION, llm.rationale, [], 'opiniao')
    if neuro and neuro.verdict == Verdict.OPINION and (llm is None or llm.verdict == Verdict.OPINION):
        return finish(Verdict.OPINION, neuro.rationale, [], 'opiniao')

    # Candidatos são selecionados pelo coordenador sem mudar os pareceres originais.
    candidates = []
    if llm and llm.verdict in {Verdict.SUPPORTED, Verdict.CONTRADICTED}:
        stance = 'apoia' if llm.verdict == Verdict.SUPPORTED else 'contraria'
        evidence = [row for row in llm.details.get('evidence', []) if grounded(row)
                    and row.get('stance') == stance and row.get('coverage') == 'completa']
        if evidence:
            candidates.append(('llm', llm.verdict, evidence))
    secondary = [row for row in relations if documents[row['document']].kind == 'secundaria']
    directions = {Verdict(row['verdict']) for row in secondary}
    if len(directions) == 1:
        candidates.append(('neuro', next(iter(directions)), secondary))
    if bayes and bayes.verdict in {Verdict.SUPPORTED, Verdict.CONTRADICTED}:
        sources = bayes.details.get('sources', [])
        if sources and all(grounded(row) for row in sources):
            candidates.append(('bayes', bayes.verdict, sources))
    decisions = {candidate[1] for candidate in candidates}
    if len(decisions) > 1:
        return finish(Verdict.INSUFFICIENT, 'Pareceres categóricos com evidências admissíveis divergem, sem prova primária que resolva o conflito.',
                      [row for _, _, evidence in candidates for row in evidence], 'conflito_pareceres')
    if not candidates:
        return finish(Verdict.INSUFFICIENT, 'Os pareceres disponíveis não fornecem uma conclusão categórica com cobertura completa e evidência admissível.', [], 'abstencao')
    evidence = [row for _, _, rows in candidates for row in rows]
    ids = {row['document'] for row in evidence}
    if bayes:
        eligible = [item for item in bayes.details.get('source_assessments', []) if set(item['documents']) <= ids & allowed]
        adequacy = max((item['probability'] for item in eligible), default=0)
        threshold = bayes.details['acceptance_threshold']
        details['arbitragem'].append(f'Adequação documental estimada independentemente por Bayes: {adequacy:.3f}. Limiar: {threshold:.2f}.')
        details['adequacy_probability'] = adequacy
        if adequacy < threshold:
            return finish(Verdict.INSUFFICIENT, 'O conteúdo tem parecer categórico, mas a avaliação bayesiana independente não oferece suficiência documental para as fontes citadas.', evidence, 'suficiencia_insuficiente')
    else:
        details['avisos'].append('Sem parecer bayesiano. A decisão utiliza os candidatos documentais disponíveis.')
    return finish(next(iter(decisions)), 'O coordenador conciliou pareceres independentes com cobertura documental e aplicou a prioridade das fontes.', evidence, 'conciliacao_documental')


def resolve_real(case: Case, valid: dict[str, Opinion]) -> Opinion:
    documents = {doc.id: doc for doc in case.documents}
    rules = valid.get("regras")
    usable = set(rules.details["admissible"]) if rules else set(documents)
    warnings = [
        f'{row["document"]} · {row["message"]}' for row in rules.details.get("warnings", [])
    ] if rules else ["Análise realizada sem o filtro do agente de regras."]
    details = {"evidencias": [], "avisos": warnings}
    llm = valid.get("llm")
    neuro = valid.get("neuro")
    relations = [
        row for row in (neuro.details.get("relations", []) if neuro else [])
        if row.get("document") in usable and row.get("document") in documents
        and row.get("quote") and row["quote"] in documents[row["document"]].text
        and row.get("verdict") in {Verdict.SUPPORTED, Verdict.CONTRADICTED}
    ]
    primary = [row for row in relations if documents[row["document"]].kind == "primaria"]
    comparisons = primary or relations
    numeric_verdicts = {Verdict(row["verdict"]) for row in comparisons}
    citations = [
        {"document": citation["document"], "quote": citation["quote"], "verdict": llm.verdict}
        for citation in (llm.details.get("citations", []) if llm else [])
        if citation.get("document") in usable and citation.get("document") in documents
        and citation.get("quote") and citation["quote"] in documents[citation["document"]].text
    ]
    if len(numeric_verdicts) > 1:
        details["evidencias"] = comparisons
        return Opinion(Verdict.INSUFFICIENT, "As comparações documentais de mesma prioridade se contradizem.", details)
    if numeric_verdicts:
        verdict = next(iter(numeric_verdicts))
        details["evidencias"] = comparisons
        if (
            not primary and llm and citations
            and llm.verdict in {Verdict.SUPPORTED, Verdict.CONTRADICTED}
            and llm.verdict != verdict
        ):
            details["evidencias"] = comparisons + citations
            return Opinion(Verdict.INSUFFICIENT, "O parecer documental e a comparação numérica em fontes secundárias divergem.", details)
        return Opinion(verdict, "A comparação numérica com trechos literais fundamentou a decisão."
                       + (" Foi priorizada a comparação em fonte primária." if primary else ""), details)
    if llm and llm.verdict in {Verdict.SUPPORTED, Verdict.CONTRADICTED} and citations:
        details["evidencias"] = citations
        return Opinion(llm.verdict, "Decisão fundamentada no parecer do LLM com referências a documentos disponíveis. "
                       + llm.rationale, details)
    if llm and llm.verdict == Verdict.INSUFFICIENT:
        details["evidencias"] = citations
        return Opinion(Verdict.INSUFFICIENT, llm.rationale, details)
    if llm and llm.verdict == Verdict.OPINION and not (neuro and neuro.details.get("claim")):
        return Opinion(Verdict.OPINION, llm.rationale, details)
    return Opinion(Verdict.INSUFFICIENT,
                   "Faltou um parecer categórico com documentos utilizáveis ou uma comparação numérica conclusiva.",
                   details)


def decide(case: Case, opinions: dict[str, Opinion]) -> dict:
    valid = {name: opinion for name, opinion in opinions.items() if opinion.status == "ok"}
    rules = valid.get("regras")
    neuro = valid.get("neuro")
    llm = valid.get("llm")
    admissible = set(rules.details["admissible"]) if rules else set()
    relations = neuro.details.get("relations", []) if neuro else []
    decisive = [row for row in relations if row["document"] in admissible]
    verdicts = {Verdict(row["verdict"]) for row in decisive}
    verdict = Verdict.INSUFFICIENT
    warnings = []
    arbitration, route = [], None
    if (case.context or {}).get('protocol_version') == '2':
        resolution = resolve_synthetic_independent(case, valid)
        verdict, reason = resolution.verdict, resolution.rationale
        decisive, warnings = resolution.details['evidencias'], resolution.details['avisos']
        arbitration, route = resolution.details['arbitragem'], resolution.details['rota']
    elif case.category == "real":
        resolution = resolve_real(case, valid)
        verdict = resolution.verdict
        reason = resolution.rationale
        decisive = resolution.details["evidencias"]
        warnings = resolution.details["avisos"]
    elif len(verdicts) == 1:
        verdict = verdicts.pop()
        reason = "Há evidência primária admissível e comparável para a alegação."
    elif len(verdicts) > 1:
        reason = "Documentos primários comparáveis divergem."
    elif any(item and item.verdict == Verdict.OPINION for item in (neuro, llm)) and all(
        item is None or item.verdict == Verdict.OPINION for item in (neuro, llm)
    ):
        verdict = Verdict.OPINION
        reason = "A triagem identificou uma opinião sem proposição factual verificável."
    else:
        reason = "A análise não encontrou evidência primária admissível e comparável."
    competing = {name: item.verdict for name, item in valid.items() if name != "regras" and not (verdict == Verdict.OPINION and name == "bayes")}
    return {
        "id": case.id,
        "alegacao": (neuro.details.get("claim") if neuro else None)
        or (llm.details.get("claim") if llm else None) or case.publication,
        "veredito": verdict,
        "justificativa": reason,
        "proxima_acao": ("Buscar documentos que resolvam as lacunas ou a divergência descritas."
                         if case.category == "real" else "Solicitar documento primário comparável ou esclarecer a alegação.")
        if verdict == Verdict.INSUFFICIENT else None,
        "evidencias": decisive,
        "avisos": warnings,
        "arbitragem": arbitration, "rota": route,
        "divergencia": competing if len(set(competing.values())) > 1 else {},
        "agentes": opinions,
    }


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
