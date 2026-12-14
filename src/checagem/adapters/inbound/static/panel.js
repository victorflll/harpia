"use strict";

const byId = (id) => document.getElementById(id);
const category = {
  claro: "Claro", ambiguo: "Ambíguo", dados_faltantes: "Dados faltantes", conflito: "Conflito", real: "Checagem publicada"
};
const agents = {
  regras: "Regras simbólicas", bayes: "Rede bayesiana",
  llm: "Parecer do LLM", neuro: "Inferência neuro-simbólica"
};
const state = {catalog: [], sample: [], selected: null, filter: "sample", request: 0, previews: {}, results: new Map(), inflight: new Map(), api: false, batch: null, drawing: false, seed: null, showAnswers: false, answers: null, loadingAnswers: false, base: "sintetica", collecting: false};
Object.assign(state, {experiment: null, frozen: new Map(), latest: new Map(), source: "recentes"});

// "não se aplica" é uma resposta completa: o agente avaliou e não tem o que comparar.
const answered = (agent) => agent?.status === "ok" || agent?.status === "não se aplica";

// Preferências deste navegador: base escolhida e gabarito visível.
const prefs = {
  get(key) { try { return localStorage.getItem(key); } catch { return null; } },
  set(key, value) { try { localStorage.setItem(key, value); } catch { /* sem armazenamento: segue sem lembrar */ } },
};

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function getJSON(url, options) {
  const response = await fetch(url, options);
  const body = await response.json();
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Falha na requisição.");
  return body;
}

function renderCases() {
  const term = byId("search").value.trim().toLocaleLowerCase("pt-BR");
  const catalog = state.filter === "sample"
    ? state.sample.map((id) => state.catalog.find((item) => item.id === id))
    : state.catalog;
  const visible = catalog.filter((item) => [item.id, item.publication, category[item.category]]
    .some((value) => value.toLocaleLowerCase("pt-BR").includes(term)));
  byId("case-list").replaceChildren(...visible.map((item) => {
    const button = element("button");
    button.type = "button";
    button.dataset.id = item.id;
    button.setAttribute("aria-current", item.id === state.selected ? "true" : "false");
    const label = element("small");
    label.append(element("strong", item.id), document.createTextNode(category[item.category]));
    button.append(label, element("p", item.publication));
    button.addEventListener("click", () => openCase(item.id));
    return button;
  }));
  if (!visible.length) byId("case-list").append(element("p", "Nenhum caso encontrado.", "details"));
}

function renderAgent(name, opinion, analyzed) {
  const panel = element("details", null, "agent");
  panel.open = name === "bayes" || (analyzed && Boolean(opinion));
  const title = element("summary", agents[name] + " ");
  const status = opinion?.status === "ok"
    ? (name === "regras" ? "Filtro documental" : opinion.verdict)
    : (opinion?.status || "Aguardando API");
  title.append(element("small", "· " + status));
  const details = element("div", null, "details");
  details.append(element("p", opinion?.rationale || "Disponível após analisar o caso com a API."));
  const data = opinion?.details || {};
  for (const [label, probability] of Object.entries(data.posterior || {})) {
    const row = element("div", null, "bar-row");
    const bar = element("progress");
    bar.max = 1;
    bar.value = probability;
    bar.setAttribute("aria-label", label);
    row.append(element("span", label), bar, element("span", probability.toLocaleString("pt-BR", {
      style: "percent", maximumFractionDigits: 1
    })));
    details.append(row);
  }
  if (data.acceptance_threshold != null) {
    const labels = {quality: ["Confiabilidade anotada alta", "Confiabilidade anotada média", "Confiabilidade anotada baixa", "Sem fontes"],
      independence: ["Fonte primária presente", "Origens distintas", "Uma única origem", "Sem origens"],
      robustness: ["Fontes robustas", "Fontes com robustez limitada"],
      coverage: ["Cobertura completa", "Cobertura parcial"],
      stance: ["Evidência favorável", "Evidência contrária", "Evidências em conflito", "Sem orientação factual"]};
    const observations = element("ul", null, "bayes-observations");
    for (const [key, value] of Object.entries(data.observacoes || {})) {
      observations.append(element("li", labels[key]?.[value] || key + ": " + value));
    }
    details.append(element("p", "Limiar para conclusão factual: " + pct(data.acceptance_threshold, 1) + "%.", "cell-note"), observations);
    if (data.adequacy_probability != null) {
      details.append(element("p", "Adequação das fontes do dossiê: " + (100 * data.adequacy_probability).toLocaleString("pt-BR", {maximumFractionDigits: 1}) + "%. Esse valor não comprova a alegação."));
      if (!data.orientation_observed) details.append(element("p", "A leitura literal não observou a orientação dos documentos. As probabilidades factuais marginalizam essa informação ausente."));
      const subsets = element("details");
      subsets.append(element("summary", "Adequação por documento e par de fontes"));
      for (const item of data.source_assessments || []) subsets.append(element("p", item.documents.join(" + ") + ": " + (100 * item.probability).toLocaleString("pt-BR", {maximumFractionDigits: 1}) + "%"));
      details.append(subsets);
    }
  }
  if (data.admissible) details.append(element("p", "Admissíveis: " + (data.admissible.join(", ") || "nenhum")));
  for (const warning of data.warnings || []) {
    details.append(element("p", warning.document + " · " + warning.message));
  }
  if (data.trace?.length) {
    const list = element("ul", null, "trace");
    for (const step of data.trace) list.append(element("li", step.documento + " · " + step.regra));
    details.append(list);
  }
  for (const quote of data.citations || []) {
    if (quote.quote.length > 500) {
      const source = element("details");
      source.append(element("summary", quote.document + " · Ler documento citado"), element("p", quote.quote));
      details.append(source);
    } else {
      details.append(element("p", quote.document + " · “" + quote.quote + "”"));
    }
  }
  for (const missing of data.missing || []) details.append(element("p", "Lacuna: " + missing));
  panel.append(title, details);
  return panel;
}

