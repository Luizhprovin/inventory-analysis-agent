import re
from collections.abc import Callable
from dataclasses import dataclass

from .models import InventoryStatus, Product


@dataclass(frozen=True)
class StockRule:
    pattern: str
    description: str
    exclusion: str
    matches: Callable[[Product], bool]


_RULES = {
    "low": StockRule(
        r"(?:(?:(?:com|em) (?:o )?)?estoque baixo|baixo estoque)",
        "com estoque baixo",
        "fora da classificação de estoque baixo (acima do mínimo ou esgotados)",
        lambda p: p.situacao == InventoryStatus.BAIXO,
    ),
    "empty": StockRule(
        r"esgotad[oa]s?|zerad[oa]s?|sem estoque",
        "sem unidades em estoque",
        "com unidades em estoque",
        lambda p: p.quantidade_atual == 0,
    ),
    "below": StockRule(
        r"(?:(?:com (?:o )?)?estoque )?abaixo do minimo",
        "abaixo do mínimo",
        "no mínimo ou acima dele",
        lambda p: p.quantidade_atual < p.estoque_minimo,
    ),
    "above": StockRule(
        r"(?:(?:com (?:o )?)?estoque )?acima do minimo|(?:com )?estoque (?:adequado|suficiente)",
        "acima do mínimo",
        "no mínimo ou abaixo dele",
        lambda p: p.quantidade_atual > p.estoque_minimo,
    ),
    "replenish": StockRule(
        r"(?:(?:precisam?|necessitam?) (?:de )?)?(?:reposicao|repor)",
        "que precisam de reposição",
        "que dispensam reposição",
        lambda p: p.situacao != InventoryStatus.DISPONIVEL,
    ),
    "available": StockRule(
        r"disponive(?:l|is)|(?:com|em) estoque",
        "com unidades em estoque",
        "sem unidades em estoque",
        lambda p: p.quantidade_atual > 0,
    ),
}

_NEGATION = r"(?P<negative>nao(?: mostre| liste| inclua)?|nem|exceto|menos|excluindo|sem incluir) "
_LINK = r"(?:(?:os|as|que|estao|esta|estejam|sejam|ficam|tem|tenham|o) )*"
_PATTERN = re.compile(
    rf"\b(?:{_NEGATION})?{_LINK}"
    + "(?:"
    + "|".join(f"(?P<{key}>{rule.pattern})" for key, rule in _RULES.items())
    + r")\b"
)


@dataclass(frozen=True)
class StockTest:
    rule: StockRule
    negative: bool

    def matches(self, product: Product) -> bool:
        return self.rule.matches(product) != self.negative

    @property
    def description(self) -> str:
        return self.rule.exclusion if self.negative else self.rule.description


@dataclass
class StockFilter:
    alternatives: list[list[StockTest]]

    def matches(self, product: Product) -> bool:
        return any(all(test.matches(product) for test in group) for group in self.alternatives)

    @property
    def description(self) -> str:
        return " ou ".join(" e ".join(test.description for test in g) for g in self.alternatives)


def parse_stock_filter(text: str) -> tuple[StockFilter | None, str]:
    """Extrai os critérios e devolve o texto normalizado que ainda identifica a busca."""
    groups: list[list[StockTest]] = []
    previous_end = 0
    for match in _PATTERN.finditer(text):
        rule = _RULES[match.lastgroup]
        test = StockTest(rule, bool(match["negative"]))
        connector = text[previous_end : match.start()].strip()
        # Uma enumeração como “estoque baixo e esgotados” reúne duas situações exclusivas.
        enumerates_statuses = (
            groups
            and connector == "e"
            and not test.negative
            and not groups[-1][-1].negative
            and {groups[-1][-1].rule, rule} == {_RULES["low"], _RULES["empty"]}
        )
        if not groups or connector == "ou" or enumerates_statuses:
            groups.append([])
        groups[-1].append(test)
        previous_end = match.end()
    return (StockFilter(groups) if groups else None), " ".join(_PATTERN.sub(" ", text).split())
