import re
from typing import Literal

from pydantic import BaseModel, Field

from checagem.application import LLM, AgentUnavailable
from checagem.domain import Case, Opinion, Verdict

from ..llm.prompting import document_id, request
from ..rule_engine import engine, trace


class Fact(BaseModel):
    document: str
    quote: str = Field(min_length=1)
    entity: str = Field(min_length=1)
    metric: str = Field(min_length=1)
    period: str = Field(min_length=1)
    unit: str = Field(min_length=1)
    value: float = Field(ge=0, le=10**15)
    # Número como aparece no trecho ("6 mil", "52,9%"); o servidor recalcula o valor a partir dele.
    value_text: str | None = None
    # Só para a alegação real: período deduzido do context quando a fala não diz o ano.
    period_inferred: bool = False


class Extraction(BaseModel):
    kind: Literal["fato", "opiniao", "indeterminado"]
    claim: Fact | None
    facts: list[Fact]



EXTRACT = """Retorne um objeto JSON conforme este schema. Para claim, use
document="alegacao" e quote literal da publicação. Para cada fact documental,
use document igual a documents[].id (por exemplo, "D1"). Extraia todos os
fatos quantitativos relevantes, incluindo métricas diferentes em um documento.
Cada quote é um trecho literal com entidade, métrica, período, unidade e valor.
Copie entity, metric, period e unit literalmente de cada trecho, com a mesma
granularidade para afirmações equivalentes. Value é o inteiro no trecho.
Em frases no formato "Centro Exemplo registrou valor pago de 300 reais em 2020.",
use entity="Centro Exemplo", metric="valor pago", value=300, unit="reais",
period="2020". Copie a frase inteira em quote. Se o mesmo documento também
informar "valor autorizado", extraia essa segunda frase em um fato separado.
Extraia os dados do documento primário mesmo quando contradizem a publicação.
Para opinião ou caso indeterminado use claim=null. Não preencha lacunas."""


MULTIPLIERS = {"mil": 10**3, "milhão": 10**6, "milhões": 10**6, "mi": 10**6,
               "bilhão": 10**9, "bilhões": 10**9, "bi": 10**9, "trilhão": 10**12, "trilhões": 10**12, "tri": 10**12}
NUMBER = re.compile(r"(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d+))?\s*(%|por cento|mil|milhões|milhão|mi|bilhões|bilhão|bi|trilhões|trilhão|tri)?(?!\w)",
                    re.IGNORECASE)


def parse_number(text: str) -> tuple[float, float] | None:
    """Valor e tolerância de arredondamento de um número escrito em português."""
    match = NUMBER.fullmatch(text.strip())
    if not match:
        return None
    whole, decimals, suffix = match.groups()
    scale = MULTIPLIERS.get((suffix or "").lower(), 1)
    value = (int(whole.replace(".", "")) + (int(decimals) / 10 ** len(decimals) if decimals else 0)) * scale
    # "6 mil" vale de 5.500 a 6.499; "52,9%" de 52,85 a 52,95; inteiros por extenso são exatos.
    tolerance = 0.5 * scale / 10 ** len(decimals or "") if scale > 1 or decimals else 0
    return value, tolerance


def grounded_loose(fact: Fact, text: str, claim: bool) -> tuple[float, float] | None:
    """Lastro da base real: número literal no trecho, entidade e métrica alinhadas pelo LLM."""
    number = fact.value_text or ""
    parsed = parse_number(number)
    if (not parsed or fact.quote not in text or number not in fact.quote
            or abs(parsed[0] - fact.value) > max(parsed[1], 1e-9) or not fact.unit.strip()):
        return None
    if not re.fullmatch(r"(19|20)\d{2}(-(19|20)\d{2})?", fact.period.strip()):
        return None
    # Documentos precisam citar o período; a alegação pode deduzi-lo do context.
    if not (fact.period in text or claim and fact.period_inferred):
        return None
    return parsed


def grounded(fact: Fact, text: str) -> bool:
    fields = (fact.entity, fact.metric, fact.period, fact.unit)
    if fact.quote not in text or any(not field.strip() for field in fields):
        return False
    entity, metric, period, unit = (re.escape(field.strip()) for field in fields)
    # Require the metric and quantity in the same clause, with a literal unit.
    # This prevents an extraction from borrowing a value from a second sentence.
    number = int(fact.value) if float(fact.value).is_integer() else fact.value
    # A métrica pode vir antes ou depois da quantidade, na mesma oração.
    amount = rf"(?<![\d.,]){number}\s*{unit}(?!\w)"
    quantity = (rf"(?<!\w){metric}(?!\w)[^\d.!?;]{{0,40}}{amount}"
                rf"|{amount}[^\d.!?;]{{0,40}}(?<!\w){metric}(?!\w)")
    return all(re.search(pattern, fact.quote, re.IGNORECASE) for pattern in (
        rf"(?<!\w){entity}(?!\w)", rf"(?<!\w){period}(?!\w)", quantity,
    ))


