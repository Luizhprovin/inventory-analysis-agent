import argparse
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractContextManager, asynccontextmanager
from pathlib import Path
from typing import Annotated, Protocol

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..agent.runtime import open_agent
from ..agent.state import AgentResult

STATIC_DIR = Path(__file__).with_name("static")


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pergunta: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]
    codigo_anterior: Annotated[str, StringConstraints(pattern=r"^PRD-[0-9]{3}$")] | None = None
    termo_anterior: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
        | None
    ) = None


class Agent(Protocol):
    def ask(
        self,
        question: str,
        *,
        previous_product_code: str | None = None,
        previous_catalog_term: str | None = None,
    ) -> AgentResult: ...


def create_app(agent_factory: Callable[[], AbstractContextManager[Agent]] = open_agent) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        with agent_factory() as agent:
            app.state.agent = agent
            yield

    app = FastAPI(
        title="Agente de estoque",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.mount("/assets", StaticFiles(directory=STATIC_DIR), name="assets")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    @app.post("/api/consultas", response_model=AgentResult)
    def consult(question: Question, request: Request) -> AgentResult:
        agent: Agent = request.app.state.agent
        return agent.ask(
            question.pergunta,
            previous_product_code=question.codigo_anterior,
            previous_catalog_term=question.termo_anterior,
        )

    return app


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="estoque-web", description="Interface web local de estoque"
    )
    parser.add_argument("--port", default=8080, type=int, help="Porta HTTP local (padrão: 8080)")
    args = parser.parse_args()
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port)
