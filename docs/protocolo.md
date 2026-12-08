# Protocolo educacional de checagem

Este documento acompanha os 100 casos sintéticos e seus gabaritos. A proveniência do protocolo é comum a todos eles. As alegações e os documentos são fictícios, portanto suas evidências não são notícias ou registros oficiais reais.

## Fonte metodológica

A referência externa é [Como o Aos Fatos faz uma checagem](https://www.aosfatos.org/webstories/como-o-aos-fatos-faz-uma-checagem/), da Redação Aos Fatos, publicada em 21 de fevereiro de 2022 e conferida em 30 de novembro de 2026.

O projeto utiliza como inspiração a consulta a fontes oficiais e alternativas, a contextualização e a indicação das fontes. Não reproduz integralmente o procedimento editorial, que também inclui seleção de relevância e contato com o divulgador da informação. No experimento, os documentos já compõem o dossiê. Não há busca externa ou contato com pessoas.

## Definições do projeto

Os seguintes critérios são escolhas educacionais do Harpia, sem atribuição ao Aos Fatos:

- vereditos sustentada, contradita e evidência insuficiente, com triagem separada de opiniões;
- admissibilidade por identidade do período e versão vigente dos documentos;
- distinção entre autorização, pagamento, anúncio, execução e conclusão;
- comparação numérica por entidade, métrica, período e unidade;
- distinção entre contradição, ausência de registro e cobertura parcial;
- regras de prioridade das provas e arbitragem entre pareceres independentes;
- confiabilidade anotada, grupos de origem, tabelas condicionais e limiar probabilístico de 0,80.

Os valores de confiabilidade e as probabilidades não foram medidos em fontes reais. Os rótulos do projeto também não são uma tradução dos selos editoriais da organização.

## Artefatos e relação com os gabaritos

As instruções enviadas aos agentes neurais estão em `src/checagem/data/protocolo_v2.txt`. A admissibilidade é executada por `admissibilidade_v2.clp`, e o encadeamento de comparações por `comparacao.clp`. A rede utilizada no experimento está em `rede_independente.json`. Os nomes internos desses arquivos identificam os artefatos preservados, sem designar versões públicas do projeto.

A base ativa fica em `src/checagem/data/sintetica_debate/`. O arquivo `casos.json` contém publicações e dossiês, `gabaritos.json` registra o veredito e a fundamentação esperada e `amostra.json` fixa a amostra inicial. Os documentos decisivos são referenciados pelos IDs locais do caso. Quando faltam evidências, o gabarito explicita a lacuna. A referência metodológica acima se aplica a todos os registros.

As cópias efetivamente usadas na execução estão em `resultados/aurora_dossies_100_2026-12-07/entradas/` (rodada vigente). As rodadas anteriores, sobre a base antiga, guardam as suas apenas na cópia local, sem versionamento. Esta documentação de proveniência não altera as entradas congeladas nem os gabaritos utilizados.

## Adaptação das falas do debate

A coleta local `base_debate_globo.json` contém 137 registros da [publicação do Ranking dos Políticos](https://ranking.org.br/artigos/checagem-debate-lula-flavio-bolsonaro-globo-2-turno-2026). Selecionam-se 100 origens distintas por diversidade de problemas. A seleção não é representativa do debate. O [Verifique os Fatos](https://github.com/alexrocha97/verifiqueosfatos) foi a referência inicial da exploração.

Pessoas, instituições, moedas, evento e cronologia foram recriados no universo de Aurora. As falas preservam operações de raciocínio das origens, e não sua verdade factual. Dossiês são documentos autorais, sem URLs que os façam parecer registros reais. Os gabaritos são definidos por esses dossiês, com justificativa específica e indicação de documentos decisivos ou lacunas. O rótulo externo não determina o gabarito adaptado.

O arquivo `proveniencia.json` preserva declaração, falante, contexto, selo externo e referências originais para auditoria. Ele não é enviado aos agentes. No painel, apenas declaração, falante e link de origem aparecem em um detalhe separado. Os casos incluem contexto fictício de autoria, interlocutor, parentesco e publicador. O rótulo temático da coleta é mantido e aparece como Tema de origem no painel.

A distribuição é 40/20/20/20, com semente 42. Os recortes 30/70 são estratificados e não repetem origem, embora possam compartilhar famílias linguísticas. Casos e gabaritos são congelados antes da primeira chamada. Não se alteram documentos ou rótulos para corrigir erros observados na rodada. Retificações, lacunas e discordâncias documentais são intervenções autorais explícitas. Não se presume que todo conflito planejado provocará discordância entre agentes.

A base anterior permanece em `src/checagem/data/sintetica_v2/` e seus resultados em `resultados/agentes_independentes_100_2026-11-30/`. Cópias com hashes e o relatório anterior ficam só na cópia local. A adaptação não os substitui.
