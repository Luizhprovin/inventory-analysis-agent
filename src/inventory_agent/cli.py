import argparse
import json
import os
import sys
from contextlib import ExitStack

from dotenv import load_dotenv

from .agent.graph import InventoryAgent
from .agent.planner import OllamaPlanner
from .automation.n8n import AutomationClient
from .inventory.api import StockAPIClient


def _parser() -> argparse.ArgumentParser:
    load_dotenv()
    parser = argparse.ArgumentParser(
        prog="estoque",
        description="Consulta a situação de produtos na API de estoque.",
    )
    parser.add_argument("pergunta", nargs="?", help="Pergunta sobre um produto ou estoque")
    parser.add_argument(
        "--api-url",
        default=os.getenv("STOCK_API_URL", "http://127.0.0.1:8000"),
    )
    parser.add_argument(
        "--ollama-url",
        default=os.getenv("OLLAMA_URL", "http://127.0.0.1:11434"),
    )
    parser.add_argument("--model", default=os.getenv("OLLAMA_MODEL", "qwen3:4b"))
    parser.add_argument("--n8n-webhook", default=os.getenv("N8N_WEBHOOK_URL"))
    parser.add_argument("--json", action="store_true", help="Exibe resultado estruturado")
    return parser


def _show_result(agent: InventoryAgent, question: str, as_json: bool) -> None:
    result = agent.ask(question)
    if as_json:
        print(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2))
        return
    print(result.resposta)
    if result.automacao:
        print(
            result.automacao["mensagem"]
            if result.automacao.get("entregue")
            else f"Automação: {result.automacao['mensagem']}"
        )


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        with ExitStack() as stack:
            planner = stack.enter_context(OllamaPlanner(args.ollama_url, args.model))
            stock_api = stack.enter_context(StockAPIClient(args.api_url))
            automation = AutomationClient(args.n8n_webhook) if args.n8n_webhook else None
            agent = InventoryAgent(planner, stock_api, automation)
            if args.pergunta:
                _show_result(agent, args.pergunta, args.json)
            else:
                print("Consulta de estoque. Digite /sair para encerrar.")
                while True:
                    try:
                        question = input("Pergunta: ").strip()
                    except (EOFError, KeyboardInterrupt):
                        print()
                        break
                    if question.casefold() == "/sair":
                        break
                    if question:
                        _show_result(agent, question, args.json)
    except ValueError as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 2
    return 0
