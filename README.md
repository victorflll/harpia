# Harpia · checagem política multiagente

Quatro agentes de IA (regras, rede bayesiana, LLM e neuro-simbólico) analisam a mesma alegação, e um coordenador dá o veredito: **sustentada**, **contradita**, **evidência insuficiente** ou **fora do escopo factual**.

Como o sistema funciona por dentro, as políticas de decisão e os resultados das rodadas estão em [docs/sistema.md](docs/sistema.md).

## Requisitos

- Python 3.12 a 3.14
- [uv](https://docs.astral.sh/uv/)
- Uma chave da API da OpenAI, necessária só para as análises completas

## Instalação

Na raiz do projeto:

```sh
uv sync --locked
uv run --locked python scripts/gerar_base.py
```

O segundo comando gera a base sintética (`src/checagem/data/casos.json`, `gabaritos.json` e `amostra.json`). Ela não fica no repositório, e o painel não abre sem ela.

Crie um arquivo `.env` na raiz com a sua chave:

```sh
OPENAI_API_KEY=sua-chave
```

O modelo padrão é o `gpt-5-mini`. Para trocar, adicione `CHECAGEM_MODELO=outro-modelo` ao `.env`. Para usar outro provedor compatível com Chat Completions, defina também `CHECAGEM_API_URL` (terminada em `/v1`) e `CHECAGEM_API_KEY`.

## Abrir o painel

```sh
uv run --locked uvicorn checagem.adapters.web:app --host 127.0.0.1 --port 8000
```

Abra <http://127.0.0.1:8000>. Para ir direto à base real, use <http://127.0.0.1:8000/?base=real>.

O servidor lê as bases ao iniciar. Depois de regenerar ou editar dados, reinicie o servidor.

## Usar o painel

No topo, escolha a base: **Sintética · 100 casos** (município fictício de Porto Neblina) ou **Real · 137 checagens** (debate Lula × Flávio Bolsonaro na Globo). O botão **Tema escuro** alterna o visual.

### 01 · Matriz de casos

- Cada linha é um caso, e cada coluna mostra o voto de um agente.
- **Amostra** mostra 10 casos e **Todos** mostra a base inteira.
- **Analisar N pendentes** roda, em sequência, os casos do recorte que ainda não têm análise completa salva. **Reanalisar todos** roda o recorte inteiro de novo. **Parar após este caso** interrompe o lote.
- **Sortear amostra** gera outra amostra proporcional e mostra a semente. O sorteio vale até você recarregar a página.
- **Mostrar gabarito** exibe a resposta esperada de cada caso.
- A busca só filtra o que aparece na tela.

### 02 · Dossiê e decisão

Clique num caso para abrir o dossiê. Nesta visão você encontra:

- a alegação e o contexto da fala, isto é, quem disse, para quem, em qual evento e quem publicou a checagem (somente na base real);
- o veredito do coordenador e a linha **Como cada agente votou**;
- os pareceres de cada agente e os documentos do dossiê.

Botões:

- **Analisar com API** roda os quatro agentes neste caso, com duas chamadas ao modelo. Na base real, a primeira análise de cada caso também faz uma busca web por fontes extras (uma chamada a mais), guardada em cache. Os documentos encontrados aparecem marcados com "Encontrada na busca web".
- **Coletar ou atualizar fontes citadas** (só na base real) baixa os textos dos links citados, sem gastar API.
- **Consultar gabarito de referência** mostra a resposta esperada.

### 03 · Ablação

Compara o sistema completo com versões sem cada agente, usando os casos já analisados na sessão. Não faz chamadas extras à API.

## Onde ficam as análises

Toda análise feita com API é acrescentada a `resultados/analises.jsonl`, uma linha por análise, com data e modelo. Nada é sobrescrito. Ao abrir o painel, cada caso mostra a análise mais recente. Rodar de novo cria uma versão nova, e as antigas continuam no arquivo.

Na matriz, **Analisar pendentes** roda só os casos do recorte sem análise completa salva, e **Reanalisar todos** refaz o recorte inteiro, gravando versões novas. O painel também lembra a base escolhida e se o gabarito estava visível.

Para refazer a busca web de um caso, apague `.cache/checagem/buscas/<ID>.json`.

## Linha de comando

A CLI usa a base sintética:

```sh
uv run --locked checagem caso C009
uv run --locked checagem caso C090 --json
uv run --locked checagem caso --arquivo meu_caso.json
uv run --locked checagem avaliar --json > resultados.json
uv run --locked checagem avaliar --todos
```

`avaliar` usa a amostra de 10 casos, ou os 100 com `--todos`, e roda as quatro ablações. Ela termina com código 2 quando falta configuração e com código 1 quando algum agente ficou indisponível.

Para analisar um caso próprio com `--arquivo`, copie o formato de um item de `src/checagem/data/casos.json`.

## Atualizar a base real

```sh
uv run --with requests --with beautifulsoup4 python scripts/real/gerar_base.py
uv run --locked python scripts/real/adaptar_base.py
```

O primeiro comando baixa as 137 checagens do Ranking dos Políticos para `base_debate_globo.json`. O segundo separa alegações, contexto, gabaritos e referências em `src/checagem/data/real/`. Reexecutar o adaptador substitui anotações manuais feitas em `referencias.json`.

## Testes

```sh
uv run --locked pytest -q
```

Os testes não chamam a API: usam um cliente de linguagem simulado.
