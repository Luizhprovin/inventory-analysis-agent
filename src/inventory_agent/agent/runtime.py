import os
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass

from dotenv import load_dotenv

from ..automation.n8n import AutomationClient
from ..inventory.api import StockAPIClient
from .graph import InventoryAgent
from .planner import OllamaPlanner


@dataclass(frozen=True)
class AgentSettings:
    api_url: str
    ollama_url: str
    model: str
    n8n_webhook: str | None

    @classmethod
    def from_env(cls) -> "AgentSettings":
        load_dotenv()
        return cls(
            api_url=os.getenv("STOCK_API_URL", "http://127.0.0.1:8000"),
            ollama_url=os.getenv("OLLAMA_URL", "http://127.0.0.1:11434"),
            model=os.getenv("OLLAMA_MODEL", "qwen3:4b"),
            n8n_webhook=os.getenv("N8N_WEBHOOK_URL"),
        )


@contextmanager
def open_agent(settings: AgentSettings | None = None) -> Iterator[InventoryAgent]:
    settings = settings or AgentSettings.from_env()
    with ExitStack() as stack:
        planner = stack.enter_context(OllamaPlanner(settings.ollama_url, settings.model))
        stock_api = stack.enter_context(StockAPIClient(settings.api_url))
        automation = AutomationClient(settings.n8n_webhook) if settings.n8n_webhook else None
        yield InventoryAgent(planner, stock_api, automation)
