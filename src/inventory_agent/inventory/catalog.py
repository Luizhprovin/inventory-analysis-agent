import re
import unicodedata
from typing import Literal

from .models import InventoryStatus, Product

StockFilter = Literal[
    "baixo", "esgotado", "acima_do_minimo", "abaixo_do_minimo", "em_estoque", "repor"
]

_UNITS = {
    "pol": "polegadas",
    "poleg": "polegadas",
    "polegada": "polegadas",
    "polegas": "polegadas",
    "m": "metros",
    "metro": "metros",
    "cm": "centimetros",
    "centimetro": "centimetros",
    "mm": "milimetros",
    "milimetro": "milimetros",
}
_SIZE_WORDS = ("polegadas", "metros", "centimetros", "milimetros")
_ALIASES = {"pendrive": "pen drive", "wireless": "sem fio"}
_SIZE_PATTERN = r"[0-9]+ (?:polegadas|metros|centimetros|milimetros|gb|tb)"
_SIZE = re.compile(rf"\b{_SIZE_PATTERN}\b")
_SIZE_QUESTION = re.compile(
    rf"(?:e )?(?:(?:tem|ha|existe) )?(?:(?:um|uma|o|a) )?"
    rf"(?:(?:modelo|versao) )?(?:(?:de|com) )?({_SIZE_PATTERN})"
)
_TYPES_QUESTION = (
    re.compile(
        r"(?:e )?(.+?) (?:tem|ha|existem?) (?:de )?(?:quais|que) "
        r"(?:tipos?|modelos?|versao|versoes|variantes?)"
    ),
    re.compile(
        r"(?:e )?(?:qual|quais|que) (?:(?:o|os|a|as) )?"
        r"(?:tipos?|modelos?|versao|versoes|variantes?) (?:de|do|da|dos|das) "
        r"(.+?)(?: (?:existe|existem|temos|(?:voces )?tem|esta cadastrado|estao cadastrados))?"
    ),
)
_ITEM_PREFIX = re.compile(r"^(?:e (?:tem )?|(?:voces? )?(?:tem|ha|existe) )")
_NON_ITEMS = {
    "a",
    "algum",
    "alguma",
    "com",
    "de",
    "dela",
    "dele",
    "disso",
    "em",
    "ja",
    "o",
    "qual",
    "quais",
    "quanto",
    "quantos",
    "que",
    "se",
    "sem",
    "sobre",
    "um",
    "uma",
}
_GENERIC_TERMS = {
    "categoria",
    "catalogo",
    "produto",
    "produtos",
    "item",
    "itens",
    "todos",
    "todas",
    "tipo",
    "tipos",
    "modelo",
    "modelos",
    "versao",
    "versoes",
    "variante",
    "variantes",
}


class CatalogLookupError(Exception):
    pass


def _near_word(word: str, canonical: str) -> bool:
    if min(len(word), len(canonical)) < 5 or not (word.isalpha() and canonical.isalpha()):
        return False
    if len(word) == len(canonical):
        differences = [
            i for i, (left, right) in enumerate(zip(word, canonical, strict=True)) if left != right
        ]
        if len(differences) == 1:
            return True
        if len(differences) == 2:
            i, j = differences
            return j == i + 1 and word[i] == canonical[j] and word[j] == canonical[i]
        return False
    if abs(len(word) - len(canonical)) != 1:
        return False
    longer, shorter = sorted((word, canonical), key=len, reverse=True)
    index = next(
        (i for i, pair in enumerate(zip(longer, shorter, strict=False)) if pair[0] != pair[1]),
        len(shorter),
    )
    return longer[:index] + longer[index + 1 :] == shorter


def _measurement_unit(token: str) -> str:
    if token in _UNITS or token in _SIZE_WORDS:
        return _UNITS.get(token, token)
    spellings = (*_SIZE_WORDS, "polegada", "metro", "centimetro", "milimetro")
    matches = {_UNITS.get(known, known) for known in spellings if _near_word(token, known)}
    return next(iter(matches)) if len(matches) == 1 else token


def _normalize(text: str) -> str:
    ascii_text = "".join(
        char
        for char in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(char)
    )
    ascii_text = re.sub(r'(?<=\d)["″]', " polegadas", ascii_text)
    ascii_text = re.sub(r"(?<=\d)(?=(?:pol|cm|mm|m|gb|tb)\b)", " ", ascii_text)
    tokens = re.findall(r"[a-z0-9]+", ascii_text)
    normalized = [
        _measurement_unit(token) if i and tokens[i - 1].isdigit() else _ALIASES.get(token, token)
        for i, token in enumerate(tokens)
    ]
    return " ".join(normalized)


def _name(text: str) -> str:
    return re.sub(rf"\bde (?={_SIZE_PATTERN}\b)", "", _normalize(text))


def _contains(text: str, phrase: str) -> bool:
    return bool(phrase) and f" {phrase} " in f" {text} "


