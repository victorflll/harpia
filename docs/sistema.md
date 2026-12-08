# Harpia · como o sistema funciona

Documento técnico do projeto. O uso do painel e da CLI está no [README](../README.md). Atualizado em 18/11/2026.

Projeto educacional sobre cooperação entre raciocínio simbólico, probabilístico, linguístico e neuro-simbólico na checagem de alegações. Há duas bases:

- **Sintética:** 100 cenários da República fictícia de Aurora, adaptados de alegações do debate (`src/checagem/data/sintetica_debate/`). A base anterior, do município fictício de Porto Neblina, está arquivada.
- **Real:** 137 checagens publicadas pelo Ranking dos Políticos sobre o debate entre Lula e Flávio Bolsonaro na TV Globo, no 2º turno de 2026.

## Arquitetura

Arquitetura hexagonal (portas e adaptadores). As dependências apontam para dentro: o núcleo não importa adaptadores nem bibliotecas externas, e `tests/test_arquitetura.py` verifica essa regra.

```
src/checagem/
├── domain/            núcleo: entidades e regras puras (só biblioteca padrão)
│   ├── model.py       Case, Document, Opinion, Verdict, Gold
│   ├── sampling.py    amostra estratificada com semente
│   └── text.py        normalização lexical (termos de conteúdo)
├── application/       casos de uso e portas
│   ├── ports.py       Repository, Agent, LLM, AgentUnavailable
│   ├── coordinator.py política do coordenador (decide, resolve_*)
│   └── service.py     collect, compare_ablations, evaluate
├── adapters/
│   ├── inbound/       entrada: cli.py (Typer), web.py (FastAPI), static/ (painel)
│   └── outbound/      saída: implementações das portas
│       ├── agents/        rules.py (CLIPS), bayesian.py (pgmpy), language.py (LLM), neurosymbolic.py
│       ├── llm/           chat_client.py (porta LLM), prompting.py (pedido comum aos agentes neurais)
│       ├── repositories/  json_files.py (bases JSON), experiments.py (rodada congelada)
│       ├── real/          repository.py, search.py, collector.py, temporal.py (base real)
│       ├── rule_engine.py motor CLIPS compartilhado
│       └── resources.py   localização de data/
├── bootstrap.py       raiz de composição: único módulo que instancia adaptadores concretos
└── data/              casos, gabaritos, regras .clp, redes e protocolos
```

Os adaptadores de entrada só falam com `application` e `bootstrap`; os de saída não conhecem os de entrada. Os agentes ficam fora do núcleo porque cada um encapsula uma tecnologia (CLIPS, pgmpy, API do modelo) atrás da mesma porta `Agent`; quem decide entre eles é o coordenador, no núcleo.

O repositório entrega aos agentes apenas a alegação, o contexto e os documentos. Os gabaritos ficam em arquivos separados e só o avaliador os lê.

## Os quatro agentes

| Agente | Como funciona | O que entrega |
|---|---|---|
| Regras | CLIPS via CLIPSpy (`admissibilidade.clp` na base sintética, `fontes_reais.clp` na real). Descarta documentos secundários, superados ou de outro período | Documentos admissíveis, avisos e o rastro de cada regra |
| Bayesiano | Rede discreta pgmpy (`rede.json`), com veredito de três estados e sinais de presença de fonte primária, corroboração por origens distintas e contradição | Probabilidade de cada veredito e efeito de retirar cada sinal |
| LLM | Lê a alegação, o contexto e o dossiê e separa fato de opinião | Parecer, proposição analisada, lacunas e citações verificadas |
| Neuro-simbólico | O LLM extrai entidade, métrica, período, unidade e valor. Os fatos com lastro literal entram no CLIPS (`comparacao.clp`), que deriva a comparabilidade e depois o apoio ou a contradição, com tolerância de arredondamento | Relações de apoio ou contradição, com o trecho de origem. Em fala sem número, responde "não se aplica" e não vota |

Cada análise via API faz duas chamadas ao modelo: uma para o parecer e outra para a extração de fatos. Na base real, a primeira análise de cada caso faz também uma busca web. O cliente usa por padrão `https://api.openai.com/v1` com `gpt-5-mini` (`adapters/language.py`).

**Validação das saídas do LLM.** As respostas passam por esquema JSON. Cada citação precisa existir no documento indicado, literalmente na base sintética ou por ID na real. Parecer categórico sem citação a documento do dossiê é rejeitado e o agente fica indisponível. Na extração de fatos, entidade, métrica, período, unidade e valor precisam aparecer no mesmo trecho.

