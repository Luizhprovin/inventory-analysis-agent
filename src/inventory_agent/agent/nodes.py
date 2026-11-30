import re
import unicodedata
from typing import Protocol

from ..automation.n8n import AutomationError
from ..inventory.api import StockAPIError
from ..inventory.models import InventoryStatus, Product, classify_stock
from .planner import Decision, PlannerError
from .state import AgentState


class Planner(Protocol):
    def plan(self, question: str) -> Decision: ...

    def explain_concept(self, question: str) -> str: ...


class StockReader(Protocol):
    def get_product(self, code: str) -> Product: ...

    def list_products(self) -> list[Product]: ...


class Publisher(Protocol):
    def publish(self, assessment: dict) -> dict: ...


def _normalizar(texto: str) -> str:
    sem_acentos = "".join(
        char
        for char in unicodedata.normalize("NFKD", texto.casefold())
        if not unicodedata.combining(char)
    )
    return " ".join(re.findall(r"[a-z0-9]+", sem_acentos))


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
        try:
            decision = self.planner.plan(state["pergunta"])
            return {"decisao": decision, "etapas": [*state["etapas"], "interpretar"]}
        except PlannerError as exc:
            return {"erro": str(exc), "etapas": [*state["etapas"], "interpretar"]}

    def rota(self, state: AgentState) -> str:
        if "erro" in state:
            return "outro"
        action = state["decisao"].acao
        if action == "consultar":
            return "consultar"
        if action == "conceito":
            return "conceito"
        return "outro"

    def consultar(self, state: AgentState) -> dict:
        reference = state["decisao"].referencia or ""
        try:
            code_match = re.search(r"\bPRD-\d{3}\b", reference.upper())
            if code_match:
                product = self.stock_api.get_product(code_match.group())
            else:
                products = self.stock_api.list_products()
                normalized = _normalizar(reference)
                exact = [p for p in products if _normalizar(p.nome) == normalized]
                matches = exact or [
                    p for p in products if normalized and normalized in _normalizar(p.nome)
                ]
                if len(matches) == 0:
                    return {
                        "erro": f"Nenhum produto corresponde a '{reference}'.",
                        "etapas": [*state["etapas"], "consultar"],
                    }
                if len(matches) > 1:
                    options = ", ".join(f"{p.codigo} ({p.nome})" for p in matches[:5])
                    return {
                        "erro": f"Há mais de um produto possível: {options}. Informe o código.",
                        "etapas": [*state["etapas"], "consultar"],
                    }
                product = matches[0]
            return {
                "produto": product,
                "situacao": classify_stock(product),
                "etapas": [*state["etapas"], "consultar"],
            }
        except StockAPIError as exc:
            return {"erro": str(exc), "etapas": [*state["etapas"], "consultar"]}

    def responder_produto(self, state: AgentState) -> dict:
        if "erro" in state:
            answer = f"Não foi possível concluir a consulta: {state['erro']}"
        else:
            product = state["produto"]
            status = state["situacao"]
            quantity = product.quantidade_atual
            minimum = product.estoque_minimo
            if status == InventoryStatus.ESGOTADO:
                explanation = "Não há unidades disponíveis."
            elif quantity == minimum:
                explanation = "A quantidade está exatamente no estoque mínimo."
            elif status == InventoryStatus.BAIXO:
                explanation = f"Faltam {minimum - quantity} para atingir o estoque mínimo."
            else:
                explanation = f"Há {quantity - minimum} acima do estoque mínimo."
            answer = (
                f"{product.nome} ({product.codigo}): {quantity} {product.unidade} em estoque; "
                f"mínimo {minimum}. Situação: {status.value}. {explanation} "
                "Fonte: API de estoque consultada nesta solicitação."
            )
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
            answer = "Informe o código, como PRD-001, ou o nome do produto que deseja consultar."
        else:
            answer = (
                "Posso consultar a disponibilidade e a situação de produtos e explicar "
                "conceitos de estoque. Cadastro e alterações exigem outro processo."
            )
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
