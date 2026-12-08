import json
import re
from itertools import combinations

from pgmpy.factors.discrete import TabularCPD
from pgmpy.inference import VariableElimination
from pgmpy.models import DiscreteBayesianNetwork

from checagem.domain import Case, Opinion, Verdict
from checagem.domain.text import terms

from ..resources import DATA

STATES = [Verdict.SUPPORTED, Verdict.CONTRADICTED, Verdict.INSUFFICIENT]


class BayesianAgent:
    def __init__(self):
        config = json.loads((DATA / "rede.json").read_text())
        model = DiscreteBayesianNetwork((("verdict", key) for key in config if key != "prior"))
        model.add_cpds(TabularCPD("verdict", 3, [[value] for value in config["prior"]]))
        for key in ("quality", "corroboration", "contradiction"):
            model.add_cpds(TabularCPD(key, 2, config[key], evidence=["verdict"], evidence_card=[3]))
        model.check_model()
        self.inference = VariableElimination(model)

    def posterior(self, observations: dict[str, int]) -> dict:
        result = self.inference.query(["verdict"], evidence=observations, show_progress=False)
        return dict(zip(STATES, map(float, result.values), strict=True))

    def assess(self, case: Case) -> Opinion:
        if (case.context or {}).get('protocol_version') == '2':
            return self.assess_independent(case)
        observations = {}
        if case.documents:
            observations["quality"] = int(not any(doc.kind == "primaria" for doc in case.documents))
        signals = [doc for doc in case.documents if doc.signal]
        if signals:
            observations["corroboration"] = int(len({doc.origin for doc in signals if doc.signal == "apoia"}) < 2)
            observations["contradiction"] = int(not any(doc.signal == "contraria" for doc in signals))
        probabilities = self.posterior(observations)
        impacts = {key: self.posterior({k: v for k, v in observations.items() if k != key})
                   for key in observations}
        verdict = max(probabilities, key=probabilities.__getitem__) if observations else Verdict.INSUFFICIENT
        rationale = ("Probabilidades atualizadas com os sinais do dossiê." if observations else
                     "Dossiê sem sinais observáveis. As barras mostram apenas as probabilidades iniciais.")
        return Opinion(verdict, rationale,
                       {"posterior": probabilities, "observacoes": observations,
                        "posterior_sem_cada_observacao": impacts})

    def assess_independent(self, case: Case) -> Opinion:
        """Observa o dossiê diretamente. Não recebe pareceres de outros agentes."""
        config = json.loads((DATA / 'rede_independente.json').read_text())
        model = DiscreteBayesianNetwork([
            ('quality', 'adequate'), ('independence', 'adequate'),
            ('verdict', 'stance'), ('adequate', 'stance'), ('coverage', 'stance'),
        ])
        model.add_cpds(
            TabularCPD('verdict', 3, [[v] for v in config['prior']]),
            TabularCPD('quality', 4, [[.25]] * 4),
            TabularCPD('independence', 4, [[.25]] * 4),
            TabularCPD('coverage', 2, [[.5], [.5]]),
            TabularCPD('adequate', 2,
                        [config['adequacy'], [1-p for p in config['adequacy']]],
                        evidence=['quality', 'independence'], evidence_card=[4, 4]),
        )
        columns = [config['likelihoods'][quality + '_' + coverage][verdict]
                   for verdict in range(3) for quality in ['robusta', 'fraca']
                   for coverage in ['completa', 'parcial']]
        model.add_cpds(TabularCPD('stance', 4, list(map(list, zip(*columns))),
                                 evidence=['verdict', 'adequate', 'coverage'], evidence_card=[3, 2, 2]))
        model.check_model()
        inference = VariableElimination(model)

        def metadata(documents):
            reliability = [d.reliability if d.reliability is not None else (.9 if d.kind == 'primaria' else .55)
                           for d in documents]
            quality = 3 if not reliability else 0 if min(reliability) >= .85 else 1 if min(reliability) >= .7 else 2
            groups = {d.independence_group or d.origin for d in documents}
            independence = (3 if not documents else 0 if any(d.kind == 'primaria' for d in documents)
                            else 1 if len(groups) >= 2 else 2)
            return {'quality': quality, 'independence': independence}

        # Pré-calcula avaliações unitárias e de pares. O coordenador pode selecionar
        # apenas fontes citadas/admissíveis sem reenviar pareceres ao agente Bayes.
        source_assessments = []
        for count in range(1, min(2, len(case.documents)) + 1):
            for subset in combinations(case.documents, count):
                observations = metadata(subset)
                probability = float(inference.query(['adequate'], evidence=observations, show_progress=False).values[0])
                source_assessments.append({'documents': [d.id for d in subset],
                                           'probability': probability, 'observations': observations})
        observations = metadata(case.documents)
        adequacy = float(inference.query(['adequate'], evidence=observations, show_progress=False).values[0])
        sources = independent_positions(case)
        directions = {row['stance'] for row in sources}
        if directions:
            observations.update(coverage=0, stance=2 if len(directions) > 1 else 0 if 'apoia' in directions else 1)

        def posterior(values):
            result = inference.query(['verdict'], evidence=values, show_progress=False)
            return dict(zip(STATES, map(float, result.values), strict=True))

        probabilities = posterior(observations)
        candidate = max(probabilities, key=probabilities.__getitem__)
        verdict = candidate if sources and candidate != Verdict.INSUFFICIENT and probabilities[candidate] >= config['acceptance'] else Verdict.INSUFFICIENT
        return Opinion(verdict, 'Inferência independente a partir de metadados e correspondências literais do dossiê.', {
            'posterior': probabilities, 'observacoes': observations,
            'posterior_sem_cada_observacao': {key: posterior({k: v for k, v in observations.items() if k != key}) for key in observations},
            'acceptance_threshold': config['acceptance'], 'sources': sources,
            'adequacy_probability': adequacy, 'source_assessments': source_assessments,
            'quality_sources': [{'document': d.id, 'kind': d.kind, 'reliability': d.reliability,
                                'group': d.independence_group or d.origin} for d in case.documents],
            'orientation_observed': bool(sources), 'upstream_agents': [],
            'limitations': ['A orientação é observada apenas por identidade textual ou por quantidade com a mesma unidade, em frase com termos comuns e sem outro ano.',
                           'Confiabilidade e grupos de origem são anotações sintéticas. A rede não verifica sua correção.'],
        })