const versionLabels = {
  vigente: "Versão válida", superada: "Substituída por correção", nao_verificada: "Versão documental não verificada"
};

const temporalKinds = {
  publicacao: "Publicação da fonte", atualizacao: "Atualização da fonte",
  publicacao_mencionada: "Publicação citada no texto", atualizacao_mencionada: "Atualização citada no texto",
  periodo_dados: "Período no trecho", periodo_anotado: "Período anotado",
  inicio_vigencia: "Início de vigência", fim_vigencia: "Fim de vigência",
  vigencia: "Vigência mencionada", referencia_temporal: "Referência temporal",
  ano_referencia_legal: "Ano em referência legal"
};
const temporalOrigins = {
  texto_fonte: "Texto da fonte", metadados_html: "Metadados da página",
  titulo_referencia: "Título da referência", url_fonte: "URL da fonte",
  alegacao: "Texto da alegação", anotacao: "Anotação manual"
};

function temporalValue(reference) {
  if (/^\d{4}-\d{2}-\d{2}$/.test(reference.value)) return reference.value.split("-").reverse().join("/");
  if (/^\d{4}-\d{2}$/.test(reference.value)) return reference.value.slice(5) + "/" + reference.value.slice(0, 4);
  return reference.value;
}

function temporalTable(references) {
  const container = element("details", null, "temporal-details");
  container.open = true;
  container.append(element("summary", "Datas e períodos identificados · " + references.length));
  const scroll = element("div", null, "temporal-scroll");
  scroll.tabIndex = 0;
  scroll.setAttribute("aria-label", "Referências temporais e seus trechos de origem");
  const table = element("table", null, "temporal-table");
  const header = element("tr");
  for (const text of ["Informação", "Data ou período", "Origem e trecho"]) {
    const cell = element("th", text);
    cell.scope = "col";
    header.append(cell);
  }
  const head = element("thead");
  head.append(header);
  const body = element("tbody");
  for (const reference of references) {
    const row = element("tr");
    const info = element("td", temporalKinds[reference.kind] || reference.kind);
    const value = element("td");
    value.append(element("strong", temporalValue(reference)));
    if (reference.status !== "explicito") {
      value.append(element("small", reference.status === "ambiguo" ? "Ambíguo" : "Indício", "temporal-status"));
    }
    const provenance = element("td", temporalOrigins[reference.origin] || reference.origin);
    const evidence = element("details");
    evidence.append(element("summary", "Ver trecho"), element("p", reference.quote));
    provenance.append(evidence);
    row.append(info, value, provenance);
    body.append(row);
  }
  table.append(head, body);
  scroll.append(table);
  container.append(scroll);
  return container;
}

const agentRoles = {regras: "Filtra fontes", bayes: "Estima probabilidades", llm: "Interpreta o texto", neuro: "Compara fatos"};

function renderJury(data) {
  const final = data.resultado?.veredito;
  let voters = 0, aligned = 0;
  byId("jury").replaceChildren(...Object.keys(agents).map((name) => {
    const opinion = data.agentes[name];
    const ok = opinion?.status === "ok";
    const vote = !ok ? (opinion?.status || "Aguardando API")
      : name === "regras" ? opinion.details.admissible.length + " admissível(is)" : opinion.verdict;
    if (ok && name !== "regras") {
      voters++;
      if (vote === final) aligned++;
    }
    const item = element("li", null, "vote");
    item.dataset.aligned = String(Boolean(final) && vote === final);
    item.append(element("small", agentRoles[name]), element("strong", agents[name]), badge(vote));
    return item;
  }));
  byId("jury-agreement").textContent = final
    ? aligned + " de " + voters + " pareceres coincidem com a decisão"
    : "Prévia local";
}

