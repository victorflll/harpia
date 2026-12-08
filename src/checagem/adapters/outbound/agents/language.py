from typing import Literal

from pydantic import BaseModel, Field, field_validator

from checagem.application import LLM, AgentUnavailable
from checagem.domain import Case, Opinion, Verdict

from ..llm.prompting import document_id, request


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


class EvidencePosition(BaseModel):
    document: str
    quote: str = Field(min_length=1)
    stance: Literal["apoia", "contraria", "neutra"]
    coverage: Literal["completa", "parcial"]


class DocumentaryAssessment(Assessment):
    evidence: list[EvidencePosition]



ASSESS = """Retorne um objeto JSON conforme este schema. Para citar um documento
do dossiê, use apenas o valor exato de documents[].id (por exemplo,
{"document":"D3"}). O sistema exibe o texto original desse documento.
Para citar a própria publicação, use document="alegacao" e quote com um trecho
literal da publicação. Para sustentar ou contradizer, cite também pelo menos um
documento do dossiê. Use o código de verdict sem acentos indicado no schema.
Liste lacunas em missing."""


class LanguageAgent:
    def __init__(self, client: LLM):
        self.client = client

    def assess(self, case: Case) -> Opinion:
        v2 = (case.context or {}).get("protocol_version") == "2"
        schema = ReferencedAssessment if case.category == "real" else DocumentaryAssessment if v2 else Assessment
        instructions = ASSESS
        if v2:
            instructions += ("\nPreencha evidence para cada documento, com quote literal, orientação do conteúdo "
                             "e cobertura da proposição (completa/parcial). Avalie o conteúdo, não estime "
                             "probabilidades de confiabilidade. Qualificações de confiabilidade são tratadas por outro agente. "
                             "Diferencie contradição explícita de ausência de evidência. Em citations, cite IDs exatos. "
                             "Em evidence use APENAS IDs de documents: a própria alegação NÃO é evidência "
                             "e nunca deve aparecer em evidence, embora possa aparecer em citations.")
        if case.category == "real":
            instructions += "\nRetorne citations apenas com document, usando IDs exatos do dossiê. O servidor anexa o texto original. Não gere trechos."
            instructions += ("\nMetadados desconhecidos de período e vigência são lacunas, não provas de falsidade. "
                             "Avalie o que o texto coletado efetivamente documenta e explique a ligação com a alegação. "
                             "Use insuficiente quando o conteúdo não permite estabelecer o contexto necessário. "
                             "Um rótulo categórico deve cobrir o núcleo factual completo, incluindo datas, números, autoria e "
                             "qualificadores que descrevem fatos. Rótulos avaliativos ou ideológicos (por exemplo, "
                             "\"governo de esquerda\", \"desastroso\") não são verificáveis e não impedem o veredito "
                             "sobre o núcleo factual; mencione-os como opinião na justificativa. "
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
        ignored = []
        if v2:
            ignored = [row.model_dump() for row in assessment.evidence if row.document == 'alegacao']
            assessment.evidence = [row for row in assessment.evidence if row.document != 'alegacao']
            for evidence in assessment.evidence:
                evidence.document = document_id(case, evidence.document, evidence.quote)
                if evidence.document == "alegacao" or evidence.quote not in texts.get(evidence.document, ""):
                    raise AgentUnavailable("Orientação documental sem trecho literal válido.")
        details = assessment.model_dump(mode="json")
        if ignored:
            details['discarded_self_evidence'] = ignored
        return Opinion(assessment.verdict, assessment.rationale, details)
