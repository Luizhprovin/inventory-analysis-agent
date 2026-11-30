import json

import httpx
import pytest

from inventory_agent.agent.planner import OllamaPlanner, PlannerError


def test_planejador_valida_decisao_estruturada() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert request.url.path == "/api/chat"
        assert payload["format"]["properties"]["acao"]["enum"] == [
            "consultar",
            "listar",
            "retomar",
            "variacao",
            "conceito",
            "esclarecer",
            "fora_escopo",
        ]
        assert payload["stream"] is False
        return httpx.Response(
            200,
            json={"message": {"content": '{"acao":"consultar","referencia":"PRD-001"}'}},
        )

    with OllamaPlanner(transport=httpx.MockTransport(respond)) as planner:
        decision = planner.plan("Qual a situação do PRD-001?")

    assert decision.acao == "consultar"
    assert decision.referencia == "PRD-001"


def test_planejador_recusa_resposta_fora_do_esquema() -> None:
    transport = httpx.MockTransport(
        lambda _request: httpx.Response(200, json={"message": {"content": '{"acao":"consultar"}'}})
    )
    with OllamaPlanner(transport=transport) as planner:
        with pytest.raises(PlannerError, match="resposta inválida"):
            planner.plan("Qual a situação do produto?")


def test_referencia_extra_em_pergunta_conceitual_nao_invalida_decisao() -> None:
    transport = httpx.MockTransport(
        lambda _request: httpx.Response(
            200,
            json={"message": {"content": '{"acao":"conceito","referencia":"estoque mínimo"}'}},
        )
    )
    with OllamaPlanner(transport=transport) as planner:
        decision = planner.plan("O que é estoque mínimo?")

    assert decision.acao == "conceito"
    assert decision.referencia is None
