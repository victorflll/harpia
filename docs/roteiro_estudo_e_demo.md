# Harpia: conferência com o enunciado, roteiro de estudo e roteiro da demo

## 1. Cumprimento dos requisitos

Situação **antes** da revisão de 07/12/2026. Depois dela, o relatório responde à pergunta central (Seção 6, Tabela 6), descreve a coordenação em passos com o exemplo B027 e tem a subseção "Limitações observadas". Em 07/12 o protocolo foi corrigido, o `tema` deixou de ir para o modelo, a base Aurora foi reconstruída (≥3 documentos por caso) e a rodada vigente deu 89/100 (60/70 no teste); a tabela abaixo cita números da rodada anterior. Continuam pendentes: link do GitHub e o parágrafo `[COMPLETAR]` sobre a sua revisão pessoal (Seção 7.2).

| Requisito | Situação | Observação |
|---|---|---|
| Arquitetura e papel de cada agente | ✅ | Seção 2 + Figura 1 |
| Cooperação e resolução de conflitos | ⚠️ | Existe (Seção 3), mas está em prosa densa; falta o procedimento em passos e um exemplo percorrido |
| Resultados nos casos de teste | ✅ | Tabelas de ablação, categoria, confusão e destaques |
| **Pergunta central: o que cada paradigma trouxe de único** | ❌ fraco | O relatório **troca a pergunta** ("como diferentes paradigmas podem cooperar…", l. 47) e responde em um único parágrafo genérico (l. 198) |
| Código executável + README + base | ⚠️ | OK, mas "Repositório GitHub: TODO" (l. 219 e LEIA-ME) |
| Base: 10+, fácil/ambíguo/faltante, 2+ discordâncias, gabarito, fonte | ✅ | 100 casos 40/20/20/20; 15 conflitos divergiram; `gabaritos.json`; `docs/protocolo.md` (Aos Fatos) |
| Regras explicam por rastro | ⚠️ | Funciona, mas o agente só filtra documentos e **sempre** devolve "insuficiente" (`symbolic.py:91`). O próprio relatório diz que não vota. Risco de o professor considerar o agente de regras subdimensionado (4 regras) |
| Bayes explica por probabilidades | ✅/⚠️ | Rede pgmpy real, mas a orientação vem de regex/identidade literal; na ablação o saldo foi zero (1 ganho, 1 perda) |
| LLM justifica com protocolo | ✅ | O protocolo dizia "Porto Neblina"; corrigido em 07/12, com nova rodada |
| Neuro-simbólico de fato | ✅ | LLM extrai fatos → validação literal → CLIPS encadeia `comparar-mesmo-contexto` → `inferir-apoio/contradicao`. Atende ao critério. Porém só cobre alegações numéricas (56/100 "não se aplica", 25 rejeições, 1 ganho) |
| Ablação | ✅ | 5 configurações, pareceres congelados |
| Declaração de LLM: sistema | ✅ | Modelo, finalidade e verificação (6.1) |
| Declaração de LLM: desenvolvimento | ⚠️ | Lista o que o Codex/Claude fizeram, mas "em que medida revisaram" está vago |
| Declaração de LLM: limitações observadas | ⚠️ | Os dados existem (2 + 25 rejeições, B031, B010, B078, B012/B043), mas estão espalhados; falta uma subseção própria com o título que o professor pediu |
| Demo de 10 min | ❌ | Não existe roteiro (ver roteiro da demo abaixo) |

## 4. Roteiro para estudar o código (ordem sugerida, ~4–6 h)