function renderCase(data) {
  const {caso, resultado, gabarito} = data;
  const admitted = data.agentes.regras?.details.admissible || [];
  const claimTemporal = byId("claim-temporal");
  claimTemporal.hidden = caso.category !== "real" && !(caso.temporal || []).length;
  claimTemporal.replaceChildren(element("h3", "Referências temporais da alegação"));
  if ((caso.temporal || []).length) {
    claimTemporal.append(temporalTable(caso.temporal));
  } else {
    claimTemporal.append(element("p", "A alegação não informa uma data ou período explícito. Os documentos abaixo podem fornecer contexto."));
  }
  const steps = [
    ["Simbólico · Regras", admitted.length ? admitted.join(", ") + " admissível(is)" : "Nenhum documento admissível"],
    ["Bayesiano · Probabilidades", data.agentes.bayes?.status === "ok" ? data.agentes.bayes.verdict : "Inferência bayesiana"],
    ["LLM · Interpretação", data.agentes.llm?.status === "ok" ? data.agentes.llm.verdict : "Parecer de linguagem"],
    ["Neuro-simbólico · Comparação", data.agentes.neuro?.status === "ok" ? data.agentes.neuro.verdict
      : data.agentes.neuro?.status === "não se aplica" ? "Sem número comparável" : "Entidade, métrica, período e unidade"],
    ["Coordenador · Resolução de conflitos", resultado?.veredito || "Aguardando os pareceres"]
  ];
  byId("decision-flow").replaceChildren(...steps.map(([title, body]) => {
    const step = element("li");
    if (title.startsWith("Coordenador")) step.className = "coordinator-step";
    step.append(element("strong", title), element("small", body));
    return step;
  }));
  byId("case-label").textContent = caso.id + " / " + category[caso.category].toUpperCase() + " / " + caso.period;
  byId("claim").textContent = caso.publication;
  const provenance = byId("case-provenance");
  provenance.hidden = !data.proveniencia;
  provenance.replaceChildren();
  if (data.proveniencia) {
    const source = data.proveniencia;
    provenance.append(element("summary", "Origem e adaptação deste caso"),
      element("p", "Cenário fictício de Aurora. Os documentos abaixo foram criados para este caso e não são documentos sobre os participantes reais."),
      element("p", "Alegação de origem #" + source.original_id + " · " + source.original_speaker),
      element("blockquote", source.original_publication),
      sourceLink(source.source_url, "Consultar publicação de origem"));
  }
  const contextLabels = {falante: "Quem disse", interlocutor: "Para quem", evento: "Onde", referente: "Referente", parentesco: "Relação entre envolvidos",
    tema: "Tema", resumo_da_publicacao: "Resumo", checagem_publicada_por: "Checagem de", publicado_por: "Publicado por", publicado_em: "Data da publicação"};
  if (data.proveniencia) contextLabels.tema = "Tema de origem";
  const context = Object.entries(caso.context || {}).filter(([key]) => key in contextLabels);
  if (resultado?.alegacao && resultado.alegacao !== caso.publication) {
    contextLabels.proposicao = "Proposição analisada";
    context.push(["proposicao", resultado.alegacao]);
  }
  byId("claim-context").hidden = !context.length;
  byId("claim-context").replaceChildren(...context.map(([key, value]) => {
    const row = element("div");
    row.dataset.key = key;
    row.append(element("dt", contextLabels[key]), element("dd", value));
    return row;
  }));
  byId("api-status").textContent = data.modelos.join(", ") ||
    (data.api_configurada ? "API configurada" : "API sem credencial");
  byId("verdict-value").textContent = resultado?.veredito || "Aguardando análise";
  byId("verdict-value").closest(".verdict").dataset.verdict = resultado?.veredito || "";
  byId("verdict-reason").textContent = resultado?.justificativa ||
    "Prévia local com regras e probabilidades. O veredito requer análise com API.";
  const disagreements = Object.entries(resultado?.divergencia || {});
  byId("disagreements").textContent = disagreements.length
    ? "Divergência · " + disagreements.map(([name, verdict]) => agents[name] + ": " + verdict).join("  /  ")
    : "";
  byId("decision-warnings").replaceChildren(...[...(resultado?.arbitragem || []), ...(resultado?.avisos || [])].map((warning) => element("li", warning)));
  renderJury(data);
  byId("agents").replaceChildren(...Object.keys(agents).map((name) => renderAgent(name, data.agentes[name], Boolean(resultado))));
  byId("document-count").textContent = String(caso.documents.length).padStart(2, "0");
  byId("documents").replaceChildren(...caso.documents.map((doc) => {
    const block = element("article", null, "document");
    const viaSearch = (data.fontes || []).some((source) => source.document === doc.id && source.origem === "busca");
    const decisive = (resultado?.evidencias || []).filter((item) => item.document === doc.id);
    const body = element("details");
    body.append(element("summary", "Ler texto coletado"), element("p", doc.text));
    block.append(element("small", [doc.id, doc.kind === "primaria" ? "Primária" : "Secundária",
      doc.period === "não informado" ? "Sem período único anotado" : "Dados de " + doc.period,
      versionLabels[doc.version] || doc.version].join(" · ")) ,
      element("strong", doc.origin));
    if (viaSearch) block.append(element("span", "Encontrada na busca web", "search-tag"));
    if (doc.url) {
      block.append(sourceLink(doc.url, "Abrir fonte"), body);
    } else {
      block.append(element("p", doc.text));
    }
    if ((doc.temporal || []).length) block.append(temporalTable(doc.temporal));
    else if (doc.url) block.append(element("p", "Datas e períodos não identificados no texto coletado.", "cell-note"));
    for (const item of decisive) {
      const label = item.verdict === "evidência insuficiente" ? "Documento considerado" : "Evidência da decisão";
      block.append(element("p", item.quote.length > 500
        ? label + " · disponível em Ler texto coletado"
        : label + " · “" + item.quote + "”", "source-label"));
    }
    return block;
  }));
  if (!caso.documents.length) byId("documents").append(element("p", "Este caso foi cadastrado sem documentos. Consulte o parecer para ver como a publicação foi classificada.", "details"));
  byId("gold").replaceChildren(element("strong", gabarito.source_label || gabarito.verdict), element("p", gabarito.rationale),
    ...[gabarito.missing].filter(Boolean).map((value) => element("p", "Lacuna: " + value)));
  if (gabarito.source_url) byId("gold").append(sourceLink(gabarito.source_url, "Abrir checagem publicada"));
  if (gabarito.source_label && gabarito.verdict === null) {
    byId("gold").append(element("p", "Este rótulo não tem equivalência direta nos vereditos do sistema e fica fora do cálculo de acerto."));
  }
  byId("collect-sources").hidden = caso.category !== "real";
  byId("collect-sources").disabled = state.collecting;
  byId("source-reports").replaceChildren(...(data.fontes || []).map((source) => {
    const row = element("div", null, "source-report");
    row.append(sourceLink(source.url, (source.origem === "busca" ? "Busca · " : "") + source.document + " · " + source.titulo),
      element("small", source.status === "ok"
        ? "Texto coletado" + (source.truncated ? " · trecho limitado a 20 mil caracteres" : "")
        : source.error || source.status, "cell-note"));
    if (source.refresh_error) {
      row.append(element("small", "Atualização falhou. Exibindo a coleta anterior. " + source.refresh_error, "cell-note"));
    }
    if (source.status !== "ok" && (source.temporal || []).length) {
      row.append(temporalTable(source.temporal));
    }
    return row;
  }));
  byId("gold").className = "details";
  byId("run").disabled = !data.api_configurada || state.collecting || state.inflight.has(caso.id);
  syncRunButton();
  const unavailable = Object.entries(data.agentes).filter(([, opinion]) => !answered(opinion));
  const partial = unavailable.length
    ? "Análise parcial. Indisponível: " + unavailable.map(([name]) => agents[name]).join(", ") + "."
    : "";
  byId("feedback").textContent = [data.origem === "experimento" ? "Resultado preservado da rodada do relatório." : "", partial, resultado?.proxima_acao,
    !resultado && !data.api_configurada ? "Adicione OPENAI_API_KEY ao .env para executar uma nova análise." : ""
  ].filter(Boolean).join(" ");
}

