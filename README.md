# Harpia · checagem política multiagente

Projeto educacional sobre cooperação entre raciocínio simbólico, probabilístico, linguístico e neuro-simbólico. Analisa uma alegação quantitativa sobre orçamento, obras ou serviços de **Porto Neblina**, município fictício. A resposta apresenta veredito, pareceres, evidências com trechos e divergências. O veredito pode ser sustentada, contradita ou evidência insuficiente. Opiniões sem proposição verificável são classificadas como fora do escopo factual.

## Painel local

Na raiz do projeto, execute:

```sh
uv sync --locked
uv run --locked uvicorn checagem.adapters.web:app --host 127.0.0.1 --port 8000
```

Abra [o painel local](http://127.0.0.1:8000). O painel tem três visões.

- **Matriz de casos** compara os pareceres lado a lado. A prévia dos dez casos já traz regras e Bayes. O botão de análise em lote roda os 10 casos da amostra ou os 100 casos da base, conforme o recorte selecionado. A busca só filtra a exibição. **Sortear amostra** gera outros dez casos na proporção 4/2/2/2, mostra a semente e aplica o sorteio ao próximo lote da amostra. O botão **Mostrar gabarito**, acima da tabela, alterna a visibilidade da coluna de respostas esperadas. O sorteio no painel dura até recarregar a página e a CLI continua usando o manifesto versionado. O lote roda em sequência, reaproveita as análises completas da sessão e pode ser interrompido após o caso em andamento.
- **Dossiê e decisão** abre ao selecionar um caso na matriz. Mostra a formação do veredito, as fontes, as probabilidades e os rastros. O C009 ilustra a diferença entre valor autorizado e pago.
- **Ablação** compara as cinco configurações por caso e exibe o total de acertos em relação ao gabarito. Usa apenas os casos da sessão em que os quatro agentes responderam. A comparação reaproveita os pareceres e dispensa chamadas adicionais à API.

Os resultados ficam na aba durante a sessão e são reiniciados quando a página é recarregada.

Para habilitar **Analisar com API**, adicione `OPENAI_API_KEY` ao arquivo `.env` na raiz e recarregue o painel. O servidor lê a chave a cada análise e mantém a credencial no backend. O padrão é `gpt-5-mini` no endpoint da OpenAI. Defina `CHECAGEM_MODELO` para usar outro modelo compatível. A CLI lê o mesmo arquivo. [Documentação do GPT-5 mini](https://developers.openai.com/api/docs/models/gpt-5-mini)

## Instalação e execução

Pré-requisitos: Python 3.12 a 3.14 e [uv](https://docs.astral.sh/uv/). Configure uma API compatível com Chat Completions que ofereça saída no modo JSON. Use a URL base da API, normalmente terminada em `/v1`, e o identificador de um modelo disponível no provedor.

```sh
uv sync --locked
export CHECAGEM_API_URL='https://api.seu-provedor.example/v1'
export CHECAGEM_MODELO='modelo-disponivel-no-provedor'
# Defina CHECAGEM_API_KEY no ambiente com sua credencial.
uv run --locked checagem caso C009
uv run --locked checagem caso C090 --json
uv run --locked checagem avaliar --json > resultados.json
uv run --locked pytest -q
```

A CLI usa a amostra de dez por padrão. `checagem avaliar --todos` seleciona os cem casos. Para analisar um dossiê próprio, use `checagem caso --arquivo caso.json`. Copie o formato de um objeto de `casos.json`, incluindo `id`, `category`, `publication`, `period` e `documents`. Cada documento traz ID, origem, tipo, período, versão e texto. O campo opcional `signal` registra uma leitura preliminar para o agente bayesiano.

A avaliação usa duas requisições por caso, uma para o parecer e outra para a extração de fatos. Cada ablação reaproveita as saídas da execução completa. A saída JSON registra o modelo configurado e os identificadores que o provedor informou. A avaliação retorna código 2 quando falta configuração e código 1 quando algum agente ficou indisponível durante a rodada. Nesse segundo caso, o JSON ainda contém os resultados e as falhas por caso.

## Arquitetura e protocolo

O núcleo (`domain.py` e `application.py`) define os modelos, as portas e a política de decisão. A CLI Typer monta os adaptadores. Pydantic valida os JSONs na entrada e as respostas da API. HTTPX faz as chamadas. O repositório local entrega apenas a publicação e os documentos aos agentes. O avaliador usa os gabaritos separadamente para pontuar as saídas.

| Agente | Representação e contribuição |
|---|---|
| Regras | CLIPS com CLIPSpy. Filtra documentos secundários, superados ou de outro período e identifica primários vigentes. Registra a regra e o ID do documento. |
| Bayesiano | Rede discreta no pgmpy. Combina presença de fonte primária, corroboração por origens distintas e sinais de contradição. Mostra o posterior e o efeito de retirar cada observação. |
| LLM | Lê a publicação e o dossiê, separa fato de opinião e registra parecer e lacunas. O adaptador verifica cada citação por ID e presença literal do trecho. |
| Neuro-simbólico | Extrai entidade, métrica, período, unidade e valor com o LLM. Após validar tipos e lastro literal, insere os fatos em CLIPS. Regras derivam primeiro a comparabilidade e depois apoio ou contradição, com rastro por trecho. |

O protocolo versionado em `src/checagem/data/protocolo.txt` adapta a identificação da alegação, a busca de fontes primárias e secundárias, a contextualização e a classificação da [metodologia pública do Aos Fatos](https://www.aosfatos.org/webstories/como-o-aos-fatos-faz-uma-checagem/). Na base sintética, os documentos do dossiê são fornecidos junto com o caso. Na base real, eles são recuperados dos links citados.

Na base sintética, o coordenador exige a interseção entre a admissibilidade do agente de regras e a relação demonstrada pelo neuro-simbólico. Evidências primárias comparáveis com conclusões opostas levam à abstenção. Os pareceres bayesiano e linguístico contextualizam a checagem e aparecem nas divergências. A retirada de regras ou do neuro-simbólico pode causar abstenção pela política de decisão. A retirada do bayesiano ou do LLM pode reduzir a explicação sem mudar o veredito.

A rede em `src/checagem/data/rede.json` usa parâmetros didáticos definidos a priori. O nó de veredito tem três estados, na ordem sustentada, contradita e evidência insuficiente. Cada nó filho tem dois estados, presença e ausência. Se um sinal não foi observado, a inferência o marginaliza. O bayesiano usa indícios brutos do dossiê, inclusive fontes que o agente de regras pode depois rejeitar. Origens repetidas contam uma só vez para corroboração.

## Base e amostra

A base cruza dez temas municipais com dez cenários anuais, variando números, documentos e lacunas. Os documentos e publicações têm texto controlado para facilitar a auditoria. São 40 casos claros, 20 ambíguos, 20 com dados faltantes e 20 com conflito planejado. O gerador em `scripts/gerar_base.py` produz os casos e gabaritos em arquivos separados e embaralha a atribuição dos IDs e a ordem de apresentação.

O sorteio usa uma instância de `random.Random(42)`, com IDs ordenados dentro de cada estrato, amostragem sem reposição e embaralhamento final. O manifesto em `src/checagem/data/amostra.json` fixa a ordem usada em todas as configurações. A estratificação é por categoria e os quatro claros sorteados são contradições. A amostra, portanto, não mede acerto em casos claros de apoio.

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

Em C009, dois sinais secundários favorecem o valor da publicação. O documento primário distingue 240000 reais autorizados de 230000 reais pagos. Em C090, os sinais secundários favorecem a publicação, mas o único primário se refere ao ano anterior.

## Resultados e uso de IA

A avaliação real dos dez casos da amostra de semente 42 foi executada no painel com o modelo retornado `gpt-5-mini-2025-08-07`. A aba de ablação ficou com dez casos e quatro agentes disponíveis por caso.

| Configuração via API | Acertos de 10 | Mudanças no veredito frente ao completo |
|---|---:|---:|
| Completo | 9 | — |
| Sem regras | 5 | 4 |
| Sem Bayes | 9 | 0 |
| Sem parecer LLM | 9 | 0 |
| Sem neuro-simbólico | 5 | 4 |

Remover regras ou o neuro-simbólico transformou contradição em evidência insuficiente em C038, C006, C009 e C019. As outras duas remoções mantiveram os vereditos dessa amostra e retiraram os respectivos pareceres e explicações da análise.

O C041 foi o erro do sistema completo. O neuro-simbólico retornou uma extração indeterminada para uma afirmação quantitativa sobre salas entregues. As regras admitiram D1, o bayesiano e o LLM apontaram contradição, mas a política do coordenador exigia uma relação comparável produzida pelo neuro-simbólico. O sistema se absteve. Esse resultado foi preservado.

A execução precisou de retomadas por falhas de conexão e pareceres rejeitados. Durante a rodada, o validador foi corrigido para aceitar citações literais da própria publicação também em pareceres factuais, mantendo a exigência de ao menos um documento do dossiê para pareceres categóricos. O formato de entrada do veredito passou a usar códigos sem acentos, convertidos ao tipo do domínio. Casos completos foram reaproveitados e resultados parciais foram refeitos. Estes números descrevem a rodada recuperada do painel e não medem a taxa de sucesso da primeira tentativa. A verificação local usa os motores CLIPS e pgmpy reais e um cliente de linguagem simulado. Esse ensaio valida o encadeamento, as ablações e o tratamento de citações e falhas da API. Os resultados do ensaio medem a integração e a política de decisão sob extrações controladas.

| Configuração local simulada | Acertos de 10 | Abstenções |
|---|---:|---:|
| Completo | 10 | 3 |
| Sem regras | 5 | 8 |
| Sem bayesiano | 10 | 3 |
| Sem LLM de parecer | 10 | 3 |
| Sem neuro-simbólico | 5 | 8 |

No ensaio simulado, o resultado completo coincidiu com os dez gabaritos listados acima. Em C009 e C090, o bayesiano favoreceu a alegação. O neuro-simbólico a contradisse em C009 e se absteve em C090. Remover o bayesiano retirou esse sinal de divergência. Remover o LLM de parecer retirou sua explicação. As cinco respostas categóricas viraram abstenções ao remover o filtro de regras ou a inferência neuro-simbólica. Esses resultados dependem da extração controlada e da política de decisão.

O Codex foi usado para escrever o código e o README e gerar os casos, os gabaritos e as regras iniciais. Os testes verificam a consistência estrutural da base e o comportamento do pipeline. A revisão acadêmica do grupo sobre a redação dos casos e a adequação do protocolo ainda precisa ser registrada.

No sistema, o modelo configurado por API redige o parecer e extrai fatos em chamadas separadas. Validação de esquema, checagem literal e regras de comparação limitam quais saídas podem influenciar a decisão. Uma citação literal pode ser irrelevante, e o modelo pode omitir um documento ou associar um valor à métrica errada. A base sintética usa enunciados controlados, números inteiros e unidades explícitas. As probabilidades são didáticas, sem calibração empírica. As rodadas via API evidenciaram citações rejeitadas, respostas fora do esquema e extrações indeterminadas.


## Coleta de checagens publicadas

Para executar o coletor da base real na raiz do projeto:

```sh
uv run --with requests --with beautifulsoup4 python scripts/real/gerar_base.py
```

A execução gera `base_debate_globo.json` com 137 registros publicados pelo Ranking dos Políticos na página configurada no script. Cada registro preserva a declaração, o rótulo da fonte, o contexto e os links citados. O coletor também registra quem falou (pelo título da seção), o interlocutor, o tema da seção, o resumo neutro da fala e o evento. A descrição dos participantes é uma anotação do coletor em `EVENTOS` e permite ao LLM resolver referências como "o pai dele". Esse contexto chega aos agentes no campo `context` do caso; a justificativa editorial continua apenas no gabarito. O parser lê o rótulo em `summary .tag` e a declaração e o contexto no corpo do mesmo bloco `details`. Uma página incompatível ou uma checagem incompleta interrompe a exportação.

Essa é uma coleta dos rótulos e justificativas da publicação. As fontes vinculadas ainda precisam ser verificadas para preparar dossiês e gabaritos de avaliação. O script de adaptação descrito abaixo converte essa coleta para a base real do painel.

## Base real no painel

Abra [a matriz da base real](http://127.0.0.1:8000/?base=real) ou escolha **Real · 137 checagens** no seletor do painel. A base sintética segue acessível no mesmo seletor. Os IDs reais vão de R001 a R137.

A adaptação pode ser reproduzida após executar o coletor:

```sh
uv run --locked python scripts/real/adaptar_base.py
```

Os arquivos adaptados ficam em `src/checagem/data/real`. As alegações, as referências e os gabaritos estão separados. A justificativa e o rótulo originais aparecem apenas na referência de avaliação. Os agentes recebem a publicação e textos coletados independentemente dos links citados. No parecer do LLM para a base real, as citações são IDs de documentos validados pelo servidor, que exibe o texto original coletado. Isso verifica a existência da referência; a relevância semântica da citação ainda exige revisão.

Na base real, o sorteio proporcional de dez casos usa seis registros rotulados Verdadeiro, um Falso e três Impreciso. O botão **Todos** seleciona os 137 para análise em lote. O olhinho mostra a coluna com os rótulos originais. Na ablação, Verdadeiro corresponde a sustentada e Falso a contradita. Impreciso fica visível na referência e é excluído do denominador da concordância, pois não equivale a evidência insuficiente. Os resultados das duas bases são exibidos separadamente.

O botão **Coletar ou atualizar fontes citadas** recupera documentos sem consumir a API do LLM. **Analisar com API** também coleta as fontes que ainda não têm snapshot bem-sucedido. A coleta usa HTTPX e Trafilatura, aceita HTML e registra falhas HTTP, conteúdo indisponível e formatos sem suporte. Os textos têm limite de 20 mil caracteres por documento, com indicação visual quando há corte. Snapshots e datas de coleta ficam em `.cache/checagem/fontes`, fora do controle de versão. O endereço da página é preservado para inspeção.

Na base real, o protocolo em `src/checagem/data/protocolo_real.txt` e o motor CLIPS em `fontes_reais.clp` permitem analisar fontes coletadas com metadados desconhecidos. Período e vigência ausentes geram ressalvas visíveis. O motor exclui versões explicitamente superadas e períodos conhecidos incompatíveis. Fontes secundárias também podem fundamentar o parecer. A origem primária é inicialmente indicada pela heurística de domínio gov.br, leg.br ou jus.br.

O coordenador da base real segue esta política:

- Prioriza comparações numéricas com trechos literais em fontes primárias. Comparações da mesma prioridade que se contradizem levam à abstenção.
- Quando não há comparação numérica conclusiva, pode adotar o parecer categórico do LLM com citações verificadas a documentos que passaram pelo filtro. A explicação inclui a fundamentação do parecer e os documentos utilizados.
- Uma comparação numérica secundária que diverge do parecer documental leva à abstenção.
- Probabilidades bayesianas ou metadados desconhecidos, sozinhos, não sustentam uma decisão categórica. A validação da existência das citações não garante a correção semântica do parecer do LLM.

A ablação refaz essa política com os pareceres restantes. Na base real, a remoção do neuro-simbólico permite a decisão documental do LLM. A remoção do LLM deixa as comparações numéricas disponíveis como caminho para uma conclusão categórica. Sem o agente de regras, o coordenador registra uma ressalva sobre a ausência do filtro e considera os documentos coletados. Esses resultados devem ser interpretados junto das mudanças nas evidências e explicações.

Depois de conferir uma fonte, as anotações podem ser completadas em `referencias.json`, nos campos `kind`, `period` e `version`. Reinicie o servidor após editar esse arquivo. Reexecutar o adaptador regenera os arquivos e substitui essas anotações. O período anotado deve ser o do fato documentado.

O comparador neuro-simbólico atual foi desenvolvido para números inteiros com entidade, métrica, unidade e ano explícitos. Afirmações qualitativas, números escritos por extenso, percentuais, intervalos e alegações sem período explícito podem produzir abstenção ou falha de extração. As probabilidades bayesianas continuam usando parâmetros didáticos da base sintética e ainda precisam de calibração para o novo domínio. Essa base complementa os casos sintéticos da disciplina com um ensaio de generalização.

No teste de integração do R003, as duas fontes vinculadas foram coletadas e os quatro agentes responderam com status disponível usando o modelo retornado `gpt-5-mini-2025-08-07`. O coordenador retornou evidência insuficiente, enquanto o rótulo da publicação é Impreciso. Esse par de rótulos não é contabilizado como acerto nem erro. Esse ensaio foi realizado antes da revisão da política de coordenação e valida o fluxo de coleta e análise de um caso, sem estabelecer desempenho sobre as 137 checagens.

Na verificação após a revisão da coordenação, R001 e R085 tiveram as fontes coletadas e os quatro agentes disponíveis. Os documentos com metadados desconhecidos passaram pelo filtro com ressalvas. O LLM retornou evidência insuficiente nos dois casos, e essa decisão foi preservada. Em R085, sua justificativa apontou limites na atribuição da autoria da política e na quantificação da redução de filas. O coordenador agora mostra o motivo documental da abstenção e as fontes consideradas.

A suíte de 36 testes inclui decisões sustentadas e contraditas com metadados desconhecidos, alegações fora do comparador numérico, exclusão de versões superadas e períodos incompatíveis, citações inválidas e conflitos sem resolução. Os resultados reais acima são uma verificação funcional da política, sem medir desempenho geral da base.

## Datas e períodos nas fontes

O dossiê apresenta um quadro de referências temporais por documento, com valor normalizado, tipo de informação, origem e trecho de evidência. A extração usa DateParser para interpretar datas explícitas em português e lxml para ler os metadados HTML e JSON-LD. As regras de contexto distinguem publicação, atualização, período citado e início ou fim de vigência mencionados no texto. [Configuração do DateParser](https://dateparser.readthedocs.io/en/latest/settings.html)

Datas completas são normalizadas com dia, mês e ano. Referências mensais preservam a precisão de mês, anos isolados preservam a precisão de ano e intervalos mantêm seus limites. Datas como 15/10 e expressões como hoje aparecem como ambíguas, sem atribuição automática de ano ou data de referência. Números monetários, quantidades e anos em identificadores legais são tratados separadamente. Uma data de publicação indicada apenas pelo título da referência ou pelo caminho da URL aparece como indício. Candidatos a publicação com valores diferentes são exibidos como ambíguos.

Os documentos podem mencionar vários períodos em fatos distintos. Esses períodos são preservados por trecho no campo `temporal` e enviados aos agentes. O campo escalar `period` continua representando uma anotação única de escopo do documento. A identificação de uma política em vigor desde 2024 não altera automaticamente o estado da versão documental.

As referências temporais das alegações também são registradas na adaptação. A justificativa editorial permanece isolada no gabarito. Os snapshots antigos ganham a extração do texto e das pistas de título/URL durante a leitura, sem precisar baixar novamente a página. Para recuperar metadados HTML de uma coleta antiga, use **Coletar ou atualizar fontes citadas**. Se a atualização falhar, o último snapshot bem-sucedido é preservado e o painel informa a falha.

A extração é baseada em padrões e preserva ambiguidades. Ela não resolve automaticamente expressões relativas nem garante que todos os anos de uma página se refiram à alegação analisada. O quadro permite inspecionar essa associação no trecho original.

Na conferência com fontes reais, o R003 apresentou publicação do TCU em 18/10/2023 e atualização em 08/01/2025, extraídas dos metadados da página. Os períodos citados no corpo do relatório foram mantidos separadamente. No R085, o trecho da Alesp permitiu registrar início de vigência em 2024 e referências a dados de 2024 e 2025. Os quadros e a abertura dos trechos foram verificados no navegador. A suíte passou com 42 testes.
