from langgraph.graph import END, START, StateGraph

from ..inventory.api import CODIGO_PRODUTO
from .nodes import InventoryNodes, Planner, Publisher, StockReader
from .state import AgentResult, AgentState, CatalogEntry


class InventoryAgent:
    def __init__(
        self,
        planner: Planner,
        stock_api: StockReader,
        automation: Publisher | None = None,
    ) -> None:
        nodes = InventoryNodes(planner, stock_api, automation)
        graph = StateGraph(AgentState)
        graph.add_node("interpretar", nodes.interpretar)
        graph.add_node("consultar", nodes.consultar)
        graph.add_node("listar", nodes.listar)
        graph.add_node("responder_produto", nodes.responder_produto)
        graph.add_node("responder_conceito", nodes.responder_conceito)
        graph.add_node("responder_sem_consulta", nodes.responder_sem_consulta)
        graph.add_node("publicar", nodes.publicar)
        graph.add_edge(START, "interpretar")
        graph.add_conditional_edges(
            "interpretar",
            nodes.rota,
            {
                "consultar": "consultar",
                "listar": "listar",
                "conceito": "responder_conceito",
                "outro": "responder_sem_consulta",
            },
        )
        graph.add_edge("consultar", "responder_produto")
        graph.add_conditional_edges(
            "responder_produto",
            nodes.rota_publicacao,
            {"publicar": "publicar", "encerrar": END},
        )
        graph.add_edge("publicar", END)
        graph.add_edge("listar", END)
        graph.add_edge("responder_conceito", END)
        graph.add_edge("responder_sem_consulta", END)
        self.graph = graph.compile()

    def ask(
        self,
        question: str,
        *,
        previous_product_code: str | None = None,
        previous_catalog_term: str | None = None,
    ) -> AgentResult:
        question = question.strip()
        if not 1 <= len(question) <= 1000:
            raise ValueError("A pergunta deve conter de 1 a 1000 caracteres.")
        initial: AgentState = {"pergunta": question, "etapas": []}
        if previous_product_code:
            if not CODIGO_PRODUTO.fullmatch(previous_product_code):
                raise ValueError("O código anterior precisa seguir o formato PRD-001.")
            initial["codigo_anterior"] = previous_product_code
        if previous_catalog_term:
            initial["termo_anterior"] = previous_catalog_term
        state = self.graph.invoke(initial)
        decision = state.get("decisao")
        action = decision.acao if decision else "erro"
        return AgentResult(
            pergunta=question,
            resposta=state["resposta"],
            acao=action,
            produto=state.get("produto"),
            situacao=state.get("situacao"),
            automacao=state.get("automacao"),
            resultados=[
                CatalogEntry(produto=product, situacao=product.situacao)
                for product in state.get("resultados", [])
            ],
            total_resultados=state.get("total_resultados"),
            termo_catalogo=state.get("termo_catalogo"),
            etapas=state.get("etapas", []),
        )