**Comparador numérico na base real.** Na base sintética, o lastro continua estrito: inteiro, entidade, métrica, período e unidade literais no mesmo trecho. Na base real, as regras ficam mais amplas:

- **Números:** aceita formas abreviadas e percentuais ("6 mil", "8,6 mil", "33 milhões", "52,9%"). O LLM devolve o número como está escrito (`value_text`), e o servidor recalcula o valor.
- **Tolerância:** vale o arredondamento da própria fala. "6 mil" equivale a 5.500–6.499, e "52,9%" a 52,85–52,95. Números escritos por inteiro são exatos.
- **Período da fala:** quando a fala não diz o ano, o LLM pode deduzi-lo do contexto. A dedução fica marcada com `period_inferred`.
- **Período dos documentos:** nos documentos, o ano precisa estar escrito no texto.
- **Alinhamento:** entidade e métrica são alinhadas pelo LLM entre a fala e os documentos, sem cópia literal.
- **Sem número:** em fala qualitativa, o agente responde com status "não se aplica". Ele sai da divergência e não conta como análise parcial.

**Parâmetros bayesianos.** São didáticos, definidos a priori e sem calibração empírica, também na base real. Sinais não observados são marginalizados. Origens repetidas contam uma vez para a corroboração.

## Política do coordenador

### Base sintética

O coordenador exige a interseção entre os documentos admitidos pelas regras e as relações demonstradas pelo neuro-simbólico.

- **Relações admissíveis com o mesmo resultado:** o veredito é sustentada ou contradita.
- **Relações admissíveis divergentes:** evidência insuficiente.
- **Sem relação admissível:** evidência insuficiente. A exceção é quando LLM e neuro-simbólico classificam a fala como opinião; aí o veredito é fora do escopo factual.

Bayes e LLM contextualizam a decisão e aparecem como divergência quando discordam.

### Base real

Implementada em `resolve_real`, em `application/coordinator.py`. Os passos são avaliados em ordem:

1. **Comparações numéricas** do neuro-simbólico com trecho literal e documento admissível, com prioridade para fontes primárias. Se comparações de mesma prioridade se contradizem, o resultado é evidência insuficiente.
2. **Divergência entre fontes secundárias e o LLM:** se a comparação numérica só existe em fontes secundárias e o LLM, com citações válidas, conclui o oposto, o resultado é evidência insuficiente.
3. **Parecer categórico do LLM** com citações a documentos admissíveis, quando não há comparação numérica.
4. **Evidência insuficiente** em todos os outros casos. Probabilidades bayesianas e metadados desconhecidos, sozinhos, nunca sustentam decisão categórica.

Sem o agente de regras, todos os documentos coletados são considerados, e o veredito registra uma ressalva.

## Ablação

`compare_ablations` reexecuta a política sem cada agente, reaproveitando os pareceres já obtidos, sem novas chamadas à API.

- **Base sintética:** retirar regras ou o neuro-simbólico tende a causar abstenção, porque o coordenador depende dos dois. Retirar Bayes ou o LLM reduz a explicação sem mudar o veredito.
- **Base real:** sem o neuro-simbólico, a decisão documental do LLM decide. Sem o LLM, sobram as comparações numéricas.

Na base real, Verdadeiro corresponde a sustentada e Falso a contradita. Impreciso fica fora do denominador da concordância, porque não equivale a evidência insuficiente.

## Base sintética

- **Geração:** `scripts/gerar_base.py` cruza dez temas municipais com dez cenários anuais. É determinística: reexecutar reproduz os mesmos arquivos byte a byte. Os arquivos (`casos.json`, `gabaritos.json`, `amostra.json`) não são versionados e precisam ser gerados após clonar.
- **Composição:** 40 casos claros, 20 ambíguos, 20 com dados faltantes e 20 com conflito planejado.
- **Gabaritos:** 40 com evidência insuficiente, 30 contraditas, 20 sustentadas e 10 fora do escopo factual.
- **Amostra:** usa `random.Random(42)`, estratificada por categoria (4/2/2/2), sem reposição e com embaralhamento final. Os quatro claros sorteados são contradições, então a amostra não mede acerto em apoio.

| ID | Categoria | Gabarito |
|---|---|---|
| C047 | Ambíguo | Fora do escopo factual |
| C038 | Claro | Contradita |
| C041 | Claro | Contradita |
| C090 | Conflito | Evidência insuficiente |
| C022 | Ambíguo | Fora do escopo factual |
| C006 | Claro | Contradita |
| C092 | Dados faltantes | Evidência insuficiente |
| C009 | Conflito | Contradita |
| C019 | Claro | Contradita |
| C027 | Dados faltantes | Evidência insuficiente |

