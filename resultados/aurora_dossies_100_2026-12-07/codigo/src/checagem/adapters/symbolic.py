import re
import unicodedata

import clips

from ..domain import Case, Opinion, Verdict
from .files import DATA


def engine(filename: str) -> clips.Environment:
    env = clips.Environment()
    env.load(str(DATA / filename))
    return env


def trace(env: clips.Environment) -> list[dict]:
    return sorted(
        ({"regra": str(fact["regra"]), "documento": fact["id"]}
         for fact in env.facts() if fact.template.name == "rastro"),
        key=lambda row: (row["documento"], row["regra"]),
    )


STOPWORDS = set("""a o as os de da do das dos em no na nos nas um uma uns umas que se com por para pelo pela
pelos pelas como mais menos muito muita muitos muitas sobre entre quando onde quem qual quais isso esse essa este
esta aquele aquela tambem ainda porque entao mesmo mesma depois antes agora sempre nunca todo toda todos todas outro
outra outros estar estava tinha teve fazer feito fizemos voces nosso nossa dele dela deles delas inclusive alguem
alguma algum nenhum nada tudo aquilo assim tanto tanta afirma disse diz""".split())


def terms(text: str) -> set[str]:
    """Radicais de 5 letras das palavras de conteúdo, sem acento; números com 2+ dígitos."""
    plain = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return {word[:5] for word in re.findall(r"[a-z0-9]+", plain)
            if word.isdigit() and len(word) > 1 or len(word) >= 5 and word not in STOPWORDS}


def published(doc) -> str | None:
    dates = [ref.value[:10] for ref in doc.temporal if ref.kind == "publicacao" and ref.status == "explicito"]
    return dates[0] if dates else None


def years(references, origins) -> set[int]:
    return {int(ref.value[:4]) for ref in references
            if ref.origin in origins and re.match(r"(19|20)\d{2}", ref.value) and ref.kind != "publicacao"}


def real_signals(case: Case, doc) -> dict:
    """Sinais objetivos que as regras CLIPS usam para admitir ou excluir uma fonte real."""
    context = case.context or {}
    event = context.get("data_do_evento")
    date = published(doc)
    claim_years = years(case.temporal, {"alegacao"})
    doc_years = years(doc.temporal, {"texto_fonte"})
    if not claim_years or not doc_years:
        period = "desconhecido"
    else:
        # Compatível se algum ano do documento estiver a até um ano de algum ano da fala.
        period = "compativel" if any(abs(a - b) <= 1 for a in claim_years for b in doc_years) else "incompativel"
    claim_terms = terms(case.publication + " " + context.get("resumo_da_publicacao", ""))
    return {
        "origem": doc.found_by,
        "publicacao": "desconhecida" if not (date and event) else "posterior" if date >= event else "anterior",
        "termos": len(claim_terms & terms(doc.text)),
        "anos": period,
    }


class RulesAgent:
    def assess(self, case: Case) -> Opinion:
        real = case.category == "real"
        v2 = (case.context or {}).get("protocol_version") == "2"
        env = engine("fontes_reais.clp" if real else "admissibilidade_v2.clp" if v2 else "admissibilidade.clp")
        for doc in case.documents:
            extra = real_signals(case, doc) if real else {}
            env.find_template("documento").assert_fact(
                id=doc.id, tipo=doc.kind, periodo=doc.period, alvo=case.period, versao=doc.version, **extra
            )
        env.run()
        admissible = sorted(fact["id"] for fact in env.facts() if fact.template.name == "admissivel")
        details = {"admissible": admissible, "trace": trace(env)}
        if real:
            details["excluded"] = [
                {"document": fact["id"], "message": fact["motivo"]}
                for fact in env.facts() if fact.template.name == "excluido"
            ]
            details["warnings"] = [
                {"document": fact["id"], "message": fact["motivo"]}
                for fact in env.facts() if fact.template.name == "aviso"
            ]
        return Opinion(Verdict.INSUFFICIENT,
                       "Filtro de fontes disponíveis para análise." if real else "Filtro de admissibilidade documental.",
                       details)
