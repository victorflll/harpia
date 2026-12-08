# Conferência do relatório com o enunciado e a execução

> **Histórico.** Esta conferência refere-se à rodada de 02/12/2026 (89/100). Essa rodada e a pasta `arquivados/` citadas abaixo ficam só na cópia local, sem versionamento. O relatório atual usa a rodada `aurora_dossies_100_2026-12-07` (89/100), sobre a base Aurora reconstruída, com protocolo corrigido e sem o campo `tema` no payload; veja `docs/roteiro_estudo_e_demo.md`.

A revisão abrange o relatório completo, o código da base sintética e o registro `resultados/adaptada_debate_100_2026-12-02/avaliacao.json`. Não altera o motor de decisão, os casos, os gabaritos ou as respostas da execução.

## Requisitos do enunciado

| Requisito | Conferência e evidência |
|---|---|
| Quatro agentes e seus papéis | Seção 2 e Figura 1. Simbólico, Bayes, LLM e neuro-simbólico têm contrato `assess(case)`. O simbólico filtra documentos, sem votar sobre a verdade. |
| Independência entre análises | `collect`, em `src/checagem/application.py`, submete as quatro análises a um executor de threads e somente depois reúne as saídas. Nenhum agente recebe o dicionário de pareceres. O teste com barreira exige a entrada concorrente dos quatro. |
| Cooperação e resolução de conflitos | Seção 3. A cooperação ocorre no coordenador, por filtro documental, prioridade de provas, candidatos categóricos e adequação probabilística. Não há votação majoritária ou negociação distribuída. |
| Regras e rastro | `admissibilidade_v2.clp` e `RulesAgent`. Os IDs admitidos e as regras disparadas são registrados. |
| Rede Bayesiana e probabilidades | `BayesianAgent.assess_independent` e `rede_independente.json`. Há uma rede pgmpy com eliminação de variáveis, distribuição factual, adequação de fontes e marginalização de sinais ausentes. As tabelas são manuais, sem calibração empírica. |
| LLM fundamentado no protocolo | `request` insere o protocolo educacional no prompt. O agente valida esquema, IDs e trechos literais. Isso verifica lastro, sem garantir correção semântica. |
| Neuro-simbólico efetivo | A extração neural é validada e alimenta CLIPS. `comparar-mesmo-contexto` gera fatos intermediários usados por `inferir-apoio` e `inferir-contradicao`. O encadeamento não consiste em uma chamada LLM seguida de um único if. |
| Casos fáceis, ambíguos e faltantes | São 100 cenários de 100 alegações de origem distintas, nas proporções 40/20/20/20. Distribuição, gabaritos, sorteio e separação por origem são validados. Famílias podem ocorrer nos dois recortes. |
| Gabaritos e fontes do protocolo | Gabaritos separados contêm justificativa e documentos decisivos ou lacunas. `docs/protocolo.md` acompanha a base com fonte metodológica comum e distinção entre inspiração externa e critérios autorais. |
| Pelo menos dois casos com discordância | B025 e B039 são exemplos com discordância. Dos 20 conflitos planejados, 15 produziram divergência. Na amostra original, B024 divergiu e B097 não. O sorteio foi preservado. Categórico versus inconclusivo também integra esse registro. |
| Ablação de cada agente | Seções 3 e 5. São cinco configurações por caso. Apenas o coordenador é reexecutado. Os pareceres mantidos e seus posteriores são preservados. |
| Resultados e contribuição única | Tabelas de ablação, categorias, confusão e casos. As análises em `\codex{...}` relacionam os efeitos à admissibilidade, semântica, probabilidades e comparação formal. |
| Modelo e verificação das saídas | Seção 6.1. Modelo retornado `gpt-5-mini-2025-08-07`, duas chamadas distintas, validação de esquema e citações e inferência CLIPS. |
| Uso de IA no desenvolvimento | Seção 6.2. Atividades atribuídas ao Codex e ao Claude Code, abrangência da revisão operacional e identificação dos trechos analíticos. Não se atribui validação semântica geral aos testes. |
| Limitações | Seções 5 e 6. Erros de interpretação, cobertura parcial, falhas de validação, metadados sintéticos, probabilidades manuais, seleção autoral e fragilidade da fundamentação do gabarito B014 são declarados. |
| Código, README e base | Permanecem no projeto, com dependências fixadas e comandos de execução e reconstrução. A seção de reprodutibilidade mantém o GitHub como TODO, conforme solicitado. |
| Demo de dez minutos | A apresentação oral não foi produzida ou avaliada nesta revisão. Ela havia sido retirada do escopo de trabalho pelo usuário. O relatório não afirma que foi realizada. |