# "80 bilhões de créditos" tem unidade "bilhões de créditos", distinta de "bilhões de dólares".
QUANTITY = re.compile(r'(?<![\w.,])(\d+(?:,\d+)?)\s*(%|(?:mil|milh\w+|bilh\w+|trilh\w+)(?:\s+de)?\s+[a-zà-ÿ]+|[a-zà-ÿ]+)', re.I)
YEAR = re.compile(r'(?<!\d)(1[7-9]\d{2}|20\d{2})(?!\d)')


def quantities(text):
    """Pares (unidade, valor) escritos em dígitos. Anos isolados não são quantidades."""
    for number, unit in QUANTITY.findall(text):
        value = float(number.replace(',', '.'))
        if len(number) == 4 and 1700 <= value <= 2100 and unit != '%':
            continue
        yield ' '.join(unit.casefold().split()), value


def content_terms(text):
    return {term for term in terms(text) if not term.isdigit()}


def independent_positions(case: Case) -> list[dict]:
    """Sinais conservadores, sem categorias, gabaritos ou extrações neurais.

    A ausência de correspondência deixa a orientação não observada. Não se
    interpreta ausência de valor como contradição, nem se calculam percentuais.
    """
    claims = list(quantities(case.publication))
    claim_terms = content_terms(case.publication)
    years = set(YEAR.findall(case.publication)) | {case.period}
    normalized = case.publication.strip().rstrip('.').casefold()
    positions = []
    for doc in case.documents:
        if doc.period != case.period:
            continue
        directions = set()
        if normalized and normalized in doc.text.casefold():
            directions.add('apoia')
        # Mesma unidade na mesma frase e pelo menos dois termos de conteúdo em comum com a alegação.
        for sentence in re.split(r'(?<=[.;:])\s+', doc.text):
            # Frases que citam outro ano tratam de outro período ou horizonte.
            if len(claim_terms & content_terms(sentence)) < 2 or set(YEAR.findall(sentence)) - years:
                continue
            observed = list(quantities(sentence))
            for unit, alleged in claims:
                values = [value for observed_unit, value in observed if observed_unit == unit]
                if values:
                    directions.add('apoia' if alleged in values else 'contraria')
        for direction in sorted(directions):
            positions.append({'document': doc.id, 'quote': doc.text,
                              'stance': direction, 'coverage': 'completa'})
    return positions

