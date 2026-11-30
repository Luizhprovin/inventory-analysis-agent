import re
import unicodedata
from dataclasses import dataclass

from .models import Product
from .stock_filters import StockFilter, parse_stock_filter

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


_LIST_PREFIX = re.compile(r"^(?:e )?(?:quais|liste|listar|mostre|mostrar|quero ver|os|as)\b")
_COLLECTIVE = re.compile(
    r"\b(?:quais|liste|listar|mostre|mostrar|produtos|itens|desses|dessas|"
    r"os|as|estao|esgotados|esgotadas|disponiveis)\b"
)
_GLOBAL_SCOPE = re.compile(
    r"\b(?:catalogo (?:todo|inteiro|geral)|todo o catalogo|"
    r"todas as categorias|todos os (?:itens|produtos))\b"
)
_SCOPE_FILLER = frozenset(
    "a as o os de do da dos das no na nos nas em e ou que quais tem temos existem estao "
    "esta sao ha so apenas somente me por favor todos todas todo toda geral inteiro inteira "
    "categoria categorias catalogo produto produtos item itens tipos modelos deles delas "
    "desses dessas dentre entre estes estas esses essas nessa nesta dessa desta lista agora".split()
)


@dataclass(frozen=True)
class CatalogRequest:
    term: str | None
    stock_filter: StockFilter | None
    filter_only: bool


def catalog_request(
    question: str, reference: str | None, previous_term: str | None
) -> CatalogRequest:
    text = _normalize(question)
    stock_filter, remaining = parse_stock_filter(text)
    list_prefix = _LIST_PREFIX.match(remaining)
    subject = remaining[list_prefix.end() :] if list_prefix else remaining
    words = subject.split()
    significant = [i for i, word in enumerate(words) if word not in _SCOPE_FILLER]
    if not significant:
        collective = bool(stock_filter and _COLLECTIVE.search(text))
        inherit = collective and not _GLOBAL_SCOPE.search(text)
        return CatalogRequest(previous_term if inherit else None, stock_filter, collective)

    term = grounded_term(remaining, reference)
    if not term and list_prefix:
        literal = " ".join(words[significant[0] : significant[-1] + 1])
        if len(literal) <= 120:
            term = literal
    return CatalogRequest(term, stock_filter, False)


def filter_catalog(
    products: list[Product], term: str | None, stock_filter: StockFilter | None
) -> list[Product]:
    candidates = products
    if term:
        query = _name(term)
        if re.fullmatch(r"prd [0-9]+", query):
            candidates = [p for p in products if p.codigo.casefold() == term.strip().casefold()]
        else:
            candidates = [
                p
                for p in products
                if _matches_name(_name(p.nome), query) or _matches_name(_name(p.categoria), query)
            ]
            if not candidates:
                candidates = [
                    p
                    for p in products
                    if _matches_spelling(p.nome, query) or _matches_spelling(p.categoria, query)
                ]
    if stock_filter is None:
        return candidates
    return [p for p in candidates if stock_filter.matches(p)]