class NeuroSymbolicAgent:
    def __init__(self, client: LLM):
        self.client = client

    def assess(self, case: Case) -> Opinion:
        instructions = EXTRACT
        v2 = (case.context or {}).get("protocol_version") == "2"
        if v2:
            instructions += ("\nA identificação da alegação é independente de sua veracidade: se houver uma quantidade "
                             "positiva simples explicitada, retorne kind=fato e claim mesmo que os documentos discordem "
                             "ou faltem. Indeterminado exige claim=null. Não interprete indeterminado como "
                             "veredito sobre a verdade. Em alegações qualitativas, negativas ou universais, "
                             "use kind=indeterminado, claim=null e facts=[]: outro agente as interpreta. "
                             "Para percentuais, extraia os valores explícitos, inclusive o símbolo %, sem calcular valores novos. "
                             "Anos e datas não são a quantidade alegada. Opinião pura usa kind=opiniao e claim=null. "
                             "Copie números inteiros e campos literalmente, sem inventar sinônimos.")
        if case.category == "real":
            instructions += ("\nNa base real, extraia a alegação quando ela trouxer uma quantidade em dígitos, "
                             "inclusive abreviada (\"6 mil\", \"33 milhões\", \"R$ 12 bilhões\") ou percentual (\"40%\"). "
                             "value_text é o número exatamente como aparece no quote, com o multiplicador ou %, "
                             "e value é o mesmo número por extenso em dígitos. period é um ano (\"2023\") ou "
                             "intervalo (\"2019-2022\"). Se a fala não escreve o ano, deduza-o do context "
                             "(evento, falante, governo mencionado) e marque period_inferred=true na alegação. "
                             "Nos documentos, extraia apenas fatos cujo ano esteja escrito no texto e use em entity "
                             "e metric exatamente os mesmos textos da alegação quando o fato medir a mesma coisa, "
                             "mesmo que o documento use outras palavras; o quote deve conter value_text literal. "
                             "Use a mesma unit para a mesma grandeza (por exemplo, \"obras\", \"%\", \"reais\"). "
                             "Se a alegação for qualitativa ou não tiver número, use kind=indeterminado e claim=null.")
        extraction = request(self.client, Extraction, instructions, case)
        claim = extraction.claim
        real = case.category == "real"
        if extraction.kind == "opiniao" and claim is None:
            return Opinion(Verdict.OPINION, "A extração identificou uma opinião.")
        if extraction.kind == "indeterminado" and claim is None:
            if real or v2:
                # Fala qualitativa: o comparador numérico não vota, em vez de votar "insuficiente".
                return Opinion(Verdict.INSUFFICIENT, "A alegação não traz um número comparável; o comparador não se aplica.",
                               status="não se aplica")
            return Opinion(Verdict.INSUFFICIENT, "A extração não identificou uma alegação quantificável.")
        tolerances = {}
        if real and extraction.kind == "fato" and claim and claim.document == "alegacao":
            parsed = grounded_loose(claim, case.publication, claim=True)
            if parsed is None:
                # A extração não se sustenta no texto da fala: o comparador não vota, mas a API respondeu.
                return Opinion(Verdict.INSUFFICIENT, "A extração do número da alegação não passou na validação "
                               "(número literal, ano válido ou período deduzido ausentes); o comparador não se aplica.",
                               {"rejected": ["alegacao"]}, status="não se aplica")
            claim.value, tolerances["alegacao"] = parsed
        elif v2 and extraction.kind == "indeterminado" and claim is not None:
            raise AgentUnavailable("Extração inconsistente: kind=indeterminado com claim preenchido.")
        elif (extraction.kind != "fato" or claim is None or claim.document != "alegacao"
                or claim.period != case.period or not grounded(claim, case.publication)):
            raise AgentUnavailable("Alegação estruturada sem lastro literal ou período compatível.")
        texts = {doc.id: doc for doc in case.documents}
        env = engine("comparacao.clp")
        extracted = {}
        rejected = []
        for index, fact in enumerate([claim, *extraction.facts]):
            if index:
                fact.document = document_id(case, fact.document, fact.quote)
            doc = texts.get(fact.document)
            if index and real:
                parsed = doc and doc.period in {fact.period, "não informado"} and grounded_loose(fact, doc.text, claim=False)
                if not parsed:
                    rejected.append(fact.document)
                    continue
                fact.value = parsed[0]
            elif index and (doc is None or doc.period != fact.period or not grounded(fact, doc.text)):
                rejected.append(fact.document)
                continue
            fact_id = f"f{index}" if index else "alegacao"
            extracted[fact_id] = fact
            value = fact.value
            env.find_template("fato").assert_fact(
                id=fact_id, entidade=fact.entity.strip().casefold(), metrica=fact.metric.strip().casefold(),
                periodo=fact.period, unidade=fact.unit.strip().casefold(),
                valor=int(value) if float(value).is_integer() else float(value),
                tolerancia=float(tolerances.get(fact_id, 0)),
            )
        env.run()
        relations = []
        for fact in env.facts():
            if fact.template.name == "relacao":
                source = extracted[fact["id"]]
                relations.append({"document": source.document, "quote": source.quote,
                                  "verdict": Verdict(fact["veredito"]),
                                  "observado": source.value, "alegado": claim.value})
        # O parecer do agente considera fontes primárias; a admissibilidade
        # por período e versão é decidida pelo agente simbólico.
        verdicts = {row["verdict"] for row in relations if texts[row["document"]].kind == "primaria"}
        verdict = next(iter(verdicts)) if len(verdicts) == 1 else Verdict.INSUFFICIENT
        proof = [{"regra": row["regra"], "documento": extracted[row["documento"]].document,
                  "trecho": extracted[row["documento"]].quote} for row in trace(env)]
        return Opinion(verdict, "Comparação por entidade, métrica, período e unidade.",
                       {"claim": claim.quote, "relations": relations, "trace": proof, "rejected": rejected})
