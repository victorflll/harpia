"""Referências temporais com proveniência, sem inferir datas ausentes."""

from dataclasses import replace
from datetime import datetime
import json
import re
from urllib.parse import urlsplit

from dateparser import parse
from lxml import etree, html

from checagem.domain import TemporalReference

YEAR = r"(?:18|19|20|21)\d{2}"
MONTH = (r"(?:janeiro|fevereiro|março|abril|maio|junho|julho|agosto|setembro|"
         r"outubro|novembro|dezembro|jan\.?|fev\.?|mar\.?|abr\.?|mai\.?|jun\.?|"
         r"jul\.?|ago\.?|set\.?|out\.?|nov\.?|dez\.?)")
TOKENS = re.compile(
    rf"(?P<range>\bentre\s+{YEAR}\s+e\s+{YEAR}\b|\b{YEAR}\s*(?:[–—/-]|a|até)\s*{YEAR}\b)"
    rf"|(?P<iso>\b{YEAR}-\d{{2}}-\d{{2}}\b)"
    rf"|(?P<full>\b\d{{1,2}}/\d{{1,2}}/{YEAR}\b"
    rf"|\b\d{{1,2}}\s+(?:de\s+)?{MONTH}\s+(?:de\s+)?{YEAR}\b)"
    rf"|(?P<month>\b{MONTH}\s+(?:de\s+)?{YEAR}\b)"
    rf"|(?P<incomplete>\b\d{{1,2}}/\d{{1,2}}\b"
    rf"|\b\d{{1,2}}\s+(?:de\s+)?{MONTH}\b)"
    rf"|(?P<year>\b{YEAR}\b)"
    r"|(?P<relative>\b(?:hoje|ontem|ano passado|neste ano|este ano)\b)",
    re.IGNORECASE,
)
START = re.compile(
    r"(?:em vigor\s+(?:desde|a partir de|a partir do dia)|"
    r"(?:entrou|entra) em vigor\s+(?:em|no dia)|vigente desde|"
    r"vigência\s+(?:desde|a partir de|iniciada em))\s*$", re.IGNORECASE
)
END = re.compile(
    r"(?:vigência|vigente|em vigor)[^.;\n]{0,60}(?:até|termina em|encerra-se em)\s*$",
    re.IGNORECASE,
)
PUBLISHED = re.compile(r"(?:publicad[oa]|publicação)\s*(?:em|:)?\s*$", re.IGNORECASE)
UPDATED = re.compile(r"(?:atualizad[oa]|atualização)\s*(?:em|:)?\s*$", re.IGNORECASE)
PERIOD = re.compile(
    r"(?:em|no ano de|nos anos de|referentes? a|relativ[oa]s? a|"
    r"exercício(?: de)?|durante(?: o ano de)?|ano-base|(?:dados|balanço|levantamento|registros|estatísticas)(?: são)? de)\s*$", re.IGNORECASE
)
META_FIELDS = {
    "article:published_time": "publicacao", "datepublished": "publicacao",
    "date": "publicacao", "pubdate": "publicacao", "publishdate": "publicacao",
    "article:modified_time": "atualizacao", "datemodified": "atualizacao",
    "last-modified": "atualizacao",
}


