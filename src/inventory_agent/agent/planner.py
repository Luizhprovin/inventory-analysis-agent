from typing import Literal
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

AnswerFocus = Literal["situacao", "quantidade", "minimo", "reposicao"]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    acao: Literal[
        "consultar", "listar", "retomar", "variacao", "conceito", "esclarecer", "fora_escopo"
    ]
    referencia: str | None = Field(default=None, max_length=120)
    foco: AnswerFocus = "situacao"

    @model_validator(mode="after")
    def validar_referencia(self) -> "Decision":
        if self.referencia is not None:
            self.referencia = self.referencia.strip() or None
        if self.acao == "consultar" and not self.referencia:
            raise ValueError("Uma consulta precisa identificar um produto.")
        if self.acao not in {"consultar", "listar", "variacao"}:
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
            "Você interpreta perguntas para um agente de estoque. Primeiro determine o assunto. "
            "Pedidos de previsão do tempo, esportes, preços ou outros assuntos fora do estoque "
            "são fora_escopo, mesmo quando começam com 'e', mencionam 'amanhã' "
            "ou parecem continuar uma conversa. Cadastro e alterações também são fora_escopo. "
            "Escolha consultar quando a pergunta identificar um produto pelo nome ou código. "
            "Um nome digitado com erro ou abreviado ainda pode identificar o produto. "
            "Coloque essa identificação em referencia e preserve características como tamanho. "
            "Consulte mesmo se você não souber se o produto existe. Uma pergunta de estoque "
            "sobre um item como guarda-chuva é uma consulta de produto. "
            "Escolha listar quando a pessoa pedir vários produtos, uma categoria ou itens por "
            "situação. Copie em referencia apenas a categoria ou nome pedido explicitamente. "
            "Preserve também a grafia original do nome na listagem. "
            "Use JSON null em referencia se a consulta abranger todo o catálogo ou se a pessoa "
            "refinar uma lista anterior apenas pela situação: 'E quais estão esgotados?' é listar. "
            "A negação de uma situação também é filtro de listagem. "
            "Escolha retomar somente se a pergunta mencionar claramente o produto anterior "
            "ou pedir uma informação de estoque sobre ele. Em retomar, deixe referencia nula. "
            "Escolha variacao se a pessoa pedir outra versão sem nomear um produto. Copie "
            "em referencia a característica pedida, por exemplo com fio, azul ou Bluetooth. "
            "Em consultar ou retomar, use o foco quantidade se perguntarem quanto tem, "
            "minimo se perguntarem qual é o mínimo do produto, reposicao se perguntarem "
            "quanto falta para atingir o mínimo, ou situacao nos demais casos. "
            "Escolha conceito para definições gerais sobre estoque, mesmo se houver contexto. "
            "Escolha esclarecer apenas quando ficar claro que a pergunta é sobre estoque "
            "e faltar informação para a consulta. "
            "Não invente quantidades, produtos ou resultados da API. "
            "Exemplos: 'Qual a situação de PRD-001?' => consultar, PRD-001; "
            "'Tem mouse sem fio?' => consultar, mouse sem fio; "
            "'Quais itens de papelaria estão com estoque baixo?' => listar, papelaria; "
            "'Quais produtos estão esgotados?' => listar, null; "
            "'Quais monitores temos?' => listar, monitores; "
            "'Papel tem de quais tipos?' => listar, papel; "
            "'O que é estoque mínimo?' => conceito, mesmo após consultar um produto; "
            "'E qual é o mínimo dele?' => retomar, foco minimo; "
            "'Tem com fio?' => variacao, com fio; 'E em preto?' => variacao, preto; "
            "'E quanto falta para chegar ao mínimo?' => retomar, foco reposicao; "
            "'Como está o estoque?' => esclarecer; "
            "'E se chover amanhã?' => fora_escopo. "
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
