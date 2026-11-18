import json
import os
import re
from dataclasses import asdict
from typing import Literal

import httpx
from dotenv import dotenv_values
from pydantic import BaseModel, Field, ValidationError, field_validator

from ..application import AgentUnavailable, LLM
from ..domain import Case, Opinion, Verdict
from .files import DATA
from .symbolic import engine, trace


class ChatClient:
    def __init__(self, client: httpx.Client):
        self.client = client
        self.models_used: set[str] = set()
        settings = dotenv_values(".env") | os.environ
        self.url = settings.get("CHECAGEM_API_URL") or "https://api.openai.com/v1"
        self.model = settings.get("CHECAGEM_MODELO")
        self.key = settings.get("CHECAGEM_API_KEY")
        if self.url.rstrip("/") == "https://api.openai.com/v1":
            self.key = self.key or settings.get("OPENAI_API_KEY")
            self.model = self.model or "gpt-5-mini"

    @property
    def configured(self) -> bool:
        return bool(self.model and self.key and self.url)

    def complete(self, instructions: str, payload: dict) -> dict:
        if not self.configured:
            raise AgentUnavailable("Configure OPENAI_API_KEY ou as variáveis CHECAGEM_API_* e CHECAGEM_MODELO.")
        options = {}
        if self.url.rstrip("/") == "https://api.openai.com/v1" and self.model == "gpt-5-mini":
            options["reasoning_effort"] = "low"
        try:
            response = self.client.post(
                self.url.rstrip("/") + "/chat/completions",
                headers={"Authorization": f"Bearer {self.key}"},
                json={**options, "model": self.model, "response_format": {"type": "json_object"},
                      "messages": [{"role": "system", "content": instructions},
                                   {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]},
            )
            response.raise_for_status()
            body = response.json()
            if isinstance(body.get("model"), str):
                self.models_used.add(body["model"])
            return json.loads(body["choices"][0]["message"]["content"])
        except httpx.HTTPStatusError as exc:
            raise AgentUnavailable(f"API retornou HTTP {exc.response.status_code}.") from exc
        except (httpx.RequestError, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise AgentUnavailable("Falha de conexão ou resposta inválida da API.") from exc


class Citation(BaseModel):
    document: str
    quote: str | None = Field(default=None, min_length=1)


VERDICT_CODES = {
    "sustentada": Verdict.SUPPORTED,
    "contradita": Verdict.CONTRADICTED,
    "insuficiente": Verdict.INSUFFICIENT,
    "opiniao": Verdict.OPINION,
}


class Assessment(BaseModel):
    claim: str
    verdict: Verdict
    rationale: str
    missing: list[str]
    citations: list[Citation]

    @field_validator("verdict", mode="before",
                     json_schema_input_type=Literal["sustentada", "contradita", "insuficiente", "opiniao"])
    @classmethod
    def decode_verdict(cls, value):
        return VERDICT_CODES.get(value, value) if isinstance(value, str) else value


class DocumentReference(BaseModel):
    document: str


class ReferencedAssessment(Assessment):
    citations: list[DocumentReference]


class Fact(BaseModel):
    document: str
    quote: str = Field(min_length=1)
    entity: str = Field(min_length=1)
    metric: str = Field(min_length=1)
    period: str = Field(min_length=1)
    unit: str = Field(min_length=1)
    value: int = Field(strict=True, ge=0, le=10**12)


class Extraction(BaseModel):
    kind: Literal["fato", "opiniao", "indeterminado"]
    claim: Fact | None
    facts: list[Fact]


PROTOCOL = (DATA / "protocolo.txt").read_text()
REAL_PROTOCOL = (DATA / "protocolo_real.txt").read_text()
ASSESS = """Retorne um objeto JSON conforme este schema. Para citar um documento
do dossiê, use apenas o valor exato de documents[].id (por exemplo,
{"document":"D3"}). O sistema exibe o texto original desse documento.
Para citar a própria publicação, use document="alegacao" e quote com um trecho
literal da publicação. Para sustentar ou contradizer, cite também pelo menos um
documento do dossiê. Use o código de verdict sem acentos indicado no schema.
Liste lacunas em missing."""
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


def request(client: LLM, schema: type[BaseModel], task: str, case: Case):
    payload = asdict(case)
    del payload["category"]
    for document in payload["documents"]:
        del document["signal"]
    protocol = REAL_PROTOCOL if case.category == "real" else PROTOCOL
    instructions = f"{protocol}\n{task}\nSchema JSON: {json.dumps(schema.model_json_schema())}"
    try:
        return schema.model_validate(client.complete(instructions, payload))
    except ValidationError as exc:
        raise AgentUnavailable("Resposta do modelo fora do esquema esperado.") from exc


def document_id(case: Case, reference: str, quote: str) -> str:
    if reference in {doc.id for doc in case.documents} or reference == "alegacao":
        return reference
    # A literal quote can disambiguate a source name returned in place of its ID.
    matches = [doc.id for doc in case.documents if doc.origin == reference and quote in doc.text]
    return matches[0] if len(matches) == 1 else reference


class LanguageAgent:
    def __init__(self, client: LLM):
        self.client = client

    def assess(self, case: Case) -> Opinion:
        schema = ReferencedAssessment if case.category == "real" else Assessment
        instructions = ASSESS
        if case.category == "real":
            instructions += "\nRetorne citations apenas com document, usando IDs exatos do dossiê. O servidor anexa o texto original. Não gere trechos."
            instructions += ("\nMetadados desconhecidos de período e vigência são lacunas, não provas de falsidade. "
                             "Avalie o que o texto coletado efetivamente documenta e explique a ligação com a alegação. "
                             "Use insuficiente quando o conteúdo não permite estabelecer o contexto necessário. "
                             "Um rótulo categórico deve cobrir a alegação completa, incluindo qualificadores e datas. "
                             "O campo temporal preserva referências por trecho e sua origem. "
                             "Use essas referências para contextualizar os fatos. Publicação, atualização e coleta "
                             "não são o período dos dados. Status indicio ou ambiguo exige cautela, "
                             "e uma data de início de vigência mencionada no texto não atesta a versão do documento.")
        assessment = request(self.client, schema, instructions, case)
        if case.category == "real":
            assessment = Assessment.model_validate(assessment.model_dump())
        texts = {doc.id: doc.text for doc in case.documents}
        texts["alegacao"] = case.publication
        for citation in assessment.citations:
            if citation.quote is not None:
                citation.document = document_id(case, citation.document, citation.quote)
            else:
                citation.quote = texts.get(citation.document)
            if not citation.quote or not citation.quote.strip() or citation.quote not in texts.get(citation.document, ""):
                raise AgentUnavailable("Parecer rejeitado por citação inválida.")
        if assessment.verdict in {Verdict.SUPPORTED, Verdict.CONTRADICTED} and not any(
            citation.document != "alegacao" for citation in assessment.citations
        ):
            raise AgentUnavailable("Parecer categórico sem citação.")
        return Opinion(assessment.verdict, assessment.rationale, assessment.model_dump(mode="json"))


def grounded(fact: Fact, text: str) -> bool:
    fields = (fact.entity, fact.metric, fact.period, fact.unit)
    if fact.quote not in text or any(not field.strip() for field in fields):
        return False
    entity, metric, period, unit = (re.escape(field.strip()) for field in fields)
    # Require the metric and quantity in the same clause, with a literal unit.
    # This prevents an extraction from borrowing a value from a second sentence.
    quantity = rf"(?<!\w){metric}(?!\w)[^\d.!?;]{{0,40}}{fact.value}\s+{unit}(?!\w)"
    return all(re.search(pattern, fact.quote, re.IGNORECASE) for pattern in (
        rf"(?<!\w){entity}(?!\w)", rf"(?<!\w){period}(?!\w)", quantity,
    ))


class NeuroSymbolicAgent:
    def __init__(self, client: LLM):
        self.client = client

    def assess(self, case: Case) -> Opinion:
        instructions = EXTRACT
        if case.category == "real":
            instructions += ("\nEste comparador exige valor inteiro escrito integralmente em dígitos e ano literal "
                             "na alegação. Se o período for não informado, o valor estiver abreviado "
                             "(por exemplo, 6 mil) ou a alegação for qualitativa, use kind=indeterminado "
                             "e claim=null. Não invente ano nem converta unidades.")
        extraction = request(self.client, Extraction, instructions, case)
        claim = extraction.claim
        if extraction.kind == "opiniao" and claim is None:
            return Opinion(Verdict.OPINION, "A extração identificou uma opinião.")
        if extraction.kind == "indeterminado" and claim is None:
            return Opinion(Verdict.INSUFFICIENT, "A alegação não contém todos os campos exigidos pelo comparador numérico atual."
                           if case.category == "real" else "A extração não identificou uma alegação quantificável.")
        if (extraction.kind != "fato" or claim is None or claim.document != "alegacao"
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
            if index and (doc is None or (doc.period != fact.period and not (
                    case.category == "real" and doc.period == "não informado"
            )) or not grounded(fact, doc.text)):
                rejected.append(fact.document)
                continue
            fact_id = f"f{index}" if index else "alegacao"
            extracted[fact_id] = fact
            env.find_template("fato").assert_fact(
                id=fact_id, entidade=fact.entity.strip().casefold(), metrica=fact.metric.strip().casefold(),
                periodo=fact.period, unidade=fact.unit.strip().casefold(), valor=fact.value,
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
