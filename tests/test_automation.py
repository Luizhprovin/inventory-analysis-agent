import json

import httpx
import pytest

from inventory_agent.automation.n8n import AutomationClient, AutomationError

WEBHOOK_URL = "http://127.0.0.1:5678/webhook/inventory-alert"


@pytest.fixture
def assessment() -> dict:
    return {
        "codigo": "PRD-001",
        "nome": "Mouse sem fio",
        "status": "baixo",
        "quantidade_atual": 3,
        "estoque_minimo": 5,
        "resposta": "Há 3 unidades disponíveis; o estoque está baixo.",
    }


def test_publish_transmits_analysis_and_returns_alert(assessment: dict) -> None:
    received = []

    def handle(request: httpx.Request) -> httpx.Response:
        received.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "codigo": "PRD-001",
                "status": "baixo",
                "alerta": True,
                "prioridade": "alta",
                "mensagem": "Estoque baixo: Mouse sem fio tem 3 unidades.",
                "resposta_agente": assessment["resposta"],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as http_client:
        result = AutomationClient(WEBHOOK_URL, client=http_client).publish(assessment)

    assert received == [assessment]
    assert result["entregue"] is True
    assert result["alerta"] is True
    assert result["prioridade"] == "alta"
    assert result["resposta_agente"] == assessment["resposta"]


def test_unavailable_webhook_does_not_crash_agent(assessment: dict) -> None:
    def unavailable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with httpx.Client(transport=httpx.MockTransport(unavailable)) as http_client:
        result = AutomationClient(WEBHOOK_URL, client=http_client).publish(assessment)

    assert result == {
        "entregue": False,
        "codigo": "PRD-001",
        "status": "baixo",
        "erro": "n8n_indisponivel",
        "mensagem": "Não foi possível conectar ao n8n.",
    }


def test_rejects_incomplete_analysis_before_http_request(assessment: dict) -> None:
    invalid = {**assessment, "quantidade_atual": -1}

    with pytest.raises(AutomationError, match="incompleta ou inválida"):
        AutomationClient(WEBHOOK_URL).publish(invalid)


def test_rejects_mismatched_webhook_response(assessment: dict) -> None:
    def mismatched(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "codigo": "PRD-001",
                "status": "baixo",
                "alerta": False,
                "prioridade": "nenhuma",
                "mensagem": "Sem alerta.",
                "resposta_agente": assessment["resposta"],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(mismatched)) as http_client:
        result = AutomationClient(WEBHOOK_URL, client=http_client).publish(assessment)

    assert result["entregue"] is False
    assert result["erro"] == "resposta_invalida"
