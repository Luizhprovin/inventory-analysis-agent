import re
import unicodedata
from typing import Literal

from .models import InventoryStatus, Product

StockFilter = Literal[
    "baixo", "esgotado", "acima_do_minimo", "abaixo_do_minimo", "em_estoque", "repor"
]

_UNITS = {
    "pol": "polegadas",
    "polegada": "polegadas",
    "m": "metros",
    "metro": "metros",
    "cm": "centimetros",
    "centimetro": "centimetros",
    "mm": "milimetros",
    "milimetro": "milimetros",
}
_SIZE_PATTERN = r"[0-9]+ (?:polegadas|metros|centimetros|milimetros|gb|tb)"
_SIZE = re.compile(rf"\b{_SIZE_PATTERN}\b")
_SIZE_QUESTION = re.compile(rf"(?:e )?(?:(?:um|uma|o|a) )?(?:(?:de|com) )?({_SIZE_PATTERN})")
_GENERIC_TERMS = {"categoria", "catalogo", "produto", "produtos", "item", "itens", "todos", "todas"}


class CatalogLookupError(Exception):
    pass


def _normalize(text: str) -> str:
    ascii_text = "".join(
        char
        for char in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(char)
    )
    ascii_text = re.sub(r'(?<=\d)["″]', " polegadas", ascii_text)
    ascii_text = re.sub(r"(?<=\d)(?=(?:pol|cm|mm|m|gb|tb)\b)", " ", ascii_text)
    tokens = re.findall(r"[a-z0-9]+", ascii_text)
    return " ".join(_UNITS.get(token, token) for token in tokens)


def _name(text: str) -> str:
    return re.sub(rf"\bde (?={_SIZE_PATTERN}\b)", "", _normalize(text))


def _contains(text: str, phrase: str) -> bool:
    return bool(phrase) and f" {phrase} " in f" {text} "


def size_followup(question: str) -> str | None:
    match = _SIZE_QUESTION.fullmatch(_normalize(question))
    return match[1] if match else None


def find_by_name(products: list[Product], reference: str) -> list[Product]:
    query = _name(reference)
    exact = [product for product in products if _name(product.nome) == query]
    return exact or [product for product in products if _contains(_name(product.nome), query)]


def _family(name: str) -> str:
    return " ".join(_SIZE.sub("", _name(name)).split())


def size_label(size: str) -> str:
    quantity, unit = size.split()
    labels = {"centimetros": "centímetros", "milimetros": "milímetros", "gb": "GB", "tb": "TB"}
    return f"{quantity} {labels.get(unit, unit)}"


def find_size_variant(products: list[Product], previous_code: str, size: str) -> list[Product]:
    previous = next((product for product in products if product.codigo == previous_code), None)
    if previous is None:
        raise CatalogLookupError("O produto anterior saiu do catálogo. Qual item você procura?")

    family = _family(previous.nome)
    category = _normalize(previous.categoria)
    matches = [
        product
        for product in products
        if _normalize(product.categoria) == category
        and _contains(_family(product.nome), family)
        and size in _SIZE.findall(_name(product.nome))
    ]
    if not matches:
        raise CatalogLookupError(
            f"Não encontrei {family} de {size_label(size)} no catálogo. "
            f"A consulta anterior foi sobre {previous.nome} ({previous.codigo})."
        )
    return matches


def _singular(token: str) -> str:
    if token.endswith("ores"):
        return token[:-2]
    if len(token) > 3 and token.endswith("s"):
        return token[:-1]
    return token


def _terms(text: str) -> set[str]:
    return {
        _singular(token)
        for token in _name(text).split()
        if token not in {"de", "e"} and token not in _GENERIC_TERMS
    }


def grounded_term(question: str, term: str | None) -> str | None:
    if term and _terms(term) and _terms(term) <= _terms(question):
        return term
    return None


def requested_stock_filter(question: str) -> StockFilter | None:
    text = _normalize(question)
    if re.search(r"\bnao (?:estao |esta )?esgotad[oa]s?\b", text):
        return "em_estoque"

    low = bool(re.search(r"\b(?:estoque baixo|baixo estoque)\b", text))
    empty = bool(re.search(r"\b(?:esgotad[oa]s?|zerad[oa]s?|sem estoque)\b", text))
    if (low and empty) or re.search(r"\b(?:reposicao|repor)\b", text):
        return "repor"
    if low:
        return "baixo"
    if empty:
        return "esgotado"
    if "abaixo do minimo" in text:
        return "abaixo_do_minimo"
    if re.search(r"\b(?:acima do minimo|estoque adequado|estoque suficiente)\b", text):
        return "acima_do_minimo"
    if re.search(r"\b(?:disponive(?:l|is)|com estoque|em estoque)\b", text):
        return "em_estoque"
    return None


def _matches_stock(product: Product, stock_filter: StockFilter | None) -> bool:
    if stock_filter == "em_estoque":
        return product.quantidade_atual > 0
    if stock_filter == "repor":
        return product.situacao in {InventoryStatus.BAIXO, InventoryStatus.ESGOTADO}
    if stock_filter == "acima_do_minimo":
        return product.situacao == InventoryStatus.DISPONIVEL
    if stock_filter == "abaixo_do_minimo":
        return product.quantidade_atual < product.estoque_minimo
    return stock_filter is None or product.situacao == stock_filter


def filter_catalog(
    products: list[Product], term: str | None, stock_filter: StockFilter | None
) -> list[Product]:
    terms = _terms(term) if term else set()
    code = term.strip().casefold() if term else ""
    return [
        product
        for product in products
        if _matches_stock(product, stock_filter)
        and (
            not term
            or code == product.codigo.casefold()
            or (terms and (terms <= _terms(product.nome) or terms <= _terms(product.categoria)))
        )
    ]
