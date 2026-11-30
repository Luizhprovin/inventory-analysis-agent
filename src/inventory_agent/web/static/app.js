const form = document.querySelector("#question-form");
const input = document.querySelector("#question");
const send = document.querySelector("#send");
const reset = document.querySelector("#reset");
const transcript = document.querySelector("#transcript");
const messages = document.querySelector("#messages");
const welcome = document.querySelector("#welcome");
const pending = document.querySelector("#pending");
const details = document.querySelector("#details");
const inspector = document.querySelector("#details-panel");
const inspectorQuestion = document.querySelector("#inspector-question");
const detailsLink = document.querySelector("#details-link");
const historyList = document.querySelector("#history");
const emptyHistory = document.querySelector("#empty-history");
const shortcuts = document.querySelectorAll("[data-question]");
const turns = [];
const welcomeDetails = details.textContent.trim();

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
let selectedTurn = null;

function element(tag, text, className) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (className) item.className = className;
  return item;
}

function syncControls() {
  send.disabled = busy || !input.value.trim();
  reset.disabled = busy || (turns.length === 0 && !input.value);
  input.readOnly = busy;
  pending.hidden = !busy;
  for (const shortcut of shortcuts) shortcut.disabled = busy;
  for (const turn of turns) turn.button.disabled = busy;
}

function scrollToLatest() {
  transcript.scrollTop = transcript.scrollHeight;
}

function addMessage(turn, author, text, variant) {
  const message = element("article", undefined, `message ${variant}`);
  message.append(element("h3", author), element("p", text));
  turn.node.append(message);
}

function startTurn(question) {
  const node = element("div", undefined, "turn");
  const button = element("button", question, "history-button");
  button.type = "button";
  button.title = question;
  button.setAttribute("aria-controls", "details-panel");
  const turn = { question, node, button, result: null };
  button.addEventListener("click", () => {
    selectTurn(turn);
    turn.node.scrollIntoView({ block: "nearest" });
  });
  const item = document.createElement("li");
  item.append(button);
  historyList.prepend(item);
  emptyHistory.hidden = true;
  messages.append(node);
  turns.push(turn);
  addMessage(turn, "Você", question, "user");
  return turn;
}

function selectTurn(turn) {
  selectedTurn?.button.removeAttribute("aria-current");
  selectedTurn?.node.classList.remove("selected");
  selectedTurn = turn;
  turn.button.setAttribute("aria-current", "true");
  turn.node.classList.add("selected");
  inspectorQuestion.textContent = turn.question;
  inspectorQuestion.hidden = false;
  detailsLink.hidden = !turn.result;
  if (turn.result) showResult(turn.result);
  else showEmptyDetails(busy ? "Analisando a pergunta…" : "Consulta sem resultado disponível.");
  inspector.scrollTop = 0;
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
    element("p", `${product.codigo} · ${product.categoria}`, "product-meta"),
    metrics,
    stockComparison(product, result.situacao),
    element("p", "Dados da API de estoque", "source"),
  );
  return section;
}

function stockComparison(product, status) {
  const quantity = product.quantidade_atual;
  const minimum = product.estoque_minimo;
  const scale = Math.max(quantity, minimum, 1);
  const comparison = element("div", undefined, "stock-comparison");
  const label = minimum === quantity ? "No nível mínimo"
    : quantity > minimum ? `${quantity - minimum} ${product.unidade} acima do mínimo`
      : `${minimum - quantity} ${product.unidade} abaixo do mínimo`;
  const track = element("div", undefined, `stock-track ${status ?? ""}`);
  track.setAttribute("aria-hidden", "true");
  track.style.setProperty("--stock-fill", `${quantity / scale * 100}%`);
  track.style.setProperty("--stock-min", `${minimum / scale * 100}%`);
  comparison.append(track, element("p", label));
  return comparison;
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
    const button = element("button", undefined, "catalog-product");
    button.type = "button";
    button.setAttribute("aria-label", `Consultar ${product.nome} (${product.codigo})`);
    button.addEventListener("click", () => {
      if (busy) return;
      document.querySelector(".conversation").scrollIntoView({ block: "start" });
      ask(`Qual a situação do ${product.codigo}?`);
    });
    const heading = element("span", undefined, "catalog-heading");
    heading.append(element("strong", product.nome), element("span", "↗", "catalog-arrow"));
    heading.lastElementChild.setAttribute("aria-hidden", "true");
    button.append(
      heading,
      element("span", stockLabels[situacao], `tag ${situacao}`),
      element("span", `${product.codigo} · ${product.categoria}`, "catalog-line"),
      element("span", `${product.quantidade_atual} ${product.unidade} em estoque · Mínimo ${product.estoque_minimo}`, "catalog-line"),
    );
    row.append(button);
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
  const style = !automation.entregue ? "error"
    : automation.prioridade === "critica" ? "esgotado"
      : automation.prioridade === "alta" ? "baixo" : "ok";
  section.append(
    element("span", label, `tag ${style}`),
    element("p", automation.mensagem ?? automation.erro ?? "Sem mensagem do n8n."),
  );
  return section;
}

function showResult(result) {
  const section = element("details", undefined, "detail-section execution");
  const steps = element("ol", undefined, "steps");
  for (const step of result.etapas) steps.append(element("li", stepLabels[step] ?? step));
  section.append(element("summary", "Etapas executadas"), steps);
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
  const turn = startTurn(question);
  selectTurn(turn);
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
    turn.result = result;
    selectTurn(turn);
    addMessage(turn, "Agente", result.resposta, result.acao === "erro" ? "error" : "agent");
  } catch (error) {
    const message = error.name === "TimeoutError"
      ? "O agente demorou para responder. Tente novamente."
      : "Não foi possível obter a resposta. Confira se a interface local está em execução e tente de novo.";
    input.value = question;
    showEmptyDetails("Nenhum resultado disponível para esta tentativa.");
    addMessage(turn, "Agente", message, "error");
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
  selectedTurn = null;
  turns.length = 0;
  historyList.replaceChildren();
  emptyHistory.hidden = false;
  messages.replaceChildren();
  input.value = "";
  welcome.hidden = false;
  inspectorQuestion.hidden = true;
  detailsLink.hidden = true;
  showEmptyDetails(welcomeDetails);
  syncControls();
  input.focus();
});
syncControls();