## Resultados conferidos

| Configuração | Acertos/100 | Acertos no recorte de 70 | Abstenções/100 | Mudanças/100 |
|---|---:|---:|---:|---:|
| Completo | 89 | 62 | 43 | 0 |
| Sem regras | 84 | 57 | 48 | 5 |
| Sem Bayes | 89 | 61 | 43 | 2 |
| Sem parecer LLM | 48 | 34 | 86 | 45 |
| Sem neuro-simbólico | 88 | 61 | 42 | 1 |

Os 11 desacordos são oito abstenções indevidas, duas insuficiências classificadas como contraditas e uma insuficiência classificada como sustentada. A comparação pareada atribui às regras cinco benefícios, ao LLM 43 benefícios e dois prejuízos, a Bayes um benefício e um prejuízo e ao neuro-simbólico um benefício.

As 200 chamadas retornaram HTTP 200. Foram rejeitadas duas saídas LLM por citação e 25 saídas neuro-simbólicas. Houve 56 saídas não aplicáveis no neuro-simbólico. A fundamentação do gabarito B014 é discutida como limitação, sem alterar a rodada congelada.

## Verificação adicional sem API

`scripts/auditar_relatorio.py` reapresenta as duas respostas neurais originais de cada caso às mesmas instruções e entrada. O script reconstrói os quatro pareceres, incluindo a execução local das regras e a inferência bayesiana, e compara com os registros. Também reconstrói as 500 decisões e verifica a identidade dos objetos mantidos nas ablações.

A auditoria passou para 400 pareceres e 500 decisões. Comparações de ponto flutuante usam tolerância de 10^-12. A checagem de esquema, conteúdo e citações é reaplicada, inclusive nos casos originalmente rejeitados. Não são feitas novas chamadas à API. O resultado está em `report/Tabelas/auditoria.json`.

Também passaram os 72 testes automatizados. `report/reproduzir_resultados.py` conferiu os hashes congelados e reconstruiu as tabelas. O hash SHA-256 do registro é `e79a0f5f46eeff049f4f435c03e5d6978f30072c516513de5161015f7e601ea4`.

## Precisões incorporadas ao texto

- Independência operacional não é independência estatística, nem identidade de todas as informações enviadas às representações dos agentes.
- Bayes não recebe interpretações neurais. Sua orientação vem de correspondências literais. Quando não há correspondência, ela permanece ausente.
- A cobertura do extrator bayesiano é fixada como completa quando há orientação literal. Esse procedimento não realiza validação semântica geral de escopo.
- O coordenador seleciona a maior adequação entre os documentos e pares elegíveis, sem refazer a rede.
- O candidato categórico LLM exige evidência literal admissível e marcada como completa. A rigidez desse critério explica as abstenções indevidas descritas.
- A coleta do experimento é a leitura de um dossiê preparado. Não há busca externa ou diálogo de esclarecimento.
- Os critérios autorais e os vereditos não são atribuídos ao Aos Fatos.
- Cada remoção perde o artefato explicativo específico do agente, quando disponível, sem eliminar explicações produzidas pelos agentes mantidos.

A verificação confirma consistência entre a descrição, a implementação e a execução preservada. O desempenho é descritivo desta base educacional, sem evidência de generalização a dados inéditos ou de redução da circulação de fake news em situações reais.

## Preservação e proveniência

A base anterior, seus scripts e relatório foram copiados antes da adaptação para `arquivados/base_sintetica_anterior_2026-12-02/`. Seu manifesto confere 44 arquivos. Os quatro JSONs históricos permanecem idênticos ao backup, e o SHA-256 da rodada anterior também foi conferido. Os IDs Bxxx evitam associação com as análises Sxxx.

O catálogo ativo está em `src/checagem/data/sintetica_debate/`. A geração determinística utiliza `base_debate_globo.json` e `scripts/sintetica/casos_debate.py`. O manifesto registra a seleção autoral, as intervenções, a separação entre origem real e documentos fictícios e a política de gabarito. A proveniência completa não é enviada aos agentes.
