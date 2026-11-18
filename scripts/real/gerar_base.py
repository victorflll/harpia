"""Coleta declarações e checagens publicadas pelo Ranking dos Políticos."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

URLS_ALVO = [
    "https://ranking.org.br/artigos/checagem-debate-lula-flavio-bolsonaro-globo-2-turno-2026",
    "https://aovivo.folha.uol.com.br/poder/2026/10/23/6566-flavio-bolsonaro-e-lula-participam-de-ultimo-debate-das-eleicoes-na-globo-acompanhe.shtml",
    "https://ranking.org.br/artigos/checagem-debate-lula-flavio-bolsonaro-band-2-turno-2026",
]

# Anotação do coletor: quem participa de cada evento checado. A página só traz o
# primeiro nome no título de cada seção; a descrição permite resolver referências
# como "o pai dele" sem expor o veredito da checagem.
EVENTOS = {
    URLS_ALVO[0]: {
        "nome": "Debate do 2º turno da eleição presidencial de 2026",
        "veiculo": "TV Globo",
        "data": "2026-10-23",
        "participantes": {
            "Lula": "Luiz Inácio Lula da Silva, presidente da República e candidato à reeleição pelo PT",
            "Flávio Bolsonaro": "Flávio Bolsonaro, senador e candidato à Presidência; filho do ex-presidente Jair Bolsonaro",
        },
    },
}


def extrair_checagens(html: str, url: str) -> list[dict]:
    """Lê cada checagem no mesmo bloco, preservando rótulo e fontes."""
    soup = BeautifulSoup(html, "html.parser")
    evento = EVENTOS.get(url)
    publicado = soup.select_one('meta[property="article:published_time"]')
    titulo = soup.select_one('meta[property="og:title"]')
    checagem = {
        "publicado_por": "Ranking dos Políticos",
        "titulo": titulo["content"] if titulo else "",
        "publicado_em": publicado["content"][:10] if publicado else "",
    }
    registros = []
    for bloco in soup.select("details"):
        corpo = bloco.select_one(".bd")
        if corpo is None:
            continue
        frase = ""
        contexto = []
        for paragrafo in corpo.find_all("p"):
            texto = paragrafo.get_text(" ", strip=True)
            if texto.startswith("O que disse:"):
                frase = texto.removeprefix("O que disse:").strip()
            elif texto.startswith("O que dizem os dados:"):
                contexto.append(texto.removeprefix("O que dizem os dados:").strip())

        etiqueta = bloco.select_one("summary .tag")
        veredito = etiqueta.get_text(" ", strip=True) if etiqueta else ""
        if not (frase and veredito and contexto and all(contexto)):
            raise ValueError("Checagem incompleta. Confira o HTML da fonte antes de exportar.")

        fontes = [
            {"titulo": link.get_text(" ", strip=True), "url": urljoin(url, link["href"])}
            for link in corpo.select(".fo a[href]")
            if urljoin(url, link["href"]).startswith(("https://", "http://"))
        ]
        falante = interlocutor = None
        if evento:
            secao = bloco.find_previous("h2")
            nomes = [nome for nome in evento["participantes"] if secao and nome in secao.get_text()]
            if len(nomes) != 1:
                raise ValueError(f"Falante não identificado para: {frase[:60]}")
            falante = nomes[0]
            interlocutor = next(nome for nome in evento["participantes"] if nome != falante)
        tema = bloco.find_previous("h3")
        resumo = bloco.select_one("summary .cl")
        registros.append({
            "id": len(registros) + 1,
            "frase": frase,
            "falante": falante,
            "interlocutor": interlocutor,
            # Só o tema antes dos dois-pontos: o subtítulo às vezes adianta o veredito.
            "tema": tema.get_text(" ", strip=True).split(":")[0] if tema else None,
            "resumo": resumo.get_text(" ", strip=True) if resumo else None,
            "evento": evento,
            "checagem": checagem,
            "veredito": veredito,
            "contexto": "\n\n".join(contexto),
            "fonte_url": url,
            "fontes": fontes,
        })

    if not registros:
        raise ValueError("Nenhuma checagem encontrada. O HTML pode ter mudado ou a fonte usar outro formato.")
    return registros


def construir_base_debate(url: str, arquivo_saida: str = "dados.json") -> list[dict]:
    print(f"Baixando conteúdo de {url}", flush=True)
    response = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    response.raise_for_status()
    registros = extrair_checagens(response.text, url)
    destino = Path(arquivo_saida)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=destino.parent, delete=False) as arquivo:
        temporario = Path(arquivo.name)
        try:
            json.dump(registros, arquivo, ensure_ascii=False, indent=2)
            arquivo.write("\n")
        except Exception:
            temporario.unlink(missing_ok=True)
            raise
    temporario.replace(destino)
    print(f"Base salva em {destino.resolve()}. {len(registros)} checagens extraídas.", flush=True)
    return registros


if __name__ == "__main__":
    try:
        construir_base_debate(URLS_ALVO[0], "base_debate_globo.json")
    except (requests.RequestException, ValueError) as erro:
        raise SystemExit(f"Falha na coleta: {erro}") from erro
