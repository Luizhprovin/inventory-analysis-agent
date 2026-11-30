import re

from ..inventory.catalog import StockFilter
from ..inventory.models import InventoryStatus, Product
from .planner import AnswerFocus

_UNIT_LABELS = {
    "un": ("unidade", "unidades"),
    "unidade": ("unidade", "unidades"),
    "pct": ("pacote", "pacotes"),
    "l": ("litro", "litros"),
    "m": ("metro", "metros"),
}

_FILTER_PHRASES: dict[StockFilter, str] = {
    "acima_do_minimo": "com estoque acima do mínimo",
    "abaixo_do_minimo": "com estoque abaixo do mínimo",
    "baixo": "com estoque baixo",
    "esgotado": "sem unidades em estoque",
    "em_estoque": "com unidades em estoque",
    "repor": "que precisam de reposição",
}


def resolve_focus(question: str, planned_focus: AnswerFocus) -> AnswerFocus:
    if re.search(r"\bquant[ao]s? (?:unidades )?falta[m]?\b", question, flags=re.IGNORECASE):
        return "reposicao"
    if re.search(r"\bqual (?:[ée] )?o (?:estoque )?m[ií]nimo\b", question, flags=re.IGNORECASE):
        return "minimo"
    return planned_focus


def _amount(quantity: int, unit: str) -> str:
    singular, plural = _UNIT_LABELS.get(unit.casefold(), (unit, unit))
    return f"{quantity} {singular if quantity == 1 else plural}"


def product_answer(product: Product, status: InventoryStatus, focus: AnswerFocus) -> str:
    item = f"{product.nome} ({product.codigo})"
    quantity, minimum = product.quantidade_atual, product.estoque_minimo
    unit = product.unidade
    minimum_label = _amount(minimum, unit)

    if focus == "minimo":
        return (
            f"O estoque mínimo de {item} é de {minimum_label}. "
            f"No momento, há {_amount(quantity, unit)} em estoque."
        )

    missing = minimum - quantity
    if focus == "reposicao":
        if missing <= 0:
            return f"{item} já atingiu o mínimo de {minimum_label}."
        verb = "falta" if missing == 1 else "faltam"
        return (
            f"Para que {item} chegue ao mínimo de {minimum_label}, {verb} {_amount(missing, unit)}."
        )

    available = f"Há {_amount(quantity, unit)} de {item} em estoque"
    if focus == "quantidade":
        return f"{available}."

    if status == InventoryStatus.ESGOTADO:
        return f"O estoque de {item} está esgotado. O mínimo definido é de {minimum_label}."

    if quantity == minimum:
        return f"{available}. Essa é exatamente a quantidade mínima definida para o produto."

    if status == InventoryStatus.BAIXO:
        verb = "falta" if missing == 1 else "faltam"
        return (
            f"{available}. O mínimo é {minimum}, então {verb} "
            f"{_amount(missing, unit)} para atingir esse nível."
        )

    return f"{available}, {_amount(quantity - minimum, unit)} acima do mínimo de {minimum}."


def catalog_answer(
    products: list[Product], total: int, term: str | None, stock_filter: StockFilter | None
) -> str:
    scope = f" na busca por “{term}”" if term else ""
    condition = f" {_FILTER_PHRASES[stock_filter]}" if stock_filter else ""
    if total == 0:
        return f"Não encontrei produtos{condition}{scope}."

    count = "1 produto" if total == 1 else f"{total} produtos"
    lines = [f"Encontrei {count}{condition}{scope}."]
    if total > len(products):
        lines.append(f"Aqui estão os primeiros {len(products)}. Você pode filtrar por categoria.")
    lines.extend(
        f"• {product.nome} ({product.codigo}) — "
        f"{_amount(product.quantidade_atual, product.unidade)} em estoque, "
        f"mínimo de {product.estoque_minimo}."
        for product in products
    )
    return "\n".join(lines)
