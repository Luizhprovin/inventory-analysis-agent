from typing import TypedDict

from pydantic import BaseModel, ConfigDict, Field

from ..inventory.models import InventoryStatus, Product
from .planner import Decision


class AgentState(TypedDict, total=False):
    pergunta: str
    codigo_anterior: str
    medida_variante: str
    decisao: Decision
    produto: Product
    situacao: InventoryStatus
    resposta: str
    erro: str
    automacao: dict
    resultados: list[Product]
    total_resultados: int
    etapas: list[str]


class CatalogEntry(BaseModel):
    produto: Product
    situacao: InventoryStatus


class AgentResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pergunta: str
    resposta: str
    acao: str
    produto: Product | None = None
    situacao: InventoryStatus | None = None
    automacao: dict | None = None
    resultados: list[CatalogEntry] = Field(default_factory=list)
    total_resultados: int | None = None
    etapas: list[str] = Field(default_factory=list)
