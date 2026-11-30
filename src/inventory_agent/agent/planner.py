from typing import Literal
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

AnswerFocus = Literal["situacao", "quantidade", "minimo", "reposicao"]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    acao: Literal["consultar", "retomar", "conceito", "esclarecer", "fora_escopo"]
    referencia: str | None = Field(default=None, max_length=120)
    foco: AnswerFocus = "situacao"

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
            "Escolha consultar quando a pergunta identificar um produto pelo nome ou código. "
            "Coloque essa identificação em referencia. Escolha retomar se a pergunta fizer "
            "referência a um produto anterior sem citar nome ou código. Em retomar, "
            "deixe referencia nula. Um produto identificado na pergunta pede consultar. "
            "Em consultar ou retomar, use o foco quantidade se perguntarem quanto tem, "
            "minimo se perguntarem qual é o mínimo do produto, reposicao se perguntarem "
            "quanto falta para atingir o mínimo, ou situacao nos demais casos. "
            "Escolha conceito para definições gerais sobre estoque, mesmo se houver contexto. "
            "Escolha esclarecer quando o produto não puder ser identificado com segurança. "
            "Escolha fora_escopo para cadastro, alteração, exclusão, compras, promessas "
            "ou assuntos sem relação com análise de estoque. "
            "Não invente quantidades, produtos ou resultados da API. "
            "Exemplos: 'Qual a situação de PRD-001?' => consultar, PRD-001; "
            "'Tem mouse sem fio?' => consultar, mouse sem fio; "
            "'O que é estoque mínimo?' => conceito, mesmo após consultar um produto; "
            "'E qual é o mínimo dele?' => retomar, foco minimo; "
            "'E quanto falta para chegar ao mínimo?' => retomar, foco reposicao; "
            "'Como está o estoque?' => esclarecer; "
            "'Cadastre um produto' => fora_escopo. "
            "Responda somente com o JSON definido pelo esquema."
        )
        return self._complete(question, instructions, Decision)

    def explain_concept(self, question: str) -> str:
        instructions = (
            "Explique o conceito em português do Brasil e fale diretamente com quem perguntou. "
            "Use até três frases curtas e palavras comuns. Não cite produtos, quantidades, "
            "consultas ou ações como "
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
