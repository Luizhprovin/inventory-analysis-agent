import re
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .models import Product

CODIGO_PRODUTO = re.compile(r"PRD-\d{3}\Z")


class StockAPIError(Exception):
    kind = "unavailable"


class InvalidCode(StockAPIError):
    kind = "invalid_code"


class ProductNotFound(StockAPIError):
    kind = "not_found"


class StockServiceUnavailable(StockAPIError):
    kind = "unavailable"


class InvalidAPIResponse(StockAPIError):
    kind = "invalid_response"


class _ProductList(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    total: int = Field(ge=0)
    produtos: list[Product]


class StockAPIClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        timeout: float = 5.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        parsed = urlparse(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("A URL da API de estoque deve usar HTTP ou HTTPS.")
        if timeout <= 0:
            raise ValueError("O tempo limite da API deve ser positivo.")
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"), timeout=timeout, transport=transport
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "StockAPIClient":
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self.close()

    def get_product(self, code: str) -> Product:
        normalized = code.strip().upper() if isinstance(code, str) else ""
        if not CODIGO_PRODUTO.fullmatch(normalized):
            raise InvalidCode("Informe um código no formato PRD-001.")
        payload = self._get(f"/produtos/{normalized}")
        try:
            product = Product.model_validate(payload)
        except ValidationError as exc:
            raise InvalidAPIResponse("A API retornou um produto inválido.") from exc
        if product.codigo != normalized:
            raise InvalidAPIResponse("A API retornou um produto com código diferente.")
        return product

    def list_products(self) -> list[Product]:
        payload = self._get("/produtos")
        try:
            result = _ProductList.model_validate(payload)
        except ValidationError as exc:
            raise InvalidAPIResponse("A API retornou uma lista de produtos inválida.") from exc
        if result.total != len(result.produtos):
            raise InvalidAPIResponse("A quantidade de produtos não confere com a lista.")
        return result.produtos

    def _get(self, path: str) -> object:
        try:
            response = self._client.get(path)
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise StockServiceUnavailable("A API de estoque não está acessível.") from exc

        if response.status_code == 404:
            raise ProductNotFound("Produto não encontrado na API de estoque.")
        if response.status_code == 422:
            raise InvalidCode("O código do produto foi recusado pela API.")
        if response.status_code >= 400:
            raise StockServiceUnavailable(
                f"A API de estoque respondeu com HTTP {response.status_code}."
            )
        try:
            return response.json()
        except ValueError as exc:
            raise InvalidAPIResponse("A API retornou uma resposta que não é JSON.") from exc
