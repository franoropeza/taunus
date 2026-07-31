import re
from collections.abc import Mapping, Sequence
from typing import Final


STOP_WORDS: Final[frozenset[str]] = frozenset(
    {"ford", "taunus", "como", "para", "donde", "cual", "cuales", "pieza", "repuesto"}
)
DEFAULT_CATALOG_LIMIT: Final[int] = 35
DEFAULT_CATALOG_MAX_CHARS: Final[int] = 8_000
DESCRIPTION_MAX_CHARS: Final[int] = 130


def build_catalog_context(
    catalog_data: Sequence[Mapping[str, str]] | None,
    query: str,
    *,
    limit: int = DEFAULT_CATALOG_LIMIT,
    max_chars: int = DEFAULT_CATALOG_MAX_CHARS,
) -> str:
    if not catalog_data:
        return "[]"

    terms = _query_terms(query)
    ranked_items = sorted(
        catalog_data,
        key=lambda item: _catalog_score(item, terms),
        reverse=True,
    )
    selected_items = _items_with_signal(ranked_items, terms, limit)
    return _format_catalog_items(selected_items, max_chars)


def _query_terms(query: str) -> frozenset[str]:
    return frozenset(
        term
        for term in re.findall(r"\w+", query.lower())
        if len(term) > 2 and term not in STOP_WORDS
    )


def _catalog_score(item: Mapping[str, str], terms: frozenset[str]) -> int:
    if not terms:
        return 0

    searchable_text = " ".join(
        [
            item.get("codigo", ""),
            item.get("nombre", ""),
            item.get("pagina", ""),
            item.get("descripcion_visual", ""),
        ]
    ).lower()
    return sum(searchable_text.count(term) for term in terms)


def _items_with_signal(
    ranked_items: Sequence[Mapping[str, str]],
    terms: frozenset[str],
    limit: int,
) -> list[Mapping[str, str]]:
    if not terms:
        return list(ranked_items[:limit])

    matching_items = [item for item in ranked_items if _catalog_score(item, terms) > 0]
    if matching_items:
        return matching_items[:limit]
    return list(ranked_items[:limit])


def _format_catalog_items(items: Sequence[Mapping[str, str]], max_chars: int) -> str:
    lines = ["codigo | nombre | pagina | descripcion_visual"]
    for item in items:
        description = item.get("descripcion_visual", "")[:DESCRIPTION_MAX_CHARS].strip()
        lines.append(
            " | ".join(
                [
                    item.get("codigo", ""),
                    item.get("nombre", ""),
                    item.get("pagina", ""),
                    description,
                ]
            )
        )

    result = "\n".join(lines)
    if len(result) <= max_chars:
        return result
    return result[:max_chars].rsplit("\n", 1)[0]
