import re
from typing import Protocol

from ..automation.n8n import AutomationError
from ..inventory.api import StockAPIError
from ..inventory.catalog import (
    CatalogLookupError,
    catalog_request,
    explicit_item_reference,
    filter_catalog,
    find_by_name,
    grounded_variant,
    matches_variant,
    related_family,
    requested_size,
    size_followup,
    types_reference,
    variant_scope,
    without_size,
)
from ..inventory.models import Product, classify_stock
from .planner import Decision, PlannerError
from .responses import (
    catalog_answer,
    missing_item_answer,
    missing_variant_answer,
    product_answer,
    resolve_focus,
)
from .state import AgentState

CATALOG_RESULT_LIMIT = 20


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
        question = state["pergunta"]
        previous_code = state.get("codigo_anterior")
        has_context = bool(previous_code or state.get("termo_anterior"))
        alternate_size = size_followup(question)
        if alternate_size:
            decision = (
                Decision(acao="variacao", referencia=alternate_size)
                if has_context
                else Decision(acao="esclarecer")
            )
            return {"decisao": decision, "etapas": stages}
        try:
            decision = self.planner.plan(question)
            family = types_reference(question)
            item = explicit_item_reference(question)
            if decision.acao in {"consultar", "retomar", "variacao", "esclarecer"} and (
                catalog_request(question, None, None).filter_only
            ):
                decision = Decision(acao="listar")
            elif family and decision.acao != "fora_escopo":
                decision = Decision(acao="listar", referencia=family)
            elif item and decision.acao in {"esclarecer", "retomar"}:
                decision = Decision(acao="consultar", referencia=item, foco=decision.foco)
            elif decision.acao == "retomar":
                decision = (
                    Decision(acao="consultar", referencia=previous_code, foco=decision.foco)
                    if previous_code
                    else Decision(acao="esclarecer")
                )
            if decision.acao == "variacao":
                characteristic = grounded_variant(question, decision.referencia)
                decision = (
                    Decision(acao="variacao", referencia=characteristic)
                    if characteristic and has_context
                    else Decision(acao="esclarecer")
                )
            return {"decisao": decision, "etapas": stages}
        except PlannerError as exc:
            return {"erro": str(exc), "etapas": stages}

    def rota(self, state: AgentState) -> str:
        if "erro" in state:
            return "outro"
        action = state["decisao"].acao
        if action in {"consultar", "variacao"}:
            return "consultar"
        if action == "conceito":
            return "conceito"
        if action == "listar":
            return "listar"
        return "outro"

    def consultar(self, state: AgentState) -> dict:
        reference = state["decisao"].referencia or ""
        stages = [*state["etapas"], "consultar"]
        try:
            product = self._find_product(state, reference)
            return {
                "produto": product,
                "situacao": classify_stock(product),
                "etapas": stages,
            }
        except (CatalogLookupError, StockAPIError) as exc:
            return {"erro": str(exc), "etapas": stages}

    def _find_product(self, state: AgentState, reference: str) -> Product:
        is_variant = state["decisao"].acao == "variacao"
        code_match = re.search(r"\bPRD-\d{3}\b", reference.upper())
        if code_match and not is_variant:
            return self.stock_api.get_product(code_match.group())

        question = state["pergunta"]
        catalog = self.stock_api.list_products()
        explicit = explicit_item_reference(question)
        if explicit and related_family(catalog, explicit):
            return self._find_named_product(catalog, explicit, requested_size(question))

        if is_variant:
            term = state.get("termo_anterior")
            code = state.get("codigo_anterior") if not term else None
            family, options = variant_scope(catalog, code, term)
            matches = [product for product in options if matches_variant(product, reference)]
            if not matches:
                raise CatalogLookupError(missing_variant_answer(family, reference, options))
            return self._select_match(matches, reference)

        return self._find_named_product(catalog, reference, requested_size(question))

    def _find_named_product(
        self, catalog: list[Product], reference: str, size: str | None
    ) -> Product:
        matches = find_by_name(catalog, reference, size=size)
        if not matches and size:
            family = without_size(reference)
            options = find_by_name(catalog, family) if family else []
            if options:
                raise CatalogLookupError(missing_variant_answer(family, size, options))
        if not matches:
            raise CatalogLookupError(
                missing_item_answer(reference, related_family(catalog, reference))
            )
        return self._select_match(matches, reference)

    @staticmethod
    def _select_match(matches: list[Product], reference: str) -> Product:
        if not matches:
            raise CatalogLookupError(
                f"“{reference}” não apareceu no catálogo atual. Posso conferir pelo código também."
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
        request = catalog_request(
            state["pergunta"], decision.referencia, state.get("termo_anterior")
        )
        try:
            catalog = self.stock_api.list_products()
        except StockAPIError as exc:
            return {"resposta": str(exc), "termo_catalogo": request.term, "etapas": stages}
        matches = filter_catalog(catalog, request.term, request.stock_filter)
        shown = matches[:CATALOG_RESULT_LIMIT]
        return {
            "resposta": catalog_answer(shown, len(matches), request.term, request.stock_filter),
            "resultados": shown,
            "total_resultados": len(matches),
            "termo_catalogo": request.term,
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
