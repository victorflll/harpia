"""Normalização lexical usada por agentes que comparam termos."""
import re
import unicodedata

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
