import pytest

from inventory_agent.agent.graph import InventoryAgent
from inventory_agent.agent.planner import Decision
from inventory_agent.inventory.models import Product


def product(code, name, category, quantity, minimum=5):
    return Product(
        codigo=code,
        nome=name,
        categoria=category,
        quantidade_atual=quantity,
        estoque_minimo=minimum,
        unidade="un",
    )


class Catalog:
    products = [
        product("PRD-001", "Caneta azul", "Papelaria", 8),
        product("PRD-002", "Lápis", "Papelaria", 5),
        product("PRD-003", "Álcool isopropílico", "Limpeza", 4),
        product("PRD-004", "Álcool comum", "Limpeza", 0),
        product("PRD-005", "Mouse com fio", "Periféricos", 0),
    ]

    def list_products(self):
        return self.products


class Planner:
    def __init__(self, decision):
        self.decision = decision

    def plan(self, question):
        return self.decision


@pytest.mark.parametrize(
    ("question", "codes"),
    [
        ("Quais não estão com estoque baixo?", ["PRD-001", "PRD-004", "PRD-005"]),
        ("Quais não estão abaixo do mínimo?", ["PRD-001", "PRD-002"]),
        ("Quais não estão acima do mínimo?", ["PRD-002", "PRD-003", "PRD-004", "PRD-005"]),
        ("Quais não estão esgotados?", ["PRD-001", "PRD-002", "PRD-003"]),
        ("Quais não estão com estoque baixo nem esgotados?", ["PRD-001"]),
        (
            "Quais estão com estoque baixo ou esgotados?",
            ["PRD-002", "PRD-003", "PRD-004", "PRD-005"],
        ),
        ("Quais estão em estoque e abaixo do mínimo?", ["PRD-003"]),
    ],
)
def test_filtro_respeita_negacao_e_limite_do_minimo(question, codes):
    agent = InventoryAgent(Planner(Decision(acao="listar")), Catalog())
    result = agent.ask(question)
    assert [entry.produto.codigo for entry in result.resultados] == codes


def test_refina_lista_vazia_troca_categoria_e_volta_ao_catalogo():
    planner = Planner(Decision(acao="listar", referencia="papelaria"))
    agent = InventoryAgent(planner, Catalog())
    first = agent.ask("Quais itens de papelaria temos?")
    planner.decision = Decision(acao="retomar")
    empty = agent.ask("E quais estão esgotados?", previous_catalog_term=first.termo_catalogo)
    assert empty.termo_catalogo == "papelaria" and empty.total_resultados == 0
    followup = agent.ask("E os disponíveis?", previous_catalog_term=empty.termo_catalogo)
    assert [entry.produto.codigo for entry in followup.resultados] == ["PRD-001", "PRD-002"]

    planner.decision = Decision(acao="listar", referencia="limpeza")
    changed = agent.ask("E os esgotados de limpeza?", previous_catalog_term=followup.termo_catalogo)
    assert changed.termo_catalogo == "limpeza"
    assert [entry.produto.codigo for entry in changed.resultados] == ["PRD-004"]
    global_list = agent.ask(
        "E em todo o catálogo, quais estão esgotados?", previous_catalog_term=changed.termo_catalogo
    )
    assert global_list.termo_catalogo is None
    assert [entry.produto.codigo for entry in global_list.resultados] == ["PRD-004", "PRD-005"]


def test_listagem_preserva_termo_digitado_ao_refinar():
    agent = InventoryAgent(
        Planner(Decision(acao="listar", referencia="álcool isopropílico")), Catalog()
    )
    typo = agent.ask("Liste os itens de alcool isopropiplico")
    assert [entry.produto.codigo for entry in typo.resultados] == ["PRD-003"]
    assert typo.termo_catalogo == "alcool isopropiplico"
    empty = agent.ask("E quais estão esgotados?", previous_catalog_term=typo.termo_catalogo)
    assert empty.termo_catalogo == typo.termo_catalogo and empty.total_resultados == 0


def test_filtro_de_estoque_nao_troca_nome_exato_por_um_parecido():
    exact = product("PRD-006", "Caderno", "Papelaria", 3)
    near = product("PRD-007", "Caderna", "Outros", 0)

    class SimilarNames:
        def list_products(self):
            return [exact, near]

    agent = InventoryAgent(Planner(Decision(acao="listar", referencia="caderno")), SimilarNames())
    assert agent.ask("Liste os cadernos esgotados").total_resultados == 0


def test_pergunta_conceitual_sobre_um_filtro_mantem_a_rota_sem_consulta():
    class ConceptPlanner(Planner):
        def explain_concept(self, question):
            return (
                "Estoque baixo indica que o saldo positivo chegou ao mínimo ou ficou abaixo dele."
            )

    agent = InventoryAgent(ConceptPlanner(Decision(acao="conceito")), Catalog())
    result = agent.ask("O que é estoque baixo?", previous_catalog_term="papelaria")
    assert result.etapas == ["interpretar", "responder_conceito"]
