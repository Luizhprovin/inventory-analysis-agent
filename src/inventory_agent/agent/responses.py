from ..inventory.models import InventoryStatus, Product
from .planner import AnswerFocus

_UNIT_LABELS = {
    "un": ("unidade", "unidades"),
    "unidade": ("unidade", "unidades"),
    "pct": ("pacote", "pacotes"),
    "l": ("litro", "litros"),
    "m": ("metro", "metros"),
}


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
