from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class InventoryStatus(StrEnum):
    DISPONIVEL = "disponivel"
    BAIXO = "baixo"
    ESGOTADO = "esgotado"


class Product(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    codigo: str = Field(pattern=r"^PRD-\d{3}$")
    nome: str = Field(min_length=1)
    categoria: str = Field(min_length=1)
    quantidade_atual: int = Field(ge=0)
    estoque_minimo: int = Field(ge=0)
    unidade: str = Field(min_length=1)

    @property
    def situacao(self) -> InventoryStatus:
        return classify_stock(self)


def classify_stock(product: Product) -> InventoryStatus:
    if product.quantidade_atual == 0:
        return InventoryStatus.ESGOTADO
    if product.quantidade_atual <= product.estoque_minimo:
        return InventoryStatus.BAIXO
    return InventoryStatus.DISPONIVEL
