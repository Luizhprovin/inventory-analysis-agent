import unittest

import httpx

from inventory_agent.inventory.api import (
    InvalidAPIResponse,
    InvalidCode,
    ProductNotFound,
    StockAPIClient,
    StockServiceUnavailable,
)
from inventory_agent.inventory.models import InventoryStatus, Product, classify_stock


def product_data(code: str = "PRD-001", quantity: int = 5, minimum: int = 10) -> dict:
    return {
        "codigo": code,
        "nome": "Mouse sem fio",
        "categoria": "Periféricos",
        "quantidade_atual": quantity,
        "estoque_minimo": minimum,
        "unidade": "un",
    }


class StockAPIClientTests(unittest.TestCase):
    def client(self, handler) -> StockAPIClient:
        return StockAPIClient(transport=httpx.MockTransport(handler))

    def test_classification_respects_zero_and_minimum_boundary(self) -> None:
        self.assertEqual(
            classify_stock(Product.model_validate(product_data(quantity=0))),
            InventoryStatus.ESGOTADO,
        )
        self.assertEqual(
            Product.model_validate(product_data(quantity=10)).situacao, InventoryStatus.BAIXO
        )
        self.assertEqual(
            Product.model_validate(product_data(quantity=11)).situacao, InventoryStatus.DISPONIVEL
        )

    def test_get_product_uses_code_and_validates_response(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.path, "/produtos/PRD-001")
            return httpx.Response(200, json=product_data())

        with self.client(handler) as client:
            self.assertEqual(client.get_product(" prd-001 ").situacao, InventoryStatus.BAIXO)

    def test_invalid_code_never_reaches_api(self) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            self.fail("A API não deveria ser chamada.")

        with self.client(handler) as client:
            with self.assertRaises(InvalidCode):
                client.get_product("mouse")

    def test_missing_product_is_distinct_from_service_failure(self) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(404, json={"erro": "produto_nao_encontrado"})

        with self.client(handler) as client:
            with self.assertRaises(ProductNotFound):
                client.get_product("PRD-999")

    def test_unavailable_service_is_reported(self) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(503, json={"erro": "servico_indisponivel"})

        with self.client(handler) as client:
            with self.assertRaises(StockServiceUnavailable):
                client.get_product("PRD-503")

    def test_malformed_product_does_not_become_inventory_fact(self) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=product_data(quantity=-1))

        with self.client(handler) as client:
            with self.assertRaises(InvalidAPIResponse):
                client.get_product("PRD-001")

    def test_list_products_validates_total(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.path, "/produtos")
            return httpx.Response(200, json={"total": 1, "produtos": [product_data()]})

        with self.client(handler) as client:
            self.assertEqual(len(client.list_products()), 1)

    def test_connection_failure_is_controlled(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused", request=request)

        with self.client(handler) as client:
            with self.assertRaises(StockServiceUnavailable):
                client.get_product("PRD-001")


if __name__ == "__main__":
    unittest.main()
