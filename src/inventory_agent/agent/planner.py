from typing import Literal
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    acao: Literal["consultar", "conceito", "esclarecer", "fora_escopo"]
    referencia: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def validar_referencia(self) -> "Decision":
        if self.referencia is not None:
            self.referencia = self.referencia.strip() or None
        if self.acao == "consultar" and not self.referencia:
            raise ValueError("Uma consulta precisa identificar um produto.")
        if self.acao != "consultar" and self.referencia is not None:
            self.referencia = None
        return self


class ConceptAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    texto: str = Field(min_length=10, max_length=900)


class PlannerError(Exception):
    pass


class OllamaPlanner:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        model: str = "qwen3:4b",
        timeout: float = 120.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        parsed = urlparse(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("A URL do Ollama deve usar HTTP ou HTTPS.")
        if not model.strip() or timeout <= 0:
            raise ValueError("Modelo e tempo limite precisam ser válidos.")
        self.model = model
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"), timeout=timeout, transport=transport
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "OllamaPlanner":
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self.close()

    def plan(self, question: str) -> Decision:
        instructions = (
            "Você organiza solicitações para um agente de consulta de estoque. "
            "Escolha consultar apenas quando houver código PRD-XXX ou nome de produto "
            "identificável. Em consultar, extraia o código ou nome em referencia. "
            "Escolha conceito para perguntas gerais sobre estoque que não exigem dados de "
            "um produto. Escolha esclarecer se faltar produto ou houver ambiguidade. "
            "Escolha fora_escopo para cadastro, alteração, exclusão, compras, promessas "
            "ou assuntos sem relação com análise de estoque. "
            "Não invente quantidades, produtos ou resultados da API. "
            "Exemplos: 'Qual a situação de PRD-001?' => consultar, PRD-001; "
            "'Tem mouse sem fio?' => consultar, mouse sem fio; "
            "'O que é estoque mínimo?' => conceito; "
            "'Como está o estoque?' => esclarecer; "
            "'Cadastre um produto' => fora_escopo. "
            "Responda somente com o JSON definido pelo esquema."
        )
        return self._complete(question, instructions, Decision)

    def explain_concept(self, question: str) -> str:
        instructions = (
            "Explique em português, com até três frases, somente o conceito de gestão de "
            "estoque perguntado. Não cite produtos, quantidades, consultas ou ações como "
            "se tivessem ocorrido. Se a pergunta pedir um dado específico, diga que é "
            "preciso identificar o produto para consultá-lo. "
            "Responda somente com o JSON definido pelo esquema."
        )
        return self._complete(question, instructions, ConceptAnswer).texto

    def _complete(self, question: str, instructions: str, schema: type[BaseModel]):
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": question},
            ],
            "format": schema.model_json_schema(),
            "stream": False,
            "think": False,
            "options": {"temperature": 0, "num_predict": 256},
        }
        try:
            response = self._client.post("/api/chat", json=payload)
            response.raise_for_status()
            content = response.json()["message"]["content"]
            return schema.model_validate_json(content)
        except httpx.TimeoutException as exc:
            raise PlannerError("O modelo local demorou além do tempo limite.") from exc
        except httpx.RequestError as exc:
            raise PlannerError("O Ollama local não está acessível.") from exc
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise PlannerError(f"O modelo {self.model} não está instalado no Ollama.") from exc
            raise PlannerError(f"O Ollama respondeu com HTTP {exc.response.status_code}.") from exc
        except (KeyError, TypeError, ValueError, ValidationError) as exc:
            raise PlannerError("O modelo local retornou uma resposta inválida.") from exc