async function loadCase(id, live = false) {
  const request = ++state.request;
  const switching = state.selected !== id;
  state.selected = id;
  byId("collect-sources").disabled = true;
  for (const item of byId("case-list").querySelectorAll("button")) {
    item.setAttribute("aria-current", item.dataset.id === id ? "true" : "false");
  }
  if (switching) byId("gold").closest("details").open = false;
  byId("workspace-main").setAttribute("aria-busy", "true");
  byId("run").disabled = true;
  byId("feedback").textContent = live ? "Consultando os agentes. A API pode levar alguns segundos…" : "Carregando dossiê…";
  const url = "/api/casos/" + encodeURIComponent(id);
  try {
    const data = live ? await analyze(id) : state.results.get(id) || await getJSON(url);
    state.api = data.api_configurada;
    if (request === state.request) renderCase(data);
  } catch (error) {
    if (request === state.request) {
      byId("feedback").textContent = error.message;
      byId("run").disabled = !live;
      byId("collect-sources").disabled = false;
    }
  } finally {
    if (request === state.request) byId("workspace-main").setAttribute("aria-busy", "false");
  }
}

document.querySelectorAll("[data-filter]").forEach((button) => {
  button.addEventListener("click", () => {
    state.filter = button.dataset.filter;
    document.querySelectorAll("[data-filter]").forEach((item) =>
      item.setAttribute("aria-pressed", item.dataset.filter === state.filter ? "true" : "false"));
    renderCases();
    renderMatrix();
  });
});
byId("search").addEventListener("input", renderCases);
byId("run").addEventListener("click", () => loadCase(state.selected, true));

const variants = {
  completo: "Completo", sem_regras: "Sem regras", sem_bayes: "Sem Bayes",
  sem_llm: "Sem parecer LLM", sem_neuro: "Sem neuro-simbólico"
};

function setView(view) {
  for (const key of ["matrix", "detail", "ablation"]) byId(key).hidden = key !== view;
  document.querySelectorAll("[data-view]").forEach((button) =>
    button.setAttribute("aria-pressed", button.dataset.view === view ? "true" : "false"));
  if (view === "detail" && !state.selected && state.sample.length) {
    loadCase(state.sample.includes("C009") ? "C009" : state.sample[0]);
  }
  if (view === "ablation") renderAblation();
}

function openCase(id) {
  loadCase(id);
  setView("detail");
}

function syncRunButton() {
  const busy = state.inflight.has(state.selected);
  const run = byId("run");
  run.classList.toggle("busy", busy);
  run.setAttribute("aria-busy", String(busy));
  run.firstChild.textContent = busy ? "Analisando… " : "Analisar com API ";
}

function analyze(id) {
  if (state.inflight.has(id)) return state.inflight.get(id);
  const request = getJSON("/api/casos/" + encodeURIComponent(id) + "/analisar", {
    method: "POST", headers: {"X-Checagem-Local": "1"}
  }).then((data) => {
    state.latest.set(id, data);
    selectResults("recentes");
    return data;
  }).finally(() => {
    state.inflight.delete(id);
    renderMatrix();
    syncRunButton();
    renderAblation();
  });
  state.inflight.set(id, request);
  renderMatrix();
  syncRunButton();
  return request;
}

function badge(label) {
  const styles = {"sustentada": "support", "contradita": "contradiction",
    "evidência insuficiente": "abstain", "indisponível": "contradiction",
    "Aguardando API": "wait", "Não executado": "wait", "Em análise…": "wait", "não se aplica": "na"};
  const node = element("span", label, "badge " + (styles[label] || ""));
  if (label === "Em análise…") node.prepend(element("span", null, "spinner"));
  return node;
}

