from typing import Annotated, Literal
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

NonEmptyText = Annotated[str, Field(min_length=1)]
StockStatus = Literal["disponivel", "baixo", "esgotado"]
AlertPriority = Literal["nenhuma", "alta", "critica"]


class AutomationError(ValueError):
    pass


class _Assessment(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    codigo: str = Field(pattern=r"^PRD-\d{3}$")
    nome: NonEmptyText
    status: StockStatus
    quantidade_atual: int = Field(ge=0)
    estoque_minimo: int = Field(ge=0)
    resposta: NonEmptyText

    @field_validator("nome", "resposta")
    @classmethod
    def reject_blank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("O texto não pode estar em branco.")
        return value


class _WebhookResult(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)

    codigo: str
    status: StockStatus
    alerta: bool
    prioridade: AlertPriority
    mensagem: NonEmptyText
    resposta_agente: NonEmptyText


class AutomationClient:
    def __init__(
        self,
        webhook_url: str,
        timeout: float = 5.0,
        client: httpx.Client | None = None,
    ) -> None:
        parsed_url = urlparse(webhook_url)
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
            raise AutomationError("A URL do webhook deve usar HTTP ou HTTPS.")
        if timeout <= 0:
            raise AutomationError("O tempo limite do webhook deve ser positivo.")

        self.webhook_url = webhook_url
        self.timeout = timeout
        self._client = client

    def publish(self, assessment: dict) -> dict:
        try:
            payload = _Assessment.model_validate(assessment)
        except ValidationError as exc:
            raise AutomationError(
                "A análise enviada à automação está incompleta ou inválida."
            ) from exc

        try:
            if self._client is None:
                response = httpx.post(
                    self.webhook_url,
                    json=payload.model_dump(),
                    timeout=self.timeout,
                )
            else:
                response = self._client.post(
                    self.webhook_url,
                    json=payload.model_dump(),
                    timeout=self.timeout,
                )
        except httpx.RequestError:
            return self._failure(payload, "n8n_indisponivel", "Não foi possível conectar ao n8n.")

        if response.is_error:
            return self._failure(
                payload,
                f"n8n_http_{response.status_code}",
                f"O n8n respondeu com HTTP {response.status_code}.",
            )

        try:
            result = _WebhookResult.model_validate(response.json())
        except (ValueError, ValidationError):
            return self._failure(
                payload, "resposta_invalida", "O n8n retornou uma resposta inválida."
            )

        expected_priority = {
            "disponivel": "nenhuma",
            "baixo": "alta",
            "esgotado": "critica",
        }[payload.status]
        if (
            result.codigo != payload.codigo
            or result.status != payload.status
            or result.alerta != (payload.status != "disponivel")
            or result.prioridade != expected_priority
            or result.resposta_agente != payload.resposta
        ):
            return self._failure(
                payload, "resposta_invalida", "O n8n retornou dados incompatíveis com a análise."
            )

        return {"entregue": True, **result.model_dump()}

    @staticmethod
    def _failure(payload: _Assessment, error: str, message: str) -> dict:
        return {
            "entregue": False,
            "codigo": payload.codigo,
            "status": payload.status,
            "erro": error,
            "mensagem": message,
        }
