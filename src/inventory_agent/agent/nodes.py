import re
from typing import Protocol

from ..automation.n8n import AutomationError
from ..inventory.api import StockAPIError
from ..inventory.catalog import (
    CatalogLookupError,
    filter_catalog,
    find_by_name,
    find_size_variant,
    grounded_term,
    requested_stock_filter,
    size_followup,
)
from ..inventory.models import Product, classify_stock
from .planner import Decision, PlannerError
from .responses import catalog_answer, product_answer, resolve_focus
from .state import AgentState


class Planner(Protocol):
    def plan(self, question: str) -> Decision: ...

    def explain_concept(self, question: str) -> str: ...


class StockReader(Protocol):
    def get_product(self, code: str) -> Product: ...

    def list_products(self) -> list[Product]: ...


class Publisher(Protocol):
    def publish(self, assessment: dict) -> dict: ...


class InventoryNodes:
    def __init__(
        self,
        planner: Planner,
        stock_api: StockReader,
        automation: Publisher | None = None,
    ) -> None:
        self.planner = planner
        self.stock_api = stock_api
        self.automation = automation

    def interpretar(self, state: AgentState) -> dict:
        stages = [*state["etapas"], "interpretar"]
        previous_code = state.get("codigo_anterior")
        alternate_size = size_followup(state["pergunta"])
        if alternate_size and previous_code:
            return {
                "decisao": Decision(acao="consultar", referencia=previous_code),
                "medida_variante": alternate_size,
                "etapas": stages,
            }
        if alternate_size:
            return {"decisao": Decision(acao="esclarecer"), "etapas": stages}
        try:
            decision = self.planner.plan(state["pergunta"])
            if decision.acao == "retomar":
                decision = (
                    Decision(acao="consultar", referencia=previous_code, foco=decision.foco)
                    if previous_code
                    else Decision(acao="esclarecer")
                )
            return {"decisao": decision, "etapas": stages}
        except PlannerError as exc:
            return {"erro": str(exc), "etapas": stages}

    def rota(self, state: AgentState) -> str:
        if "erro" in state:
            return "outro"
        action = state["decisao"].acao
        if action == "consultar":
            return "consultar"
        if action == "conceito":
            return "conceito"
        if action == "listar":
            return "listar"
        return "outro"

    def consultar(self, state: AgentState) -> dict:
        reference = state["decisao"].referencia or ""
        alternate_size = state.get("medida_variante")
        stages = [*state["etapas"], "consultar"]
        try:
            code_match = re.search(r"\bPRD-\d{3}\b", reference.upper())
            if alternate_size:
                catalog = self.stock_api.list_products()
                matches = find_size_variant(catalog, reference, alternate_size)
                product = self._select_match(matches, reference)
            elif code_match:
                product = self.stock_api.get_product(code_match.group())
            else:
                matches = find_by_name(self.stock_api.list_products(), reference)
                product = self._select_match(matches, reference)
            return {
                "produto": product,
                "situacao": classify_stock(product),
                "etapas": stages,
            }
        except (CatalogLookupError, StockAPIError) as exc:
            return {"erro": str(exc), "etapas": stages}

    @staticmethod
    def _select_match(matches: list[Product], reference: str) -> Product:
        if not matches:
            raise CatalogLookupError(
                f"Não encontrei “{reference}” no catálogo. Confira o nome ou tente pelo código."
            )
        if len(matches) > 1:
            options = "\n".join(f"• {p.nome} ({p.codigo})" for p in matches[:5])
            raise CatalogLookupError(
                f"Encontrei mais de um produto. Informe o código do que você quer consultar.\n"
                f"{options}"
            )
        return matches[0]

    def listar(self, state: AgentState) -> dict:
        stages = [*state["etapas"], "listar"]
        decision = state["decisao"]
        try:
            catalog = self.stock_api.list_products()
        except StockAPIError as exc:
            return {"resposta": str(exc), "etapas": stages}
        term = grounded_term(state["pergunta"], decision.referencia)
        stock_filter = requested_stock_filter(state["pergunta"])
        matches = filter_catalog(catalog, term, stock_filter)
        shown = matches[:8]
        return {
            "resposta": catalog_answer(shown, len(matches), term, stock_filter),
            "resultados": shown,
            "total_resultados": len(matches),
            "etapas": stages,
        }

    def responder_produto(self, state: AgentState) -> dict:
        if "erro" in state:
            answer = state["erro"]
        else:
            focus = resolve_focus(state["pergunta"], state["decisao"].foco)
            answer = product_answer(state["produto"], state["situacao"], focus)
        return {"resposta": answer, "etapas": [*state["etapas"], "responder_produto"]}

    def rota_publicacao(self, state: AgentState) -> str:
        return "publicar" if "produto" in state and self.automation is not None else "encerrar"

    def responder_conceito(self, state: AgentState) -> dict:
        try:
            answer = self.planner.explain_concept(state["pergunta"])
        except PlannerError as exc:
            answer = f"Não foi possível responder à pergunta conceitual: {exc}"
        return {"resposta": answer, "etapas": [*state["etapas"], "responder_conceito"]}

    def responder_sem_consulta(self, state: AgentState) -> dict:
        if "erro" in state:
            answer = f"Não foi possível interpretar a solicitação: {state['erro']}"
        elif state["decisao"].acao == "esclarecer":
            answer = "Qual produto você quer consultar? Pode me passar o nome ou o código."
        else:
            answer = "Eu ajudo com estoque de produtos. Posso conferir algum item para você?"
        return {"resposta": answer, "etapas": [*state["etapas"], "responder_sem_consulta"]}

    def publicar(self, state: AgentState) -> dict:
        product = state["produto"]
        payload = {
            "codigo": product.codigo,
            "nome": product.nome,
            "status": state["situacao"].value,
            "quantidade_atual": product.quantidade_atual,
            "estoque_minimo": product.estoque_minimo,
            "resposta": state["resposta"],
        }
        try:
            automation = self.automation.publish(payload)
        except AutomationError as exc:
            automation = {"entregue": False, "erro": str(exc)}
        return {
            "automacao": automation,
            "etapas": [*state["etapas"], "publicar"],
        }
