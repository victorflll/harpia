# Atalhos do Harpia. Rode `make` para ver a lista.
UV := uv run --locked
PORTA ?= 8000

.DEFAULT_GOAL := ajuda
.PHONY: ajuda instalar base testes painel caso reproduzir auditar avaliar relatorio apresentacao roteiro limpar

ajuda: ## Lista os comandos
	@grep -E "^[a-z]+:.*## " $(MAKEFILE_LIST) | awk -F ":.*## " '{printf "  make %-13s %s\n", $$1, $$2}'

instalar: ## Instala as dependências
	uv sync --locked

base: ## Regenera a base sintética Aurora (semente 42)
	$(UV) python scripts/gerar_base_debate.py

testes: ## Roda os testes (sem API)
	$(UV) pytest -q

painel: ## Abre o painel (porta 8000; mude com PORTA=...)
	$(UV) uvicorn checagem.adapters.inbound.web:app --host 127.0.0.1 --port $(PORTA)

caso: ## Analisa um caso pela API (ex.: make caso ID=B027)
	$(UV) checagem caso $(ID)

reproduzir: ## Confere a rodada congelada e regenera as tabelas (sem API)
	$(UV) python report/reproduzir_resultados.py

auditar: ## Reconstrói os pareceres salvos (sem API)
	$(UV) python scripts/auditar_relatorio.py

avaliar: ## Nova rodada completa pela API (ex.: make avaliar SAIDA=resultados/nova)
	@test -n "$(SAIDA)" || (echo "Informe SAIDA=resultados/<nova_pasta>"; exit 1)
	$(UV) python scripts/avaliar_base_sintetica.py --saida $(SAIDA) --workers 4
