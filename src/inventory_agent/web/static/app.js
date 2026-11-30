const form = document.querySelector("#question-form");
const input = document.querySelector("#question");
const send = document.querySelector("#send");
const reset = document.querySelector("#reset");
const transcript = document.querySelector("#transcript");
const messages = document.querySelector("#messages");
const welcome = document.querySelector("#welcome");
const pending = document.querySelector("#pending");
const details = document.querySelector("#details");
const shortcuts = document.querySelectorAll("[data-question]");

const stockLabels = {
  disponivel: "Disponível",
  baixo: "Estoque baixo",
  esgotado: "Esgotado",
};
const stepLabels = {
  interpretar: "Interpretou a pergunta",
  consultar: "Consultou a API de estoque",
  listar: "Consultou e filtrou o catálogo",
  responder_produto: "Preparou a resposta da consulta",
  responder_conceito: "Respondeu à pergunta conceitual",
  responder_sem_consulta: "Respondeu sem consultar a API",
  publicar: "Executou a integração com o n8n",
};
const priorities = { alta: "Prioridade alta", critica: "Prioridade crítica" };
let busy = false;
let previousProductCode = null;
let previousCatalogTerm = null;

function element(tag, text, className) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (className) item.className = className;
  return item;
}

function syncControls() {
  send.disabled = busy || !input.value.trim();
  reset.disabled = busy || messages.childElementCount === 0;
  input.readOnly = busy;
  pending.hidden = !busy;
  for (const shortcut of shortcuts) shortcut.disabled = busy;
}

function scrollToLatest() {
  transcript.scrollTop = transcript.scrollHeight;
}

function addMessage(author, text, variant) {
  const message = element("article", undefined, `message ${variant}`);
  message.append(element("h3", author), element("p", text));
  messages.append(message);
}

function detailSection(title) {
  const section = element("section", undefined, "detail-section");
  section.append(element("h3", title));
  return section;
}

function metric(label, value) {
  const block = document.createElement("div");
  block.append(element("dt", label), element("dd", value));
  return block;
}

function productDetails(result) {
  const section = detailSection("Produto");
  const product = result.produto;
  if (!product) {
    const consulted = result.acao === "consultar" || result.acao === "variacao";
    const message = consulted ? "Nenhum produto retornado." : "Sem consulta de produto.";
    section.append(element("p", message));
    return section;
  }

  const status = stockLabels[result.situacao];
  if (status) section.append(element("span", status, `tag ${result.situacao}`));
  const metrics = element("dl", undefined, "metric-grid");
  metrics.append(
    metric("Em estoque", `${product.quantidade_atual} ${product.unidade}`),
    metric("Mínimo", `${product.estoque_minimo} ${product.unidade}`),
  );
  section.append(
    element("p", product.nome, "product-name"),
    element("p", `${product.codigo} · ${product.categoria}`),
    metrics,
    element("p", "Fonte: API de estoque do professor"),
  );
  return section;
}

function catalogDetails(result) {
  const section = detailSection("Resultados do catálogo");
  if (result.total_resultados == null) {
    section.append(element("p", "Nenhum dado disponível para esta consulta."));
    return section;
  }

  const total = result.total_resultados;
  const shown = result.resultados.length;
  const count = total === shown ? `${total} ${total === 1 ? "resultado" : "resultados"}` : `${shown} de ${total} resultados`;
  section.append(element("p", count));
  if (shown === 0) return section;

  const list = element("ul", undefined, "catalog-results");
  for (const { produto: product, situacao } of result.resultados) {
    const row = document.createElement("li");
    row.append(
      element("span", stockLabels[situacao], `tag ${situacao}`),
      element("strong", product.nome),
      element("p", `${product.codigo} · ${product.categoria}`),
      element("p", `${product.quantidade_atual} ${product.unidade} em estoque · Mínimo ${product.estoque_minimo}`),
    );
    list.append(row);
  }
  section.append(list);
  return section;
}

function automationDetails(automation) {
  const section = detailSection("Automação n8n");
  if (!automation) {
    section.append(element("p", "Sem execução para esta pergunta."));
    return section;
  }
  const label = automation.entregue ? priorities[automation.prioridade] ?? "Sem alerta" : "Falha no envio";
  section.append(
    element("span", label, automation.entregue ? "tag ok" : "tag error"),
    element("p", automation.mensagem ?? automation.erro ?? "Sem mensagem do n8n."),
  );
  return section;
}

function showResult(result) {
  const section = detailSection("Etapas executadas");
  const steps = element("ol", undefined, "steps");
  for (const step of result.etapas) steps.append(element("li", stepLabels[step] ?? step));
  section.append(steps);
  const inventory = result.acao === "listar" ? catalogDetails(result) : productDetails(result);
  details.replaceChildren(inventory, automationDetails(result.automacao), section);
}

function showEmptyDetails(text) {
  details.replaceChildren(element("p", text, "empty-details"));
}

async function ask(rawQuestion) {
  const question = rawQuestion.trim();
  if (busy || !question || question.length > input.maxLength) return;

  busy = true;
  welcome.hidden = true;
  input.value = "";
  addMessage("Você", question, "user");
  showEmptyDetails("Analisando a pergunta…");
  syncControls();
  scrollToLatest();

  try {
    const response = await fetch("/api/consultas", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        pergunta: question,
        codigo_anterior: previousProductCode,
        termo_anterior: previousCatalogTerm,
      }),
      signal: AbortSignal.timeout(255_000),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const result = await response.json();
    if (result.produto) {
      previousProductCode = result.produto.codigo;
      previousCatalogTerm = null;
    } else if (result.acao === "listar") {
      previousCatalogTerm = result.termo_catalogo ?? null;
      previousProductCode = result.total_resultados === 1 ? result.resultados[0].produto.codigo : null;
    } else if (result.acao === "consultar") {
      previousProductCode = null;
      previousCatalogTerm = null;
    }
    showResult(result);
    addMessage("Agente", result.resposta, result.acao === "erro" ? "error" : "agent");
  } catch (error) {
    const message = error.name === "TimeoutError"
      ? "O agente demorou para responder. Tente novamente."
      : "Não foi possível obter a resposta. Confira se a interface local está em execução e tente de novo.";
    input.value = question;
    showEmptyDetails("Nenhum resultado disponível para esta tentativa.");
    addMessage("Agente", message, "error");
  } finally {
    busy = false;
    syncControls();
    scrollToLatest();
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  ask(input.value);
});
input.addEventListener("input", syncControls);
input.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
  event.preventDefault();
  form.requestSubmit();
});
for (const shortcut of shortcuts) {
  shortcut.addEventListener("click", () => ask(shortcut.dataset.question));
}
reset.addEventListener("click", () => {
  previousProductCode = null;
  previousCatalogTerm = null;
  messages.replaceChildren();
  input.value = "";
  welcome.hidden = false;
  showEmptyDetails("Os dados da próxima consulta aparecerão aqui.");
  syncControls();
  input.focus();
});
syncControls();
