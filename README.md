# Harpia · checagem política multiagente

Quatro agentes de IA (regras, rede bayesiana, LLM e neuro-simbólico) analisam a mesma alegação, e um coordenador dá o veredito: **sustentada**, **contradita**, **evidência insuficiente** ou **fora do escopo factual**.

A coordenação atual, o desenho da base e a avaliação estão em [docs/coordenacao.md](docs/coordenacao.md). A fonte metodológica e os critérios autorais estão em [docs/protocolo.md](docs/protocolo.md). A conferência com o enunciado e os registros está em [docs/revisao_relatorio.md](docs/revisao_relatorio.md). A arquitetura hexagonal e o mapa de pastas estão em [docs/sistema.md](docs/sistema.md).

## Atalhos

O `Makefile` reúne os comandos mais usados. Rode `make` para ver a lista; por exemplo, `make testes`, `make painel`, `make caso ID=B027` e `make reproduzir`.

## Requisitos

- Python 3.12 a 3.14
- [uv](https://docs.astral.sh/uv/)
- Uma chave da API da OpenAI, necessária só para as análises completas

## Instalação

Na raiz do projeto:

```sh
uv sync --locked
uv run --locked python scripts/gerar_base_debate.py
```

O projeto inclui 100 cenários sintéticos adaptados de 100 alegações distintas entre as 137 coletadas do debate. A República de Aurora, seus participantes e documentos são fictícios. Cada caso nasce de uma ficha autoral (alegação, documentos núcleo e papéis extras: outro período, versão superada, fonte secundária independente ou contexto), e o gerador monta os dossiês com semente 42, reproduzindo os mesmos arquivos. O manifesto separa 30 casos de desenvolvimento e 70 de teste, estratificados por categoria e sem origem repetida. Famílias linguísticas podem aparecer nos dois recortes.

Crie um arquivo `.env` na raiz com a sua chave:

```sh
OPENAI_API_KEY=sua-chave
```

O modelo padrão é o `gpt-5-mini`. Para trocar, adicione `CHECAGEM_MODELO=outro-modelo` ao `.env`. Para usar outro provedor compatível com Chat Completions, defina também `CHECAGEM_API_URL` (terminada em `/v1`) e `CHECAGEM_API_KEY`.

## Abrir o painel

```sh
uv run --locked uvicorn checagem.adapters.inbound.web:app --host 127.0.0.1 --port 8000
```

Abra <http://127.0.0.1:8000>. Para ir direto à base real, use <http://127.0.0.1:8000/?base=real>.

O servidor lê as bases ao iniciar. Depois de regenerar ou editar dados, reinicie o servidor.

## Usar o painel

No topo, escolha a base: **Adaptada do debate · 100 casos** (República fictícia de Aurora) ou **Real · 137 checagens** (debate Lula × Flávio Bolsonaro na Globo). O botão **Tema escuro** alterna o visual.

A base adaptada utiliza IDs B001–B100. As partições ficam em `desenho.json` e não mudam com o sorteio da interface. As bases anteriores, de IDs Sxxx e Cxxx, continuam disponíveis em seus arquivos e para consulta individual na CLI. Os resultados antigos não são associados aos novos casos.

O painel abre a **Rodada do relatório**, com os 100 resultados de 07/12/2026 e suas cinco configurações. A leitura desses resultados não faz chamadas à API. O seletor **Resultados** permite consultar **Análises mais recentes**, que sobrepõem as reanálises do painel à rodada original. Uma reanálise muda para essa visão automaticamente, preservando o experimento congelado.

### 01 · Matriz de casos

- Cada linha é um caso, e cada coluna mostra a contribuição de um agente. Regras filtram fontes, sem voto factual independente.
- **Amostra** mostra 10 casos e **Todos** mostra a base inteira.
- **Analisar N pendentes** roda, em sequência, os casos do recorte sem resultado salvo. Falhas de validação já registradas não provocam uma nova chamada automática. **Reanalisar todos** roda o recorte inteiro de novo. **Parar após este caso** interrompe o lote.
- **Sortear amostra** gera outra amostra proporcional e mostra a semente. O sorteio vale até você recarregar a página.
- **Mostrar gabarito** exibe a resposta esperada de cada caso.
- A busca só filtra o que aparece na tela.

### 02 · Dossiê e decisão

Clique num caso para abrir o dossiê. Nesta visão você encontra:

- a alegação e o contexto da fala, isto é, quem disse, para quem, em qual evento e quem publicou a alegação ou checagem;
- o veredito do coordenador e a linha **Contribuições dos agentes**;
- os pareceres de cada agente e os documentos do dossiê;
- o detalhe **Origem e adaptação deste caso**, com a alegação original e sua publicação de origem. Esses dados de proveniência não são enviados aos agentes.

Botões:

- **Analisar com API** roda os quatro agentes neste caso, com duas chamadas ao modelo. Na base real, a primeira análise de cada caso também faz uma busca web por fontes extras (uma chamada a mais), guardada em cache. Os documentos encontrados aparecem marcados com "Encontrada na busca web".
- **Coletar ou atualizar fontes citadas** (só na base real) baixa os textos dos links citados, sem gastar API.
- **Consultar gabarito de referência** mostra a resposta esperada.

### 03 · Ablação

Compara o sistema completo com versões sem cada agente. Há recortes para os **100 casos**, os **70 de teste**, os **30 de desenvolvimento** e a **amostra atual de 10**. Os recortes de teste e desenvolvimento utilizam o manifesto congelado. Casos com falha de agente continuam na comparação.

Gráficos mostram acertos e distribuição dos vereditos. A tabela de efeitos apresenta variação de acertos, abstenções, decisões alteradas, acertos perdidos e erros corrigidos pela remoção. A tabela individual destaca mudanças e permite abrir a justificativa e o posterior de cada configuração. O botão de olhinho fica fora da tabela e controla a coluna final de gabarito.

Os quatro agentes recebem o mesmo caso e executam independentemente em paralelo. Nas ablações, todos os pareceres mantidos são preservados, incluindo Bayes. Somente o coordenador decide novamente com uma contribuição a menos. Consultar a ablação salva não faz chamadas extras à API. Remover o parecer LLM mantém a extração neural do agente neuro-simbólico.

## Onde ficam as análises

Toda análise feita com API é acrescentada a `resultados/analises.jsonl`, uma linha por análise, com data e modelo. Nada é sobrescrito. O endpoint `/api/analises` fornece a mais recente de cada caso. A rodada do relatório vem de `resultados/aurora_dossies_100_2026-12-07/avaliacao.json`, exposta em `/api/experimento` sem prompts ou respostas HTTP brutas. O adaptador verifica se casos e gabaritos correspondem ao catálogo atual antes de associar os resultados.

Na matriz, **Analisar pendentes** roda só os casos do recorte sem resultado salvo, e **Reanalisar todos** refaz o recorte inteiro, gravando versões novas. O painel também lembra a base escolhida e se o gabarito estava visível.

Para refazer a busca web de um caso, apague `.cache/checagem/buscas/<ID>.json`.

## Linha de comando

A CLI usa a base sintética:

```sh
uv run --locked checagem caso B024
uv run --locked checagem caso B010 --json
uv run --locked checagem caso --arquivo meu_caso.json
uv run --locked checagem avaliar --json > resultados.json
uv run --locked checagem avaliar --todos
```

`avaliar` usa a amostra de 10 casos, ou os 100 com `--todos`, e roda as quatro ablações. Ela termina com código 2 quando falta configuração e com código 1 quando algum agente ficou indisponível.

Para analisar um caso próprio com `--arquivo`, utilize o formato de caso exemplificado em [docs/coordenacao.md](docs/coordenacao.md).

## Base adaptada e preservação

Os arquivos ativos ficam em `src/checagem/data/sintetica_debate/`: `casos.json`, `gabaritos.json`, `amostra.json`, `desenho.json`, `proveniencia.json` e `metadados.json`. A seleção é autoral e conserva problemas de raciocínio das falas, como anúncio versus entrega, correferência, causalidade e troca de métricas. A distribuição é 40 claros, 20 ambíguos, 20 incompletos e 20 conflitos planejados.

O dossiê é recriado para cada cenário. Seus documentos não são atribuídos às fontes reais, e os gabaritos são definidos a partir das evidências fictícias antes do sorteio e da execução. O rótulo original não é automaticamente convertido no gabarito. Proveniência e rótulos externos ficam separados das entradas dos agentes. A origem é a coleta local `base_debate_globo.json`, do Ranking dos Políticos. O repositório Verifique os Fatos foi a referência inicial da exploração, não o publicador dos documentos fictícios.

Uma cópia local anterior à adaptação (`arquivados/`, com base, scripts e manifesto de hashes) não é versionada; o teste que a confere é pulado quando ela não existe. A base anterior permanece intacta em `src/checagem/data/sintetica_v2/` e os resultados em `resultados/agentes_independentes_100_2026-11-30/`. Essa rodada teve 92/100, mas a mudança de base impede interpretar a diferença para a rodada atual como melhoria ou piora direta do sistema.

## Experimentos e resultados

Os hashes das entradas da rodada vigente estão em `resultados/aurora_dossies_100_2026-12-07/metadados.json`. Os quatro agentes e o coordenador foram mantidos. Cada caso realiza duas chamadas neurais concorrentes, e as cinco configurações preservam exatamente os pareceres mantidos.

```sh
uv run --locked python scripts/avaliar_base_sintetica.py \
  --saida resultados/aurora_dossies_100_2026-12-07 --workers 4
uv run --locked python report/reproduzir_resultados.py
uv run --locked python scripts/auditar_relatorio.py
```

<!-- RESULTADOS_DEBATE_INICIO -->
A rodada de 07/12/2026 registrou **89/100 concordâncias com os gabaritos**, com **60/70 no recorte de teste (85,7%)** e 29/30 em desenvolvimento. Ela usa a base Aurora reconstruída: temas fictícios, ao menos três documentos por caso (71 casos com documento de outro período e 37 com versão superada) e redação natural. O protocolo não cita mais "Porto Neblina" e o campo `tema` não é enviado aos modelos.

| Configuração | Acertos/100 | Acertos/70 no teste |
|---|---:|---:|
| Completo | 89 | 60 |
| Sem regras | 85 | 57 |
| Sem Bayes | 89 | 60 |
| Sem parecer LLM | 48 | 33 |
| Sem neuro-simbólico | 87 | 59 |

Regras beneficiaram quatro casos (B027, B034, B067, B100), o neuro-simbólico dois (B029, B084) e o parecer LLM 49, com oito prejuízos. Remover Bayes não mudou nenhuma decisão: ele pesa a adequação das fontes, mas nesta rodada nenhum candidato ou veto seu foi decisivo.

Dos 11 erros, oito são insuficiências que o LLM refutou (ausência de registro lida como contradição) e três são contradições que viraram abstenção por cobertura parcial. As 200 chamadas retornaram HTTP 200, com modelo `gpt-5-mini-2025-08-07`. Houve uma resposta LLM fora do esquema (B044) e 34 rejeições no neuro-simbólico; as 51 saídas não aplicáveis não são falhas. Dos 20 conflitos planejados, 18 produziram divergência.

Duas rodadas anteriores, sobre a base antiga, deram 89/100 (02/12) e 90/100 (07/12). Como a base mudou, elas não são reproduzidas pelos scripts atuais. Esse histórico fica só na cópia local e não é versionado.

<!-- RESULTADOS_DEBATE_FIM -->

O relatório e o script de reprodução ficam em `report/`, que não é versionado. Na cópia local, a reprodução confere as 500 decisões sem API. A auditoria reapresenta as respostas neurais salvas e reconstrói os 400 pareceres. O CSV está em `report/Tabelas/resultados_100.csv`. As interpretações textuais ficam vinculadas ao hash da rodada em `report/Tabelas/interpretacoes.json` e aparecem no relatório dentro de `\codex{...}`, em azul. Falhas de validação e conflitos que não se concretizam são preservados, sem seleção de uma nova resposta.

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