1. **Domínio** – `src/checagem/domain.py`: `Case`, `Document`, `Opinion`, `Verdict`. Tudo gira em torno disso.
2. **Um caso na mão** – abrir B027 e B084 em `src/checagem/data/sintetica_debate/casos.json` e `gabaritos.json`.
3. **Orquestração** – `application.py`: `collect` (threads, independência) → `decide` → `resolve_synthetic_independent` (ler linha a linha, é o coração do conflito) → `compare_ablations` → `evaluate`.
4. **Regras** – `admissibilidade_v2.clp` + `adapters/symbolic.py::RulesAgent`. Saber explicar `deftemplate`, `defrule`, `assert`, rastro.
5. **LLM** – `protocolo_v2.txt` + `adapters/language.py`: `ChatClient.complete`, `request` (o que é removido do payload), `LanguageAgent.assess` (Pydantic + checagem de citação literal).
6. **Neuro-simbólico** – `language.py::EXTRACT`, `Fact`, `grounded`, `NeuroSymbolicAgent.assess` + `comparacao.clp`. Saber por que isso não é "LLM + if": o LLM gera fatos, o CLIPS faz casamento de padrões e encadeamento.
7. **Bayes** – `adapters/bayesian.py::assess_independent` + `rede_independente.json`. Desenhar a rede no papel (Q, I → A; V, A, C → Z); entender `independent_positions` (regex) e `source_assessments`.
8. **Entrada/saída** – `adapters/cli.py`, `adapters/web.py`, `scripts/avaliar_base_sintetica.py`, `report/reproduzir_resultados.py`.
9. **Testes** – `tests/test_hybrid_v2.py` e `tests/test_debate_corpus.py`: mostram o comportamento esperado de cada agente com LLM simulado.
10. **Exercício de fixação**: rodar `uv run --locked checagem caso B027 --json` e explicar cada campo da saída; depois prever na mão o que muda sem regras e conferir na aba Ablação.

Perguntas que o professor provavelmente fará (prepare respostas): por que as regras não votam? por que Bayes não muda o placar? qual a diferença real do neuro-simbólico para "LLM + if"? os agentes neurais usam o mesmo modelo, isso não os torna dependentes? por que não votação majoritária? como você sabe que o LLM não alucinou? os casos não foram feitos sob medida para os extratores?

## 5. Roteiro da demo (10 min)

Pré-requisitos: servidor aberto (`uv run --locked uvicorn checagem.adapters.web:app --port 8000`), base adaptada selecionada, rodada do relatório (07/12, base Aurora) carregada (sem API). Ter um backup em vídeo/print caso a API falhe.

| Tempo | Conteúdo |
|---|---|
| 0:00–1:00 | Problema (checagem explicável) e pergunta central |
| 1:00–2:30 | Figura 1: os 4 agentes e o coordenador; uma frase por paradigma |
| 2:30–3:00 | Base: 100 casos, 40/20/20/20, gabarito, fonte (Aos Fatos) |
| 3:00–7:00 | **Caso completo com conflito: B027** — alegação "carga tributária de 34% em 2030". D1 retificação vigente (32%), D2 informe de 2029 (33%), D3 primeiro informe superado (34%). Mostrar: rastro das regras (D2 por `excluir-periodo`, D3 por `excluir-versao`), Bayes insuficiente (D3 apoia, D1 contraria), LLM contradiz (C), neuro-simbólico com prova CLIPS em D1 e D3, coordenador decide C pela prova primária admissível (D1). Gabarito = C |
| 7:00–8:00 | Aba Ablação em B027: sem regras → insuficiente (D3 volta e as primárias divergem). Depois B084 (rápido): neuro-simbólico encontra duas primárias vigentes incompatíveis (2% × 1%) e impede a contradição errada do LLM; sem ele → contradita |
| 8:00–9:00 | Tabela geral da ablação + "o que cada paradigma trouxe de único" |
| 9:00–10:00 | Declaração de LLM e limitações (correção do protocolo e nova rodada, base reconstruída com ≥3 documentos, LLM refutando por ausência de registro); conclusão |

Opcional, se a API estiver estável: clicar **Analisar com API** em B027 ao vivo (duas chamadas) para mostrar que não é resultado gravado.

