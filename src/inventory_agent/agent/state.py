from typing import TypedDict

from pydantic import BaseModel, ConfigDict, Field

from ..inventory.models import InventoryStatus, Product
from .planner import Decision


class AgentState(TypedDict, total=False):
    pergunta: str
    codigo_anterior: str
    decisao: Decision
    produto: Product
    situacao: InventoryStatus
    resposta: str
    erro: str
    automacao: dict
    etapas: list[str]


class AgentResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pergunta: str
    resposta: str
    acao: str
    produto: Product | None = None
    situacao: InventoryStatus | None = None
    automacao: dict | None = None
    etapas: list[str] = Field(default_factory=list)
