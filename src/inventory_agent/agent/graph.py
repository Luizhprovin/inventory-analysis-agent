from langgraph.graph import END, START, StateGraph

from .nodes import InventoryNodes, Planner, Publisher, StockReader
from .state import AgentResult, AgentState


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
        graph.add_edge("responder_conceito", END)
        graph.add_edge("responder_sem_consulta", END)
        self.graph = graph.compile()

    def ask(self, question: str) -> AgentResult:
        question = question.strip()
        if not 1 <= len(question) <= 1000:
            raise ValueError("A pergunta deve conter de 1 a 1000 caracteres.")
        state = self.graph.invoke({"pergunta": question, "etapas": []})
        decision = state.get("decisao")
        return AgentResult(
            pergunta=question,
            resposta=state["resposta"],
            acao=decision.acao if decision else "erro",
            produto=state.get("produto"),
            situacao=state.get("situacao"),
            automacao=state.get("automacao"),
            etapas=state.get("etapas", []),
        )
