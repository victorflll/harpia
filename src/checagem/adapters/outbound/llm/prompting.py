"""Montagem do pedido ao modelo, comum aos agentes LLM e neuro-simbólico."""
import json
from dataclasses import asdict

from pydantic import BaseModel, ValidationError

from checagem.application import LLM, AgentUnavailable
from checagem.domain import Case

from ..resources import DATA

PROTOCOL = (DATA / "protocolo.txt").read_text()
REAL_PROTOCOL = (DATA / "protocolo_real.txt").read_text()
PROTOCOL_V2 = (DATA / "protocolo_v2.txt").read_text()


def request(client: LLM, schema: type[BaseModel], task: str, case: Case):
    payload = asdict(case)
    del payload["category"]
    for document in payload["documents"]:
        del document["signal"]
        document.pop("reliability", None)
        document.pop("independence_group", None)
    if case.category != "real" and payload.get("context"):
        # O tema herdado da coleta real pode citar pessoas reais; não entra no cenário fictício.
        payload["context"].pop("tema", None)
    protocol = (REAL_PROTOCOL if case.category == "real" else PROTOCOL_V2
                if (case.context or {}).get("protocol_version") == "2" else PROTOCOL)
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