function renderMatrix() {
  const term = byId("matrix-search").value.trim().toLocaleLowerCase("pt-BR");
  const items = state.filter === "sample"
    ? state.sample.map((id) => state.catalog.find((item) => item.id === id))
    : state.catalog;
  const rows = items.filter((item) => [item.id, item.publication, category[item.category]]
    .some((value) => value.toLocaleLowerCase("pt-BR").includes(term)));
  byId("matrix-rows").replaceChildren(...rows.map((item) => {
    const row = element("tr");
    row.classList.toggle("running", state.inflight.has(item.id));
    const heading = element("th");
    heading.scope = "row";
    const link = element("button", null, "case-link");
    link.type = "button";
    link.append(element("strong", item.id), document.createTextNode(category[item.category]),
      element("small", item.publication));
    link.addEventListener("click", () => openCase(item.id));
    heading.append(link);
    row.append(heading);
    const run = state.results.get(item.id);
    const preview = run?.agentes || state.previews[item.id];
    for (const name of Object.keys(agents)) {
      const cell = element("td");
      const opinion = preview?.[name];
      if (opinion?.status === "ok" && name === "regras") {
        const count = opinion.details.admissible.length;
        cell.append(badge(count ? count + " admissível(is)" : "Sem admissíveis"));
      } else {
        cell.append(badge(opinion?.status === "ok" ? opinion.verdict :
          opinion?.status || (preview ? "Aguardando API" : "Não executado")));
        if (name === "bayes" && opinion?.details.observacoes) {
          const observations = Object.keys(opinion.details.observacoes);
          const probability = opinion.details.posterior[opinion.verdict];
          cell.append(element("small", opinion.details.orientation_observed === false ? "Orientação não observada" : observations.length ? probability.toLocaleString("pt-BR", {
            style: "percent", maximumFractionDigits: 1
          }) : "Sem sinais observados", "cell-note"));
        }
      }
      row.append(cell);
    }
    const coordinator = element("td");
    coordinator.append(badge(state.inflight.has(item.id) ? "Em análise…" :
      run?.resultado?.veredito || (preview ? "Aguardando API" : "Não executado")));
    if (run && Object.keys(run.resultado?.divergencia || {}).length) {
      coordinator.append(element("small", "↳ Divergência", "cell-note"));
    }
    if (run && Object.values(run.agentes).some((agent) => !answered(agent))) {
      coordinator.append(element("small", "Análise parcial", "cell-note"));
    }
    row.append(coordinator);
    if (state.showAnswers) {
      const answer = element("td");
      answer.append(badge(state.answers[item.id]));
      row.append(answer);
    }
    row.append(actionCell(item.id));
    return row;
  }));
  if (!rows.length && state.catalog.length) {
    const row = element("tr");
    const cell = element("td", "Nenhum caso corresponde à busca.");
    cell.colSpan = state.showAnswers ? 8 : 7;
    row.append(cell);
    byId("matrix-rows").append(row);
  }
  const scope = batchScope();
  const missing = scope.filter(pending).length;
  const idle = !state.api || Boolean(state.batch) || state.drawing;
  for (const [id, force, label] of [
    ["run-sample", false, missing ? "Analisar " + missing + " pendente" + (missing > 1 ? "s" : "") : "Nenhum pendente"],
    ["run-all", true, "Reanalisar todos (" + scope.length + ")"],
  ]) {
    const button = byId(id);
    const running = state.batch?.force === force;
    button.classList.toggle("busy", running);
    button.setAttribute("aria-busy", String(running));
    button.textContent = running ? "Analisando lote…" : label;
    button.disabled = idle || !(force ? scope.length : missing);
  }
  byId("resample").disabled = Boolean(state.batch) || state.drawing || state.loadingAnswers || !state.catalog.length;
  byId("dataset").disabled = Boolean(state.batch) || state.drawing || state.inflight.size > 0 || state.collecting || state.loadingAnswers;
  byId("answer-heading").hidden = !state.showAnswers;
  for (const toggle of document.querySelectorAll("[data-toggle-answers]")) {
    toggle.disabled = state.loadingAnswers || state.drawing || !state.catalog.length;
    toggle.setAttribute("aria-pressed", String(state.showAnswers));
    toggle.querySelector("span").textContent = state.showAnswers ? "Ocultar gabarito" : "Mostrar gabarito";
  }
  byId("result-source").disabled = Boolean(state.batch) || state.inflight.size > 0 || state.drawing || state.collecting;
  byId("sample-seed").textContent = state.seed === null ? "" : "Semente da amostra " + state.seed;
  byId("stop-batch").hidden = !state.batch;
  byId("stop-batch").disabled = Boolean(state.batch?.stop);
  if (!state.batch && scope.length) {
    const count = scope.filter((id) => state.results.has(id)).length;
    const failures = scope.filter((id) => state.results.has(id) && Object.values(state.results.get(id).agentes).some((agent) => !answered(agent))).length;
    byId("matrix-status").textContent = count + " / " + scope.length +
      " com análise registrada" + (failures ? " · " + failures + " com falha de agente" : "");
  }
}

const VERDICTS = [
  ["sustentada", "Sustentada", "✓"], ["evidência insuficiente", "Insuficiente", "?"],
  ["contradita", "Contradita", "✕"], ["fora do escopo factual", "Fora do escopo", "—"],
];
const pct = (part, total) => total ? Math.round(100 * part / total) : 0;

function statTile(value, label) {
  const tile = element("div", null, "stat-tile");
  tile.append(element("strong", value), element("span", label));
  return tile;
}

function ablationCharts(complete, comparable) {
  const wrap = element("div", null, "ablation-charts");
  const scores = Object.entries(variants).map(([key, name]) => ({
    key, name,
    correct: comparable.filter((run) => run.ablacoes[key].veredito === run.gabarito.verdict).length,
    changed: complete.filter((run) => run.ablacoes[key].veredito !== run.ablacoes.completo.veredito).length,
  }));
  const full = scores[0];
  const worst = scores.slice(1).reduce((a, b) => (b.changed > a.changed ? b : a), scores[1]);
  const tiles = element("div", null, "stat-row");
  tiles.append(
    statTile(String(complete.length), "casos na comparação"),
    statTile(full.correct + " de " + comparable.length, (state.base === "real" ? "concordâncias" : "acertos") + " do sistema completo"),
    statTile(worst.changed ? worst.name : "—", worst.changed ? "remoção que mais muda (" + worst.changed + " caso" + (worst.changed > 1 ? "s" : "") + ")" : "nenhuma remoção mudou vereditos"),
  );
  wrap.append(tiles);

  // Gráfico 1: acertos por configuração (uma série, barras horizontais).
  const accuracy = element("figure", null, "chart");
  accuracy.append(element("figcaption", state.base === "real"
    ? "Concordância com os rótulos da publicação" : "Acertos em relação ao gabarito", "chart-title"));
  if (state.base === "real") accuracy.append(element("p",
    (complete.length - comparable.length) + " caso(s) com rótulo Impreciso ficam fora deste cálculo.", "chart-note"));
  for (const score of scores) {
    const row = element("div", null, "hbar-row");
    const track = element("div", null, "hbar-track");
    const fill = element("div", null, "hbar-fill" + (score.key === "completo" ? " is-full" : ""));
    fill.style.width = pct(score.correct, comparable.length) + "%";
    track.append(fill);
    track.dataset.tip = score.name + ": " + score.correct + " de " + comparable.length + " (" + pct(score.correct, comparable.length) +
      "%) · " + (score.key === "completo" ? "referência" : score.changed + " veredito(s) diferente(s) do completo");
    const value = element("span", score.correct + "/" + comparable.length, "hbar-value");
    row.append(element("span", score.name, "hbar-label"), track, value,
      element("span", score.key === "completo" ? "" : score.changed ? "muda " + score.changed : "igual", "hbar-delta"));
    accuracy.append(row);
  }
  wrap.append(accuracy);

  // Gráfico 2: distribuição dos vereditos por configuração (barras 100% empilhadas).
  const mix = element("figure", null, "chart");
  mix.append(element("figcaption", "Distribuição dos vereditos", "chart-title"));
  const legend = element("div", null, "chart-legend");
  for (const [code, label, mark] of VERDICTS) {
    const key = element("span", null, "legend-item");
    key.append(element("i", mark, "swatch v-" + code.split(" ")[0]), document.createTextNode(label));
    legend.append(key);
  }
  mix.append(legend);
  for (const [key, name] of Object.entries(variants)) {
    const counts = VERDICTS.map(([code]) => complete.filter((run) => run.ablacoes[key].veredito === code).length);
    const row = element("div", null, "hbar-row");
    const stack = element("div", null, "stack");
    VERDICTS.forEach(([code, label, mark], index) => {
      if (!counts[index]) return;
      const segment = element("div", counts[index], "segment v-" + code.split(" ")[0]);
      segment.style.flexGrow = counts[index];
      segment.dataset.tip = name + " · " + label + ": " + counts[index] + " de " + complete.length + " (" + pct(counts[index], complete.length) + "%)";
      segment.prepend(element("b", mark));
      stack.append(segment);
    });
    row.append(element("span", name, "hbar-label"), stack);
    mix.append(row);
  }
  wrap.append(mix);
  return wrap;
}