def normalize(raw: str, precision: str = "dia") -> str | None:
    try:
        return datetime.fromisoformat(raw.strip().replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        pass
    if not re.search(YEAR, raw):
        return None
    settings = {"DATE_ORDER": "DMY", "STRICT_PARSING": precision == "dia",
                "REQUIRE_PARTS": ["year", "month"], "PREFER_DAY_OF_MONTH": "first"}
    parsed = parse(raw, languages=["pt", "en"], settings=settings)
    if not parsed:
        return None
    return parsed.strftime("%Y-%m") if precision == "mes" else parsed.date().isoformat()


def context(text: str, start: int, end: int) -> str:
    newline = text.rfind("\n", 0, start)
    sentence = text.rfind(". ", 0, start)
    left = max(newline + 1 if newline >= 0 else 0, sentence + 2 if sentence >= 0 else 0)
    boundaries = [position for delimiter in ("\n", ". ")
                  if (position := text.find(delimiter, end)) >= 0]
    right = min(boundaries) + 1 if boundaries else len(text)
    if right - left > 650:
        left = max(left, start - 180)
        right = min(right, end + 380)
        if left > 0 and not text[left - 1].isspace():
            boundary = text.find(" ", left, start)
            if boundary >= 0:
                left = boundary + 1
        if right < len(text) and not text[right].isspace():
            boundary = text.rfind(" ", end, right)
            if boundary >= end:
                right = boundary
    return text[left:right].strip()


def extract_text(text: str, origin: str = "texto_fonte") -> tuple[TemporalReference, ...]:
    mentions = []
    for match in TOKENS.finditer(text):
        raw, token = match[0], match.lastgroup
        quote = context(text, match.start(), match.end())
        before = text[max(0, match.start() - 100):match.start()]
        status = "explicito"
        if token == "year" and not PERIOD.search(before):
            after = text[match.end():match.end() + 35]
            if re.search(r"(?:R\$|US\$|€)\s*$", before) or re.match(
                r"\s*(?:reais|pessoas|salas|obras|metros|unidades|leitos|viagens|livros|luminárias|servidores|milhões|bilhões|%)\b", after,
                re.IGNORECASE,
            ):
                continue
        legal = token == "range" and "/" in raw and re.search(
            r"(?:acórdão|lei|decreto|portaria|resolução|processo|instrução normativa)\s*(?:n[.º°o\s]*)?$",
            before, re.IGNORECASE,
        )
        if legal:
            value, precision, kind = re.findall(YEAR, raw)[-1], "ano", "ano_referencia_legal"
        elif token == "range":
            years = re.findall(YEAR, raw)
            value, precision, kind = "–".join(years), "intervalo", "periodo_dados"
            if years[0] > years[-1]:
                status = "ambiguo"
        elif token == "year":
            value, precision = raw, "ano"
            kind = "periodo_dados" if PERIOD.search(before) else "referencia_temporal"
        elif token in {"incomplete", "relative"}:
            value, precision, kind, status = raw, "incompleta", "referencia_temporal", "ambiguo"
        else:
            precision = "mes" if token == "month" else "dia"
            normalized = normalize(raw, precision)
            value = normalized or raw
            kind = "periodo_dados" if PERIOD.search(before) else "referencia_temporal"
            if normalized is None:
                status = "ambiguo"
        if START.search(before):
            kind = "vigencia" if token == "range" else "inicio_vigencia"
        elif END.search(before):
            kind = "fim_vigencia"
        elif token == "range" and re.search(r"vigência\s*:?\s*$", before, re.IGNORECASE):
            kind = "vigencia"
        elif PUBLISHED.search(before):
            kind = "publicacao_mencionada"
        elif UPDATED.search(before):
            kind = "atualizacao_mencionada"
        mentions.append(TemporalReference(kind, value, quote, origin, precision, status))
    return unique(mentions)


def unique(mentions) -> tuple[TemporalReference, ...]:
    result, seen = [], set()
    for mention in mentions:
        key = (mention.kind, mention.value, mention.origin, mention.precision, mention.status,
               "" if mention.origin == "metadados_html" else mention.quote)
        if key not in seen:
            seen.add(key)
            result.append(mention)
    return tuple(result)


def page_dates(content: bytes) -> tuple[TemporalReference, ...]:
    try:
        root = html.fromstring(content)
    except (etree.ParserError, ValueError):
        return ()
    mentions = []

    def record(kind, value, quote):
        if not isinstance(value, str) or not value.strip():
            return
        normalized = normalize(value)
        if normalized:
            mentions.append(TemporalReference(kind, normalized, quote, "metadados_html", "dia"))

    for meta in root.xpath("//meta[@content]"):
        name = (meta.get("property") or meta.get("name") or meta.get("itemprop") or "").lower()
        if name in META_FIELDS:
            record(META_FIELDS[name], meta.get("content"), etree.tostring(meta, encoding="unicode"))
    for time in root.xpath("//time[@datetime]"):
        name = (time.get("itemprop") or "").lower()
        if name in META_FIELDS:
            record(META_FIELDS[name], time.get("datetime"), etree.tostring(time, encoding="unicode"))

    def json_dates(data):
        if isinstance(data, list):
            for item in data:
                json_dates(item)
        elif isinstance(data, dict):
            for name, kind in (("datePublished", "publicacao"), ("dateModified", "atualizacao")):
                if name in data:
                    record(kind, data[name], json.dumps({name: data[name]}, ensure_ascii=False))
            for value in data.values():
                if isinstance(value, (list, dict)):
                    json_dates(value)

    for raw in root.xpath('//script[@type="application/ld+json"]/text()'):
        try:
            json_dates(json.loads(raw))
        except (ValueError, TypeError):
            continue
    return unique(mentions)


def source_temporal(text: str, title: str, url: str, metadata=()) -> tuple[TemporalReference, ...]:
    mentions = [*metadata, *extract_text(text)]
    for mention in extract_text(title, "titulo_referencia"):
        kind = "publicacao" if mention.precision == "dia" else mention.kind
        mentions.append(replace(mention, kind=kind, status="indicio" if mention.status == "explicito" else mention.status))
    for match in re.finditer(rf"/({YEAR})/(\d{{2}})/(\d{{2}})(?:/|$)", urlsplit(url).path):
        raw = "-".join(match.groups())
        value = normalize(raw)
        if value:
            mentions.append(TemporalReference("publicacao", value, url, "url_fonte", "dia", "indicio"))
    publications = {mention.value for mention in mentions if mention.kind == "publicacao"}
    if len(publications) > 1:
        mentions = [replace(mention, status="ambiguo") if mention.kind == "publicacao" else mention
                    for mention in mentions]
    return unique(mentions)
