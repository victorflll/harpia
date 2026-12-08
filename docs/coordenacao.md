# Cooperação e coordenação no Harpia

O sistema executa quatro agentes independentes sobre o mesmo caso. A independência se refere ao fluxo de informação: nenhum agente recebe pareceres dos demais. O coordenador concentra a seleção das evidências e a resolução dos conflitos. Isso não implica independência estatística entre respostas, especialmente porque os agentes neurais compartilham o mesmo modelo.

## Agentes e explicações

- **Regras:** CLIPSpy executa regras CLIPS de admissibilidade por período e versão, registrando o rastro. O agente não vota sobre a verdade.
- **Bayes:** pgmpy infere probabilidades a partir do dossiê. A orientação é observada apenas por identidade textual ou comparação de registros com entidade, métrica, período e unidade literais. Não se utilizam extrações neurais nem anotações de sinal. Quando não há correspondência, a orientação permanece não observada. A adequação das fontes é inferida por confiabilidade anotada e grupos de origem, para documentos individuais e pares.
- **LLM:** uma chamada independente interpreta a publicação e os documentos, produzindo parecer, citações, lacunas e cobertura. IDs e trechos são conferidos.
- **Neuro-simbólico:** outra chamada extrai fatos tipados. Após validação literal, regras CLIPS encadeadas verificam o contexto e inferem apoio ou contradição.

A rede bayesiana fatora `P(Q,I,A,V,C,Z) = P(Q) P(I) P(A|Q,I) P(V) P(C) P(Z|V,A,C)`. `Q` é qualidade, `I` independência de origem, `A` adequação, `V` veredito, `C` cobertura e `Z` orientação. O limiar é 0,80. As tabelas são manuais e não foram calibradas empiricamente. Qualidade documental não equivale a verdade da alegação.

## Coordenação

1. Aplicar o filtro de admissibilidade, preservando os pareceres originais.
2. Priorizar provas numéricas primárias comparáveis. Provas primárias incompatíveis levam a insuficiência.
3. Triar opiniões quando não há proposição factual quantitativa identificada.
4. Confrontar candidatos categóricos do LLM, do neuro-simbólico e de Bayes. Sem prova primária, candidatos opostos levam a insuficiência.
5. Para candidatos convergentes, consultar a adequação bayesiana pré-calculada das fontes citadas e admitidas. Abaixo do limiar, abster-se. Sem Bayes, usar os candidatos disponíveis com ressalva.

A independência operacional é implementada com `ThreadPoolExecutor`. Quatro processos distribuem casos no experimento. Cada agente mantém seu contrato `assess(case)`. A ablação remove um parecer e refaz somente o coordenador. Objetos mantidos e probabilidades não são recalculados.

## Base e avaliação

São 100 cenários autorais de Aurora, inspirados em 100 registros distintos da coleta do debate da Globo. A distribuição é 40 claros, 20 ambíguos, 20 incompletos e 20 conflitos planejados. A semente 42 fixa IDs B001–B100, ordem e amostra inicial. O manifesto separa 30 casos de desenvolvimento e 70 de teste por estratificação, sem repetir alegação de origem. Famílias linguísticas podem ocorrer nos dois recortes.

A base anterior foi preservada integralmente. Os documentos desta adaptação são sintéticos e os rótulos originais não determinam o gabarito. Proveniência e justificativas externas não integram as entradas dos agentes.

Os gabaritos não são enviados aos agentes. O LLM também não recebe categorias, famílias, partições, confiabilidade numérica ou grupos de origem. Essa diferença de informação é declarada no relatório.

O resultado é 89/100. Sem regras foram 85, sem Bayes 89, sem parecer LLM 48 e sem neuro-simbólico 87. No recorte de 70 casos, foram 60, 57, 60, 33 e 59. Remover Bayes não altera nenhuma decisão. O registro é `resultados/aurora_dossies_100_2026-12-07/avaliacao.json`, rodada sobre a base Aurora reconstruída (temas fictícios, ao menos três documentos por caso, redação natural), com o protocolo sem "Porto Neblina" e sem o campo `tema` no payload. As rodadas anteriores, sobre a base antiga (89/100 e 90/100), ficam só na cópia local, sem versionamento. A análise usa `\codex{...}` no relatório. A amostra original apresentou divergência em B024 e B097. Na base completa, 18 dos 20 conflitos planejados produziram divergência.

## Formato de caso

Um caso contém `id`, `category`, `publication`, `period`, `documents` e `context`. Cada documento possui `id`, `origin`, `kind`, `period`, `version` e `text`. Os campos `reliability` (entre 0 e 1) e `independence_group` são metadados opcionais para Bayes. O contexto utiliza `protocol_version: "2"` como identificador interno do protocolo de entrada. Esse identificador técnico não corresponde a uma versão pública do projeto.

A opção `checagem caso --arquivo meu_caso.json` lê esse objeto validado por Pydantic. Não se inclui gabarito no arquivo de entrada.