// Tooltip único para os gráficos: segue o ponteiro e lê data-tip do elemento sob ele.
const tooltip = element("div", null, "chart-tooltip");
tooltip.setAttribute("role", "tooltip");
tooltip.hidden = true;
document.body.append(tooltip);
document.addEventListener("pointermove", (event) => {
  const target = event.target.closest?.("[data-tip]");
  tooltip.hidden = !target;
  if (!target) return;
  tooltip.textContent = target.dataset.tip;
  tooltip.style.left = Math.min(event.clientX + 14, innerWidth - tooltip.offsetWidth - 8) + "px";
  tooltip.style.top = event.clientY + 16 + "px";
});

function renderAblation() {
  const content = byId("ablation-content");
  const scope = byId("ablation-scope").value;
  const ids = new Set(state.catalog.map((item) => item.id));
  const runs = [...state.results.values()].filter((run) => ids.has(run.caso.id) &&
    (scope === "all" || scope === "sample" && state.sample.includes(run.caso.id) ||
      state.experiment?.desenho[run.caso.id]?.particao === scope));
  // Uma falha faz parte do experimento. Só a ausência de uma configuração
  // impede a comparação. Excluir as falhas mudaria a amostra do relatório.
  const complete = runs.filter((run) => Object.keys(variants).every((key) => run.ablacoes?.[key]));
  const failures = complete.filter((run) => Object.values(run.agentes).some((agent) => !answered(agent))).length;
  content.replaceChildren(element("p", complete.length + " casos com as cinco configurações salvas. " +
    failures + " com falha de agente, incluídos na comparação." +
    (runs.length > complete.length ? " " + (runs.length - complete.length) + " sem todas as ablações." : ""), "footnote"));
  if (scope === "teste" || scope === "desenvolvimento") content.append(element("p",
    scope === "teste" ? "70 casos definidos antes da rodada, sem repetir alegações de origem do recorte de desenvolvimento. As famílias linguísticas podem se repetir. Dossiês e gabaritos são autorais."
      : "30 casos do recorte de desenvolvimento, estratificados por categoria. A rodada preserva os pareceres originais, incluindo falhas.", "scope-note"));
  if (!complete.length) {
    const action = element("button", "Abrir matriz de casos", "primary");
    action.type = "button";
    action.addEventListener("click", () => setView("matrix"));
    content.append(element("p", "Não há resultados salvos para este recorte."), action);
    return;
  }
  const comparable = complete.filter((run) => run.gabarito.verdict !== null);
  const charts = ablationCharts(complete, comparable);
  const scroll = element("div", null, "table-scroll");
  scroll.tabIndex = 0;
  scroll.setAttribute("aria-label", "Tabela de resultados por ablação");
  const table = element("table");
  const head = element("thead");
  const header = element("tr");
  for (const label of ["Caso", ...Object.values(variants), ...(state.showAnswers ? ["Gabarito"] : [])]) {
    const cell = element("th", label);
    cell.scope = "col";
    header.append(cell);
  }
  head.append(header);
  const body = element("tbody");
  for (const run of [...complete].sort((a, b) => a.caso.id.localeCompare(b.caso.id))) {
    const row = element("tr");
    const heading = element("th");
    heading.scope = "row";
    const link = element("button", run.caso.id + " · " + category[run.caso.category], "case-link");
    link.type = "button";
    link.addEventListener("click", () => openCase(run.caso.id));
    heading.append(link);
    const partition = state.experiment?.desenho[run.caso.id]?.particao;
    if (partition) heading.append(element("small", partition === "teste" ? "Recorte de teste" : "Desenvolvimento", "cell-note"));
    row.append(heading);
    for (const key of Object.keys(variants)) {
      const result = run.ablacoes[key];
      const cell = element("td");
      cell.append(badge(result.veredito));
      if (result.veredito !== run.ablacoes.completo.veredito) {
        cell.classList.add("changed");
        cell.append(element("small", "Decisão alterada", "cell-note"));
      }
      const explanation = element("details", null, "ablation-explanation");
      explanation.append(element("summary", "Ver explicação"), element("p", result.justificativa));
      const posterior = result.bayes_posterior;
      if (posterior) {
        for (const [label, value] of Object.entries(posterior)) {
          explanation.append(element("small", label + ": " + (100 * value).toLocaleString("pt-BR", {maximumFractionDigits: 1}) + "%"));
        }
      }
      cell.append(explanation);
      row.append(cell);
    }
    if (state.showAnswers) {
      const cell = element("td");
      cell.append(badge(run.gabarito.source_label || run.gabarito.verdict));
      row.append(cell);
    }
    body.append(row);
  }
  table.append(head, body);
  scroll.append(table);
  content.append(charts, ablationSummary(complete, comparable), element("h3", "Veredito por caso", "chart-title"), scroll);
}

