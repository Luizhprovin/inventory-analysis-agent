import re

from ..inventory.catalog import StockFilter, variant_description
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

    if status == InventoryStatus.ESGOTADO:
        return f"O estoque de {item} está esgotado. O mínimo definido é de {minimum_label}."

    if focus == "quantidade":
        return f"{available}."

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
        return f"Não encontrei produtos{condition}{scope} no catálogo atual."

    if total == 1:
        product = products[0]
        item = f"{product.nome} ({product.codigo})"
        intro = f"No catálogo atual, {item} é o único item que corresponde à sua pergunta."
        return f"{intro} {_stock_summary(product)}"

    lines = [f"No catálogo atual, encontrei {total} produtos{condition}{scope}."]
    if total > len(products):
        lines.append(f"Aqui estão os primeiros {len(products)}. Você pode filtrar por categoria.")
    lines.extend(
        f"• {product.nome} ({product.codigo}) — "
        f"{_amount(product.quantidade_atual, product.unidade)} em estoque, "
        f"mínimo de {product.estoque_minimo}."
        for product in products
    )
    return "\n".join(lines)


def _stock_summary(product: Product) -> str:
    minimum = _amount(product.estoque_minimo, product.unidade)
    if product.quantidade_atual == 0:
        return f"O produto está cadastrado e esgotado. O mínimo é de {minimum}."
    quantity = _amount(product.quantidade_atual, product.unidade)
    return f"Há {quantity} em estoque. O mínimo é de {minimum}."


def missing_variant_answer(family: str, characteristic: str, options: list[Product]) -> str:
    intro = f"Não encontrei {family} {variant_description(characteristic)} no catálogo atual."
    return _with_catalog_options(intro, options, "A opção cadastrada é")


def missing_item_answer(reference: str, options: list[Product]) -> str:
    intro = f"Não encontrei “{reference}” no catálogo atual."
    if not options:
        return f"{intro} Se tiver o código do produto, posso conferir por ele."
    return _with_catalog_options(intro, options, "Outro item cadastrado nessa família é")


def _with_catalog_options(intro: str, options: list[Product], single_label: str) -> str:
    if not options:
        return intro

    available = sorted(options, key=lambda product: product.quantidade_atual == 0)
    if len(available) == 1:
        product = available[0]
        return (
            f"{intro} {single_label} {product.nome} ({product.codigo}). {_stock_summary(product)}"
        )
    lines = [intro, "Estas são algumas opções cadastradas nessa busca."]
    lines.extend(
        f"• {product.nome} ({product.codigo}). {_stock_summary(product)}"
        for product in available[:3]
    )
    return "\n".join(lines)