def size_followup(question: str) -> str | None:
    match = _SIZE_QUESTION.fullmatch(_normalize(question))
    return match[1] if match else None


def types_reference(question: str) -> str | None:
    normalized = _normalize(question)
    for pattern in _TYPES_QUESTION:
        if match := pattern.fullmatch(normalized):
            return match[1]
    return None


def explicit_item_reference(question: str) -> str | None:
    normalized = _normalize(question)
    prefix = _ITEM_PREFIX.match(normalized)
    if not prefix:
        return None
    name = re.sub(r" (?:em estoque|disponiv[eê]l|hoje)$", "", normalized[prefix.end() :])
    words = name.split()
    if not 2 <= len(words) <= 8 or words[0] in _NON_ITEMS or words[0].isdigit():
        return None
    return name


def requested_size(text: str) -> str | None:
    sizes = set(_SIZE.findall(_name(text)))
    return next(iter(sizes)) if len(sizes) == 1 else None


def without_size(reference: str) -> str:
    return " ".join(_SIZE.sub("", _name(reference)).split())


def find_by_name(
    products: list[Product], reference: str, *, size: str | None = None
) -> list[Product]:
    query = _name(reference)
    candidates = [product for product in products if not size or matches_variant(product, size)]
    exact = [product for product in candidates if _name(product.nome) == query]
    partial = exact or [
        product for product in candidates if _matches_name(_name(product.nome), query)
    ]
    return partial or [product for product in candidates if _matches_spelling(product.nome, query)]


def _matches_spelling(name: str, reference: str) -> bool:
    if {"com", "sem"} & set(reference.split()):
        return False
    if not set(_SIZE.findall(reference)) <= set(_SIZE.findall(_name(name))):
        return False
    query, known = _terms(reference), _terms(name)
    unknown = query - known
    if len(query) == 1:
        return _near_word(next(iter(query)), _family(name))
    if not query & known or len(unknown) != 1:
        return False
    extra = known - query
    return any(_near_word(next(iter(unknown)), word) for word in extra)


def _matches_name(name: str, reference: str) -> bool:
    requested_sizes = set(_SIZE.findall(reference))
    if not requested_sizes <= set(_SIZE.findall(name)):
        return False
    if _contains(name, reference):
        return True
    if any(marker in reference.split() for marker in ("com", "sem")):
        return False
    terms = _terms(reference)
    return bool(terms) and terms <= _terms(name)


def _family(name: str) -> str:
    words = _SIZE.sub("", _name(name)).split()
    if not words:
        return _name(name)
    if words[:2] == ["pen", "drive"]:
        return "pen drive"
    if words[:2] == ["cabo", "de"]:
        return " ".join(words[:3])
    if words[0] == "cabo" and len(words) > 1 and words[1] not in {"com", "sem"}:
        return " ".join(words[:2])
    return words[0]


def related_family(products: list[Product], reference: str) -> list[Product]:
    family = _family(reference)
    return [product for product in products if _family(product.nome) == family]


def size_label(size: str) -> str:
    quantity, unit = size.split()
    labels = {"centimetros": "centímetros", "milimetros": "milímetros", "gb": "GB", "tb": "TB"}
    return f"{quantity} {labels.get(unit, unit)}"


def variant_scope(
    products: list[Product], previous_code: str | None, previous_term: str | None
) -> tuple[str, list[Product]]:
    if previous_code:
        previous = next((product for product in products if product.codigo == previous_code), None)
        if previous is None:
            raise CatalogLookupError(
                "O produto anterior não aparece no catálogo atual. Qual item você procura?"
            )
        family = _family(previous.nome)
        return family, [
            product
            for product in products
            if _normalize(product.categoria) == _normalize(previous.categoria)
            and _family(product.nome) == family
        ]
    if previous_term:
        options = filter_catalog(products, previous_term, None)
        families = {_family(product.nome) for product in options}
        label = next(iter(families)) if len(families) == 1 else previous_term
        return label, options
    raise CatalogLookupError("De qual produto ou categoria você quer consultar essa variante?")


def matches_variant(product: Product, characteristic: str) -> bool:
    name = _name(product.nome)
    qualifier = _name(characteristic)
    if _SIZE.fullmatch(qualifier):
        return qualifier in _SIZE.findall(name)
    return _matches_name(name, qualifier)


def variant_description(characteristic: str) -> str:
    if _SIZE.fullmatch(characteristic):
        return f"de {size_label(characteristic)}"
    if characteristic.startswith(("com ", "sem ")):
        return characteristic
    return f"com a característica “{characteristic}”"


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


def grounded_variant(question: str, term: str | None) -> str | None:
    normalized = _normalize(question)
    for characteristic in ("com fio", "sem fio"):
        if _contains(normalized, characteristic):
            return characteristic
    if term and grounded_term(question, term):
        return re.sub(r"^(?:em |de |com )", "", _name(term)) or None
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
