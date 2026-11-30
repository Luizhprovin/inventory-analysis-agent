import httpx

from inventory_agent.agent.graph import InventoryAgent
from inventory_agent.agent.planner import Decision
from inventory_agent.inventory.api import StockAPIClient

PRODUCT = {
    "codigo": "PRD-001",
    "nome": "Mouse sem fio",
    "categoria": "Periféricos",
    "quantidade_atual": 5,
    "estoque_minimo": 10,
    "unidade": "un",
}


class Planner:
    def __init__(self, decision: Decision) -> None:
        self.decision = decision

    def plan(self, _question: str) -> Decision:
        return self.decision

    def explain_concept(self, _question: str) -> str:
        return "Estoque mínimo é a quantidade de referência para indicar reposição."


class Automation:
    def __init__(self) -> None:
        self.payload: dict | None = None

    def publish(self, assessment: dict) -> dict:
        self.payload = assessment
        return {"entregue": True, "mensagem": "Alerta registrado."}


def test_produto_existente_com_estoque_baixo_e_automacao() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/produtos/PRD-001"
        return httpx.Response(200, json=PRODUCT)

    api = StockAPIClient(transport=httpx.MockTransport(respond))
    automation = Automation()
    agent = InventoryAgent(
        Planner(Decision(acao="consultar", referencia="PRD-001")), api, automation
    )

    result = agent.ask("Qual a situação do PRD-001?")

    assert result.situacao == "baixo"
    assert "5 unidades" in result.resposta
    assert "mínimo é 10" in result.resposta
    assert result.automacao == {"entregue": True, "mensagem": "Alerta registrado."}
    assert automation.payload is not None
    assert automation.payload["status"] == "baixo"
    assert automation.payload["resposta"] == result.resposta
    assert result.etapas == ["interpretar", "consultar", "responder_produto", "publicar"]


def test_continuacao_reconsulta_produto_e_prioriza_o_minimo() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/produtos/PRD-001"
        return httpx.Response(200, json={**PRODUCT, "estoque_minimo": 12})

    with StockAPIClient(transport=httpx.MockTransport(respond)) as api:
        agent = InventoryAgent(Planner(Decision(acao="retomar", foco="minimo")), api)
        result = agent.ask("E qual é o mínimo dele?", previous_product_code="PRD-001")

    assert result.produto is not None
    assert result.produto.estoque_minimo == 12
    assert result.resposta.startswith(
        "O estoque mínimo de Mouse sem fio (PRD-001) é de 12 unidades."
    )


