"""Regenera a base original de Porto Neblina e seu manifesto."""
import json
import random
from pathlib import Path

from checagem.domain.sampling import SEED, sample

ROOT = Path(__file__).resolve().parents[1] / "src" / "checagem" / "data"
PROJECTS = [
    ("Viaduto Lua Nova", "valor pago", "reais", "Balancete de pagamentos"),
    ("Centro Vento Sul", "valor pago", "reais", "Extrato da tesouraria"),
    ("Ponte Girassol", "valor pago", "reais", "Demonstrativo financeiro"),
    ("Escola Cedro", "salas entregues", "salas", "Termo de recebimento"),
    ("Ciclovia Maré Alta", "extensão entregue", "metros", "Boletim de medição"),
    ("Parque dos Ipês", "mudas plantadas", "mudas", "Relatório ambiental"),
    ("Linha Horizonte", "viagens realizadas", "viagens", "Relatório operacional"),
    ("Biblioteca Aurora", "livros incorporados", "livros", "Inventário público"),
    ("Feira Sete Fontes", "bancas instaladas", "bancas", "Relatório de vistoria"),
    ("Distrito das Dunas", "luminárias substituídas", "luminárias", "Ordem de serviço encerrada"),
]
SCENARIOS = [
    "claro", "ambiguo", "claro", "dados_faltantes", "claro",
    "conflito", "claro", "ambiguo", "dados_faltantes", "conflito",
]


def create(project_index: int, year_index: int) -> tuple[dict, dict]:
    entity, metric, unit, record = PROJECTS[project_index]
    category = SCENARIOS[year_index]
    year = str(2015 + year_index)
    previous = str(int(year) - 1)
    value = (project_index + 2) * (year_index + 3) * (10000 if unit == "reais" else 3)
    other = value - (10000 if unit == "reais" else 2)
    documents = []

    def statement(amount: int, period: str = year, measure: str = metric) -> str:
        return f"{entity} registrou {measure} de {amount} {unit} em {period}."

    def doc(text, origin, kind="primaria", period=year, version="vigente", signal=None):
        doc_id = f"D{len(documents) + 1}"
        documents.append(dict(id=doc_id, text=text, origin=origin, kind=kind,
                              period=period, version=version, signal=signal))
        return doc_id

    decisive = []
    missing = None
    verdict = "evidência insuficiente"
    publication = f"Em Porto Neblina, {statement(value)}"
    if category == "claro":
        supported = (project_index + year_index) % 2 == 0
        observed = value if supported else other
        verdict = "sustentada" if supported else "contradita"
        rationale = f"O documento primário registra {observed} {unit} para a métrica e o período alegados."
        decisive = [doc(f"{record}. {statement(observed)}", "Secretaria gestora",
                        signal="apoia" if supported else "contraria")]
        if project_index % 2:
            doc(statement(value if not supported else other), "Boletim arquivado", version="superada")
    elif category == "ambiguo":
        if project_index % 2:
            decisive = [doc(statement(value), "Secretaria gestora"),
                        doc(statement(other), "Controladoria municipal")]
            rationale = "Os dois documentos primários vigentes registram valores incompatíveis."
            missing = "Retificação ou conciliação oficial dos dois registros."
        else:
            publication = f"Na minha opinião, {entity} foi a melhor iniciativa de Porto Neblina em {year}."
            verdict = "fora do escopo factual"
            rationale = "Melhor é um juízo de valor sem critério de comparação especificado."
    elif category == "dados_faltantes":
        if project_index % 2:
            doc(f"{record}. {statement(value, previous)}", "Arquivo municipal", period=previous)
            missing = f"Documento primário referente a {year}."
        else:
            doc(f"{entity}: o número final não consta no {record.lower()} de {year}.", "Secretaria gestora")
            missing = f"Registro que informe {metric} em {year}."
        rationale = "O dossiê não contém o valor da métrica para o período alegado."
    else:
        doc(statement(value), "Jornal das Colinas", "secundaria", signal="apoia")
        doc(statement(value), "Rádio Neblina", "secundaria", signal="apoia")
        if year_index == 5:
            verdict = "contradita"
            detail = f" {statement(value, measure='valor autorizado')}" if unit == "reais" else ""
            decisive = [doc(f"{record}. {statement(other)}{detail}", "Secretaria gestora")]
            rationale = f"O primário vigente registra {other} {unit}; os indícios secundários apoiam a publicação."
        else:
            doc(statement(value, previous), "Arquivo municipal", period=previous)
            rationale = "Os indícios secundários apoiam a publicação, mas o primário cobre outro período."
            missing = f"Documento primário referente a {year}."

    return (dict(category=category, publication=publication, period=year, documents=documents),
            dict(verdict=verdict, rationale=rationale, decisive=decisive, missing=missing))


def main():
    rows = [create(project, year) for project in range(10) for year in range(10)]
    rng = random.Random(SEED)
    rng.shuffle(rows)
    cases = []
    golds = {}
    for number, (case, gold) in enumerate(rows, 1):
        case_id = f"C{number:03}"
        cases.append({"id": case_id, **case})
        golds[case_id] = gold
    rng.shuffle(cases)
    manifest = sample({case["id"]: case["category"] for case in cases})
    for name, data in (("casos", cases), ("gabaritos", golds), ("amostra", manifest)):
        (ROOT / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