function ablationSummary(runs, comparable) {
  const section = element("section", null, "ablation-summary");
  section.append(element("h3", "Efeito de cada remoção", "chart-title"), element("p",
    "Acertos perdidos e erros corrigidos são comparados caso a caso com o sistema completo. Abstenção é uma saída, não uma falha de execução.", "chart-note"));
  const scroll = element("div", null, "table-scroll");
  scroll.tabIndex = 0;
  const table = element("table");
  const head = element("thead");
  const header = element("tr");
  for (const label of ["Configuração", "Acertos", "Δ acertos", "Abstenções", "Decisões alteradas", "Acertos perdidos", "Erros corrigidos"]) {
    const cell = element("th", label);
    cell.scope = "col";
    header.append(cell);
  }
  head.append(header);
  const body = element("tbody");
  const fullCorrect = comparable.filter((run) => run.ablacoes.completo.veredito === run.gabarito.verdict).length;
  for (const [key, label] of Object.entries(variants)) {
    const correct = comparable.filter((run) => run.ablacoes[key].veredito === run.gabarito.verdict).length;
    const lost = comparable.filter((run) => run.ablacoes.completo.veredito === run.gabarito.verdict && run.ablacoes[key].veredito !== run.gabarito.verdict).length;
    const fixed = comparable.filter((run) => run.ablacoes.completo.veredito !== run.gabarito.verdict && run.ablacoes[key].veredito === run.gabarito.verdict).length;
    const changed = runs.filter((run) => run.ablacoes[key].veredito !== run.ablacoes.completo.veredito).length;
    const abstentions = runs.filter((run) => run.ablacoes[key].veredito === "evidência insuficiente").length;
    const row = element("tr");
    const heading = element("th", label);
    heading.scope = "row";
    row.append(heading, ...[correct + "/" + comparable.length, key === "completo" ? "—" : String(correct - fullCorrect),
      abstentions, key === "completo" ? "—" : changed, key === "completo" ? "—" : lost, key === "completo" ? "—" : fixed].map((value) => element("td", value)));
    body.append(row);
  }
  table.append(head, body);
  scroll.append(table);
  section.append(scroll);
  return section;
}

byId("ablation-scope").addEventListener("change", renderAblation);

document.querySelectorAll("[data-view]").forEach((button) =>
  button.addEventListener("click", () => setView(button.dataset.view)));
byId("matrix-search").addEventListener("input", renderMatrix);
byId("stop-batch").addEventListener("click", () => {
  state.batch.stop = true;
  byId("stop-batch").disabled = true;
  byId("matrix-status").textContent = "Parando após o caso em andamento…";
});

function actionCell(id) {
  const cell = element("td", null, "action-cell");
  const running = state.inflight.has(id);
  const done = state.results.has(id);
  const label = running ? "Analisando " + id + "…" : (done ? "Reanalisar " : "Analisar ") + id + " com API";
  const button = element("button", null, "row-action");
  button.type = "button";
  button.title = label;
  button.setAttribute("aria-label", label);
  // Ícones: play para analisar, seta circular para reanalisar, spinner enquanto roda.
  button.innerHTML = running ? '<span class="spinner"></span>' : done
    ? '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.34-5.66M20 4v5h-5"/></svg>'
    : '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7z" class="fill"/></svg>';
  button.disabled = running || !state.api || Boolean(state.batch) || state.drawing;
  button.addEventListener("click", async () => {
    try {
      await analyze(id);
      byId("matrix-status").textContent = id + " analisado e salvo.";
    } catch (error) {
      byId("matrix-status").textContent = id + " · " + error.message;
    }
  });
  cell.append(button);
  return cell;
}

function batchScope() {
  return state.filter === "sample" ? [...state.sample] : state.catalog.map((item) => item.id);
}

// Uma falha já registrada também é um resultado. Reexecutá-la é uma ação explícita.
function pending(id) {
  return !state.results.has(id);
}

byId("run-sample").addEventListener("click", () => runBatch(false));
byId("run-all").addEventListener("click", () => runBatch(true));

async function runBatch(force) {
  const ids = batchScope().filter((id) => force || pending(id));
  const batch = {stop: false, force};
  state.batch = batch;
  renderMatrix();
  let done = 0;
  let partial = 0;
  let errorMessage = "";
  try {
    for (const id of ids) {
      if (batch.stop) break;
      byId("matrix-status").textContent = "Analisando " + id + " · " + (done + 1) + " / " + ids.length;
      const data = await analyze(id);
      if (Object.values(data.agentes).some((agent) => !answered(agent))) partial++;
      done++;
    }
  } catch (error) {
    errorMessage = " · " + error.message;
  } finally {
    state.batch = null;
    renderMatrix();
    const status = done === ids.length ? "Lote concluído" : "Lote interrompido";
    byId("matrix-status").textContent = status + " · " + done + " / " + ids.length +
      " processados · " + partial + " parciais" + errorMessage;
  }
}

document.querySelectorAll("[data-toggle-answers]").forEach((button) => button.addEventListener("click", async () => {
  state.loadingAnswers = true;
  renderMatrix();
  let errorMessage = "";
  try {
    if (!state.answers) state.answers = await getJSON("/api/gabaritos?base=" + state.base);
    state.showAnswers = !state.showAnswers;
    prefs.set("gabarito", state.showAnswers ? "1" : "0");
  } catch (error) {
    errorMessage = error.message;
  } finally {
    state.loadingAnswers = false;
    renderMatrix();
    renderAblation();
    if (errorMessage) byId("matrix-status").textContent = errorMessage;
  }
}));

