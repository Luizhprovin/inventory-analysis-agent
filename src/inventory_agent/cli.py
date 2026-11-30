import argparse
import json
import sys

from .agent.graph import InventoryAgent
from .agent.runtime import AgentSettings, open_agent


def _parser() -> argparse.ArgumentParser:
    defaults = AgentSettings.from_env()
    parser = argparse.ArgumentParser(
        prog="estoque",
        description="Consulta a situação de produtos na API de estoque.",
    )
    parser.add_argument("pergunta", nargs="?", help="Pergunta sobre um produto ou estoque")
    parser.add_argument(
        "--api-url",
        default=defaults.api_url,
    )
    parser.add_argument(
        "--ollama-url",
        default=defaults.ollama_url,
    )
    parser.add_argument("--model", default=defaults.model)
    parser.add_argument("--n8n-webhook", default=defaults.n8n_webhook)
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
    settings = AgentSettings(args.api_url, args.ollama_url, args.model, args.n8n_webhook)
    try:
        with open_agent(settings) as agent:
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