def test_continuacao_sem_produto_anterior_pede_esclarecimento() -> None:
    def fail_if_called(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("Uma referência sem contexto não deve consultar a API.")

    with StockAPIClient(transport=httpx.MockTransport(fail_if_called)) as api:
        agent = InventoryAgent(Planner(Decision(acao="retomar", foco="minimo")), api)
        result = agent.ask("E qual é o mínimo dele?")

    assert result.acao == "esclarecer"
    assert result.produto is None


def test_produto_inexistente_nao_inventa_estoque_nem_aciona_n8n() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/produtos/PRD-999"
        return httpx.Response(404, json={"erro": "produto_nao_encontrado"})

    api = StockAPIClient(transport=httpx.MockTransport(respond))
    automation = Automation()
    agent = InventoryAgent(
        Planner(Decision(acao="consultar", referencia="PRD-999")), api, automation
    )

    result = agent.ask("Quanto há do PRD-999?")

    assert result.produto is None
    assert result.situacao is None
    assert "Produto não encontrado" in result.resposta
    assert automation.payload is None
    assert result.etapas == ["interpretar", "consultar", "responder_produto"]


def test_pergunta_conceitual_nao_consulta_api() -> None:
    def fail_if_called(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("A API não deveria receber esta pergunta.")

    api = StockAPIClient(transport=httpx.MockTransport(fail_if_called))
    agent = InventoryAgent(Planner(Decision(acao="conceito")), api)

    result = agent.ask("O que significa estoque mínimo?")

    assert "quantidade de referência" in result.resposta
    assert result.etapas == ["interpretar", "responder_conceito"]


def test_busca_por_nome_com_multiplas_correspondencias_pede_codigo() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/produtos"
        second = {**PRODUCT, "codigo": "PRD-002", "nome": "Mouse com fio"}
        return httpx.Response(200, json={"total": 2, "produtos": [PRODUCT, second]})

    api = StockAPIClient(transport=httpx.MockTransport(respond))
    agent = InventoryAgent(Planner(Decision(acao="consultar", referencia="mouse")), api)

    result = agent.ask("Como estão os mouses?")

    assert "PRD-001" in result.resposta and "PRD-002" in result.resposta
    assert "Informe o código" in result.resposta
    assert result.produto is None


def test_codigo_extraido_de_referencia_composta() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/produtos/PRD-001"
        return httpx.Response(200, json=PRODUCT)

    api = StockAPIClient(transport=httpx.MockTransport(respond))
    agent = InventoryAgent(Planner(Decision(acao="consultar", referencia="produto PRD-001")), api)

    result = agent.ask("Tem o produto PRD-001?")

    assert result.produto is not None
    assert result.produto.codigo == "PRD-001"


def test_variante_exige_mesma_familia_e_medida_do_catalogo() -> None:
    monitor = {**PRODUCT, "nome": "Monitor 24 polegadas", "categoria": "Monitores"}
    other = {**PRODUCT, "codigo": "PRD-002", "nome": "TV 50 polegadas", "categoria": "Monitores"}
    larger = {**monitor, "codigo": "PRD-003", "nome": "Monitor 32 polegadas 4K"}

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/produtos"
        return httpx.Response(200, json={"total": 3, "produtos": [monitor, other, larger]})

    with StockAPIClient(transport=httpx.MockTransport(respond)) as api:
        agent = InventoryAgent(Planner(Decision(acao="retomar")), api)
        missing = agent.ask("e de 50 pol?", previous_product_code="PRD-001")
        result = agent.ask('e de 32"?', previous_product_code="PRD-001")

    assert missing.acao == "variacao"
    assert missing.produto is None
    assert "50 polegadas" in missing.resposta
    assert result.produto is not None
    assert result.produto.codigo == "PRD-003"


def test_lista_mantem_familia_para_variantes_ausentes_e_esgotadas() -> None:
    monitor = {**PRODUCT, "nome": "Monitor 24 polegadas", "categoria": "Monitores"}
    sold_out = {
        **monitor,
        "nome": "Monitor 32 polegadas",
        "codigo": "PRD-002",
        "quantidade_atual": 0,
    }

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/produtos"
        return httpx.Response(200, json={"total": 2, "produtos": [monitor, sold_out]})

    with StockAPIClient(transport=httpx.MockTransport(respond)) as api:
        agent = InventoryAgent(
            Planner(Decision(acao="listar", referencia="tipos de monitores")), api
        )
        listing = agent.ask("Quais tipos de monitores existem?")
        absent = agent.ask("tem de 50 polegas?", previous_catalog_term=listing.termo_catalogo)
        empty = agent.ask("tem de 32 poelgadas?", previous_catalog_term=listing.termo_catalogo)

    assert listing.total_resultados == 2
    assert absent.acao == "variacao" and absent.produto is None
    assert "50 polegadas" in absent.resposta and "Monitor 24 polegadas" in absent.resposta
    assert empty.produto is not None and empty.produto.codigo == "PRD-002"
    assert empty.situacao == "esgotado"


def test_busca_tolera_erro_no_nome_sem_confundir_outro_produto_da_familia() -> None:
    alcohol = {
        **PRODUCT,
        "codigo": "PRD-011",
        "nome": "Álcool isopropílico",
        "categoria": "Limpeza",
        "unidade": "L",
    }

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/produtos"
        return httpx.Response(200, json={"total": 1, "produtos": [alcohol]})

    with StockAPIClient(transport=httpx.MockTransport(respond)) as api:
        agent = InventoryAgent(Planner(Decision(acao="esclarecer")), api)
        typo = agent.ask("E alcool isopropiplico?", previous_product_code="PRD-003")
        absent = agent.ask("E alcool comum?", previous_product_code="PRD-011")

    assert typo.produto is not None and typo.produto.codigo == "PRD-011"
    assert absent.produto is None and absent.situacao is None
    assert "Não encontrei “alcool comum”" in absent.resposta
    assert "Outro item cadastrado" in absent.resposta and "Álcool isopropílico" in absent.resposta


def test_pergunta_invertida_por_tipos_lista_os_produtos_da_familia() -> None:
    pen = {**PRODUCT, "codigo": "PRD-006", "nome": "Caneta esferográfica azul"}

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/produtos"
        return httpx.Response(200, json={"total": 2, "produtos": [PRODUCT, pen]})

    with StockAPIClient(transport=httpx.MockTransport(respond)) as api:
        agent = InventoryAgent(Planner(Decision(acao="esclarecer")), api)
        result = agent.ask("Caneta tem de quais tipos?")

    assert result.acao == "listar" and result.termo_catalogo == "caneta"
    assert [entry.produto.codigo for entry in result.resultados] == ["PRD-006"]


def test_variante_de_conexao_preserva_a_diferenca_entre_com_e_sem_fio() -> None:
    wired = {**PRODUCT, "codigo": "PRD-002", "nome": "Mouse com fio"}

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/produtos"
        return httpx.Response(200, json={"total": 2, "produtos": [PRODUCT, wired]})

    with StockAPIClient(transport=httpx.MockTransport(respond)) as api:
        agent = InventoryAgent(Planner(Decision(acao="variacao", referencia="fio")), api)
        result = agent.ask("Tem com fio?", previous_product_code="PRD-001")

    assert result.produto is not None and result.produto.codigo == "PRD-002"


def test_lista_filtra_categoria_e_situacao_sem_acionar_automacao() -> None:
    low = {**PRODUCT, "categoria": "Papelaria"}
    sold_out = {**low, "codigo": "PRD-002", "quantidade_atual": 0}
    other_category = {**PRODUCT, "codigo": "PRD-003"}

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/produtos"
        return httpx.Response(200, json={"total": 3, "produtos": [low, sold_out, other_category]})

    automation = Automation()
    decision = Decision(acao="listar", referencia="papelaria")
    with StockAPIClient(transport=httpx.MockTransport(respond)) as api:
        agent = InventoryAgent(Planner(decision), api, automation)
        result = agent.ask("Quais itens de papelaria estão com estoque baixo?")
        all_low = agent.ask("Quais produtos estão com estoque baixo?")

    assert result.acao == "listar"
    assert result.total_resultados == 1
    assert [entry.produto.codigo for entry in result.resultados] == ["PRD-001"]
    assert [entry.produto.codigo for entry in all_low.resultados] == ["PRD-001", "PRD-003"]
    assert all(entry.situacao == "baixo" for entry in all_low.resultados)
    assert automation.payload is None