- **C009:** dois sinais secundários favorecem o valor publicado, mas o documento primário distingue 240 mil reais autorizados de 230 mil pagos.
- **C090:** os secundários favorecem a publicação, mas o único primário se refere ao ano anterior.

O protocolo `protocolo.txt` adapta a [metodologia pública do Aos Fatos](https://www.aosfatos.org/webstories/como-o-aos-fatos-faz-uma-checagem/).

## Base real

### Coleta

`scripts/real/gerar_base.py` lê a página de checagem do Ranking dos Políticos e grava `base_debate_globo.json`. Para cada uma das 137 checagens, registra:

| Campo | Origem na página |
|---|---|
| `frase` | Parágrafo "O que disse" |
| `veredito` | Etiqueta do item (Verdadeiro, Falso ou Impreciso) |
| `contexto` | Parágrafo "O que dizem os dados", que é a justificativa editorial |
| `fontes` | Links citados |
| `falante` | Título da seção (`h2`): 63 falas de Lula e 74 de Flávio Bolsonaro |
| `interlocutor` | O outro participante do evento |
| `tema` | Título do bloco (`h3`), só antes dos dois-pontos, porque o subtítulo às vezes adianta o veredito |
| `resumo` | Paráfrase neutra do item ("Afirma que…", "Diz que…") |
| `evento`, `checagem` | Anotação `EVENTOS` no script, mais o título e a data de publicação da página |

A descrição dos participantes é uma anotação do coletor. Ela permite resolver referências como "o pai dele", que a página não explicita. Página incompatível ou checagem incompleta interrompem a exportação.

### Adaptação

`scripts/real/adaptar_base.py` grava em `src/checagem/data/real/`:

- **`casos.json`:** alegação, referências temporais da fala e o campo `context`, com falante, interlocutor, evento, tema, resumo e quem publicou a checagem. Os IDs vão de R001 a R137.
- **`gabaritos.json`:** rótulo e justificativa originais. Os agentes nunca recebem esse arquivo, e um teste garante que a justificativa não aparece no `context`.
- **`referencias.json`:** links citados, com os campos `kind`, `period` e `version` para anotação manual. Reexecutar o adaptador apaga essas anotações.
- **`amostra.json`:** 10 casos proporcionais aos rótulos, sendo 6 Verdadeiro, 1 Falso e 3 Impreciso. A base inteira tem 76, 14 e 47.

### Contexto da fala

O `context` também guarda `data_do_evento` e `participantes`, usados pelos filtros da busca. Ele vai ao LLM no mesmo payload da alegação. O protocolo `protocolo_real.txt` orienta o modelo a usá-lo para resolver pronomes e escrever a proposição com os nomes resolvidos, a não tratar identidades estabelecidas como lacunas e a não usar o contexto como evidência dos fatos alegados.

O protocolo também separa o núcleo factual (datas, números, autoria) de rótulos avaliativos ("governo de esquerda"). Os rótulos não impedem o veredito. Sem essa regra, o R071 ficava insuficiente mesmo com páginas do CNJ confirmando o fato.

Exemplo do R042, rodado em 18/11/2026 com `gpt-5-mini-2025-08-07`:

- **Antes:** o LLM listava como lacunas quem era "ele" e quem era "o pai dele".
- **Com o contexto:** a proposição analisada passou a ser "Luiz Inácio Lula da Silva afirmou que Jair Bolsonaro (pai de Flávio Bolsonaro) apareceu na televisão…". Restaram lacunas de mérito: o riso e a referência à falta de oxigênio.
- **Resultado:** o veredito continua evidência insuficiente. O rótulo da publicação é Impreciso.

### Busca de fontes extras

Os links citados pela checagem cobrem só parte de cada alegação. Na primeira análise de um caso real, `SourceSearch`, em `adapters/outbound/real/search.py`, usa a ferramenta `web_search` da API Responses da OpenAI. Ela recebe a alegação e o contexto e guarda até 5 links novos em `.cache/checagem/buscas/<ID>.json`. Os documentos encontrados recebem `origem: "busca"` e passam pelo mesmo coletor.

Trazer a cobertura do próprio debate vazaria o gabarito. Por isso, há quatro barreiras:

1. **Instrução de busca:** pede fontes anteriores ao evento e proíbe checagens e matérias sobre o debate.
2. **URL bloqueada:** saem os domínios de checagem e de avaliação de debates, os hosts com "check", "fake", "boato" ou "verifica" e os caminhos com "checagem", "debate", "selo=", "transcricao" ou a data do evento.
3. **Data de publicação:** é descartada a página publicada na data do evento ou depois (pelos metadados).
4. **Texto:** é descartada a página cujo texto fala de "debate" e cita os dois participantes.

No primeiro teste, sem as barreiras 2 a 4, o R068 recebeu sites que davam selo às falas do debate, e o LLM concluiu a partir deles. Com as barreiras, a busca trouxe a derrubada do veto da saidinha (2024) e declarações de Lula sobre o tema, e o resultado coincidiu com o gabarito. As barreiras reduzem o risco, mas não o eliminam: páginas sem data e sem menção ao debate passam pelo filtro.

### Coleta das fontes

O painel recupera os links citados com HTTPX e Trafilatura. Ele aceita HTML e registra falhas HTTP, conteúdo indisponível e formatos sem suporte.

- **Limite:** os textos vão até 20 mil caracteres por documento.
- **Cache:** os snapshots ficam em `.cache/checagem/fontes`, fora do controle de versão. Se uma atualização falhar, o último snapshot bem-sucedido é preservado.
- **Origem primária:** é indicada inicialmente pela heurística de domínio gov.br, leg.br ou jus.br.
- **Metadados ausentes:** período e vigência desconhecidos geram ressalvas. Versões explicitamente superadas e períodos incompatíveis são excluídos.

### Agente de regras na base real

O agente CLIPS (`fontes_reais.clp`) recebe, para cada documento, sinais calculados em `adapters/outbound/agents/rules.py`:

- **`origem`:** se o documento foi citado pela checagem ou veio da busca.
- **`publicacao`:** se foi publicado antes ou depois do evento, pelos metadados da página.
- **`termos`:** quantos radicais de palavras da fala e do resumo aparecem no texto.
- **`anos`:** se os anos citados no texto ficam a até um ano dos anos escritos na fala.

| Regra | Exclui quando |
|---|---|
| `excluir-versao-superada` | A versão foi anotada como superada |
| `excluir-periodo-incompativel` | O período anotado difere do período da alegação |
| `excluir-publicacao-posterior` | O documento foi publicado no dia do evento ou depois, porque pode avaliar a própria fala |
| `excluir-anos-citados-incompativeis` | A fala cita anos, e nenhum ano do documento fica a até um ano deles |
| `excluir-busca-sem-relacao` | O documento veio da busca e tem menos de dois termos da fala. Os links citados pela checagem ficam isentos, porque foram escolhidos por jornalistas |

A admissão (`admitir-fonte-disponivel`) roda com prioridade menor e só aceita documentos sem exclusão. Os avisos (fonte secundária, data desconhecida, fonte da busca) não excluem. O parecer do agente lista `admissible`, `excluded` com o motivo e o rastro de regras.

**Medição em 18/11/2026.** Nos 14 casos com fontes coletadas, as regras admitiram os 31 documentos. Elas não excluíram nada por dois motivos:

- **Links citados:** os links citados pela checagem são pertinentes e anteriores ao debate.
- **Coleta:** o coletor já descarta as páginas da busca publicadas depois do debate ou que tratam dele, antes de os agentes as lerem, para que o LLM não veja o veredito.

As regras são a segunda barreira, válida também para os links citados, e registram o motivo de cada decisão. Os documentos excluídos pelas regras continuam no payload do LLM; o coordenador só deixa de aceitá-los como evidência.

## Datas e períodos

`adapters/outbound/real/temporal.py` extrai datas explícitas em português com DateParser e lê metadados HTML e JSON-LD com lxml.

- **Tipos:** as regras de contexto distinguem publicação, atualização, período citado e início ou fim de vigência.
- **Precisão:** datas completas viram dia/mês/ano; referências mensais e anuais preservam sua precisão; intervalos mantêm os limites.
- **Ambiguidades:** datas como "15/10" e expressões como "hoje" ficam marcadas como ambíguas.
- **Indícios:** datas de publicação inferidas só do título ou da URL aparecem como indício.
- **Números:** valores monetários, quantidades e anos em identificadores legais são tratados à parte.

Cada documento guarda seus períodos por trecho no campo `temporal`. O campo `period` continua sendo uma anotação única de escopo. A extração é baseada em padrões e não resolve expressões relativas.

## Painel

O painel é em HTML, CSS e JavaScript sem framework (`adapters/inbound/static/`), com linguagem visual de redação de checagem.

- **Matriz:** funciona como mapa de calor dos votos.
- **Dossiê:** traz a alegação com o contexto, o carimbo de veredito com medidor de três posições e a linha "Como cada agente votou".
- **Tema:** claro por padrão, com botão para o escuro, guardado no `localStorage`.

Ao alterar CSS ou JS, incremente o `?v=` nos links do `index.html`. Isso força o navegador a baixar a versão nova.

As rotas de análise exigem o cabeçalho `X-Checagem-Local`, e o servidor só aceita os hosts `127.0.0.1` e `localhost`.

## Histórico de análises

Cada análise via API é acrescentada a `resultados/analises.jsonl`, com o resultado completo, documentos, pareceres, modelo e `salvo_em`. Nada é sobrescrito. A rota `GET /api/analises?base=` devolve a mais recente de cada caso, e o painel a carrega ao abrir. Os testes gravam num diretório temporário (`tests/conftest.py`).

Verificação de 18/11/2026, já com contexto, busca e núcleo factual:

| Caso | Gabarito | Veredito | Observação |
|---|---|---|---|
| R068 | Verdadeiro | sustentada | Busca trouxe a derrubada do veto (2024) e falas de Lula sobre a saidinha |
| R071 | Verdadeiro | sustentada | Páginas do CNJ e do STF confirmam a gestão Lewandowski em 2015 |
| R003 | Impreciso | evidência insuficiente | Os números do TCU (8.603 em 2023) não batem com "6 mil"; fora da conta de acertos |

## Resultados registrados

As rodadas abaixo foram feitas **antes** da inclusão do contexto da fala (18/11/2026) e não foram reexecutadas depois. Na base sintética, o contexto não muda nada, porque os casos não têm o campo `context`. Na base real, os números precisam ser refeitos.

### Base sintética, amostra de 10, via API (`gpt-5-mini-2025-08-07`)

| Configuração | Acertos de 10 | Mudanças frente ao completo |
|---|---:|---:|
| Completo | 9 | — |
| Sem regras | 5 | 4 |
| Sem Bayes | 9 | 0 |
| Sem parecer LLM | 9 | 0 |
| Sem neuro-simbólico | 5 | 4 |

- **Remoções que mudaram o veredito:** sem regras ou sem o neuro-simbólico, C038, C006, C009 e C019 passaram de contradita a evidência insuficiente.
- **Único erro do completo:** C041. O neuro-simbólico retornou uma extração indeterminada sobre salas entregues, e o coordenador se absteve.
- **Retomadas:** a rodada precisou de retomadas por falhas de conexão e pareceres rejeitados, então os números não medem a taxa de sucesso da primeira tentativa.

### Base sintética, ensaio local com cliente simulado

| Configuração | Acertos de 10 | Abstenções |
|---|---:|---:|
| Completo | 10 | 3 |
| Sem regras | 5 | 8 |
| Sem Bayes | 10 | 3 |
| Sem LLM de parecer | 10 | 3 |
| Sem neuro-simbólico | 5 | 8 |

Esse ensaio valida o encadeamento, as ablações e o tratamento de citações e falhas. Ele depende de extrações controladas.

### Base real

Só houve verificações funcionais de casos isolados (R001, R003 e R085), sem medida de desempenho sobre as 137 checagens. Elas validaram a coleta de fontes, a passagem pelo filtro com ressalvas e a explicação de abstenções.

## Limitações conhecidas

- **Comparador numérico:** na base real, depende de o LLM alinhar entidade e métrica entre fala e documentos. No R003, ele extraiu "6 mil obras", mas não casou com os 8.603 do TCU. Intervalos e números por extenso ("seis mil") continuam de fora.
- **Busca web:** só funciona com a API da OpenAI. Os filtros anti-vazamento reduzem, mas não eliminam, o risco de trazer avaliações da fala. Páginas em PDF ainda não são lidas.
- **Agente de regras na base real:** nas fontes coletadas até agora, não excluiu nenhum documento (ver acima). O LLM ainda lê os documentos que as regras excluem.
- **Citações:** uma citação verificada pode ser irrelevante. O sistema confere a existência do trecho, não a pertinência semântica.
- **Probabilidades:** são didáticas e não foram calibradas para a base real.
- **Contexto da fala:** depende da anotação `EVENTOS`. Outras páginas, como o debate da Band listado no script, precisam de anotação própria.
- **Escopo da CLI:** só cobre a base sintética.
- **Revisão acadêmica:** a revisão do grupo sobre a redação dos casos e o protocolo ainda precisa ser registrada.

## Uso de IA no desenvolvimento

- **Codex:** usado para escrever o código inicial, gerar os casos, gabaritos e regras da base sintética.
- **Claude Code:** usado na repaginação do painel, no contexto da fala, na busca de fontes, na ampliação do comparador e no histórico de análises.

Os testes (`uv run --locked pytest -q`, 50 no total) verificam a consistência da base, o pipeline, as ablações, as citações, a coleta de fontes, as datas e o contexto da base real.