byId("resample").addEventListener("click", async () => {
  state.drawing = true;
  renderMatrix();
  let errorMessage = "";
  try {
    const data = await getJSON("/api/casos?sortear=true&base=" + state.base, {cache: "no-store"});
    state.sample = data.amostra;
    Object.assign(state.previews, data.previas);
    state.seed = data.semente;
    state.api = data.api_configurada;
    state.filter = "sample";
    document.querySelectorAll("[data-filter]").forEach((item) =>
      item.setAttribute("aria-pressed", item.dataset.filter === "sample" ? "true" : "false"));
    renderCases();
  } catch (error) {
    errorMessage = error.message;
  } finally {
    state.drawing = false;
    renderMatrix();
    renderAblation();
    if (errorMessage) byId("matrix-status").textContent = errorMessage;
  }
});

function sourceLink(url, text) {
  const link = element("a", text);
  if (/^https?:\/\//i.test(url)) link.href = url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

async function loadCatalog(base) {
  const previousBase = state.base;
  state.drawing = true;
  renderMatrix();
  try {
    const [data, saved, experiment] = await Promise.all([
      getJSON("/api/casos?base=" + encodeURIComponent(base)),
      getJSON("/api/analises?base=" + encodeURIComponent(base)),
      base === "sintetica" ? getJSON("/api/experimento") : Promise.resolve(null),
    ]);
    state.request++;
    state.base = data.base;
    state.catalog = data.casos;
    state.sample = data.amostra;
    state.previews = data.previas;
    state.seed = data.semente;
    state.api = data.api_configurada;
    state.experiment = experiment;
    state.frozen = new Map(Object.entries(experiment?.casos || {}));
    const currentIds = new Set(data.casos.map((item) => item.id));
    state.latest = new Map(Object.entries(saved).filter(([id, run]) => currentIds.has(id) && (base !== "sintetica" || run.coordenacao === "independente")));
    selectResults(experiment ? "experimento" : "recentes");
    state.selected = null;
    state.answers = null;
    state.showAnswers = false;
    state.filter = experiment ? "all" : "sample";
    byId("search").value = "";
    byId("matrix-search").value = "";
    document.querySelectorAll("[data-filter]").forEach((item) =>
      item.setAttribute("aria-pressed", item.dataset.filter === state.filter ? "true" : "false"));
    document.querySelectorAll('[data-count="sample"]').forEach((item) => item.textContent = data.amostra.length);
    document.querySelectorAll('[data-count="all"]').forEach((item) => item.textContent = data.casos.length);
    byId("base-label").textContent = base === "real" ? "Ranking dos Políticos · base real" : "Aurora · cenários adaptados do debate";
    byId("real-notice").hidden = base !== "real";
    byId("sample-description").textContent = data.descricao_amostra;
    byId("dataset").value = state.base;
    prefs.set("base-v2", state.base);
    for (const option of byId("ablation-scope").options) {
      option.hidden = !experiment && ["teste", "desenvolvimento"].includes(option.value);
      if (option.value === "all") option.textContent = "Todos · " + data.casos.length + " casos";
    }
    byId("ablation-scope").value = "all";
    if (prefs.get("gabarito") === "1") {
      try {
        state.answers = await getJSON("/api/gabaritos?base=" + state.base);
        state.showAnswers = true;
      } catch { /* o botão continua disponível para tentar de novo */ }
    }
    renderCases();
    renderAblation();
    setView("matrix");
  } catch (error) {
    byId("dataset").value = previousBase;
    byId("matrix-status").textContent = error.message;
  } finally {
    state.drawing = false;
    renderMatrix();
  }
}

function selectResults(source) {
  state.source = source;
  state.results = source === "experimento" ? new Map(state.frozen) : new Map([...state.frozen, ...state.latest]);
  byId("experiment-strip").hidden = !state.experiment;
  byId("result-source").value = source;
  if (!state.experiment) return;
  const date = new Date(state.experiment.finalizado_em).toLocaleDateString("pt-BR", {timeZone: "America/Maceio"});
  byId("experiment-title").textContent = source === "experimento" ? "Rodada do relatório · " + date : "Análises mais recentes";
  byId("experiment-description").textContent = source === "experimento"
    ? state.frozen.size + " casos analisados · quatro agentes independentes · " + state.experiment.modelos.join(", ")
    : "Resultados da rodada com as reanálises do painel sobrepostas. O experimento original permanece preservado.";
}

byId("result-source").addEventListener("change", () => {
  selectResults(byId("result-source").value);
  renderMatrix();
  renderAblation();
  if (state.selected) loadCase(state.selected);
});

function syncTheme() {
  const dark = document.documentElement.dataset.theme === "dark";
  byId("theme-toggle").textContent = dark ? "Tema claro" : "Tema escuro";
  byId("theme-toggle").setAttribute("aria-pressed", String(dark));
}
byId("theme-toggle").addEventListener("click", () => {
  const dark = document.documentElement.dataset.theme !== "dark";
  if (dark) document.documentElement.dataset.theme = "dark";
  else delete document.documentElement.dataset.theme;
  try { localStorage.setItem("tema", dark ? "dark" : "light"); } catch {}
  syncTheme();
});
syncTheme();

byId("dataset").addEventListener("change", () => loadCatalog(byId("dataset").value));
byId("collect-sources").addEventListener("click", async () => {
  const id = state.selected;
  state.collecting = true;
  byId("collect-sources").disabled = true;
  byId("run").disabled = true;
  renderMatrix();
  byId("feedback").textContent = "Coletando os textos das fontes citadas…";
  try {
    const data = await getJSON("/api/casos/" + encodeURIComponent(id) + "/fontes", {
      method: "POST", headers: {"X-Checagem-Local": "1"}
    });
    state.results.delete(id);
    state.previews[id] = data.agentes;
    if (state.selected === id) renderCase(data);
  } catch (error) {
    byId("feedback").textContent = error.message;
  } finally {
    state.collecting = false;
    byId("collect-sources").disabled = false;
    byId("run").disabled = !state.api;
    renderMatrix();
    renderAblation();
  }
});
// A base na URL (?base=real) tem prioridade sobre a última escolha salva.
const requestedBase = new URLSearchParams(location.search).get("base") || prefs.get("base-v2");
loadCatalog(requestedBase === "real" ? "real" : "sintetica");
