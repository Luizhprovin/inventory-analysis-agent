from contextlib import contextmanager

from fastapi.testclient import TestClient

from inventory_agent.agent.state import AgentResult
from inventory_agent.web.app import create_app


def test_consulta_web_encaminha_pergunta_e_retorna_etapas_do_agente():
    class ConceptAgent:
        def ask(
            self,
            question: str,
            *,
            previous_product_code: str | None = None,
            previous_catalog_term: str | None = None,
        ) -> AgentResult:
            assert question == "O que é estoque mínimo?"
            assert previous_product_code == "PRD-001"
            assert previous_catalog_term == "mouses"
            return AgentResult(
                pergunta=question,
                resposta="É o nível de referência para reposição.",
                acao="conceito",
                etapas=["interpretar", "responder_conceito"],
            )

    @contextmanager
    def open_test_agent():
        yield ConceptAgent()

    with TestClient(create_app(open_test_agent), base_url="http://localhost") as client:
        response = client.post(
            "/api/consultas",
            json={
                "pergunta": " O que é estoque mínimo? ",
                "codigo_anterior": "PRD-001",
                "termo_anterior": " mouses ",
            },
        )

    assert response.status_code == 200
    assert response.json()["acao"] == "conceito"
    assert response.json()["etapas"] == ["interpretar", "responder_conceito"]


def test_consulta_web_rejeita_pergunta_em_branco_antes_do_agente():
    @contextmanager
    def open_test_agent():
        yield object()

    with TestClient(create_app(open_test_agent), base_url="http://localhost") as client:
        response = client.post("/api/consultas", json={"pergunta": "  "})

    assert response.status_code == 422
