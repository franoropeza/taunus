#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "beautifulsoup4>=4.12.0",
#   "requests>=2.31.0",
# ]
# ///
# ----- How to run -----
# uv run scraper_precios.py
# uv run scraper_precios.py --max-pages-juan 3 --output stock_mercado.json

from __future__ import annotations

import argparse
import json
import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final, TypedDict
from urllib.parse import urlencode, urljoin

if TYPE_CHECKING:
    from bs4 import Tag
    from requests import Session


JUAN_URL: Final = "https://juanyjuan.com.ar/products/?search=taunus&page=1&ordering=-id"
JUAN_API_URL: Final = "https://juanyjuan.com.ar/v1/products/2969/"
CIRIGLIANO_URL: Final = (
    "https://ciriglianorepuestos.com.ar/RR/Resultado.asp"
    "?IDModelo=2&DetalleM=TAUNUS&Anio=1979&txtBuscar="
)
USER_AGENT: Final = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0 Safari/537.36 TaunusScraper/1.0"
)
PRICE_PATTERN: Final = re.compile(r"(?:\$|ARS|Precio) ?[\d\.\,]+", re.IGNORECASE)
LOGGER: Final = logging.getLogger("scraper_precios")
JsonScalar = str | int | float | bool | None
JsonValue = JsonScalar | list["JsonValue"] | dict[str, "JsonValue"]


class ProductJson(TypedDict):
    proveedor: str
    nombre_publicacion: str
    precio: str
    link: str


@dataclass(frozen=True, slots=True)
class Product:
    proveedor: str
    nombre_publicacion: str
    precio: str
    link: str

    def to_json(self) -> ProductJson:
        return {
            "proveedor": self.proveedor,
            "nombre_publicacion": self.nombre_publicacion,
            "precio": self.precio,
            "link": self.link,
        }


@dataclass(frozen=True, slots=True)
class ScraperConfig:
    output: Path
    delay_seconds: float
    timeout_seconds: float
    max_pages_juan: int


def build_session() -> Session:
    import requests

    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept": "application/json,text/html;q=0.9,*/*;q=0.8",
            "Accept-Language": "es-AR,es;q=0.9,en;q=0.7",
        },
    )
    return session


def fetch_html(session: Session, url: str, timeout_seconds: float) -> str | None:
    from requests import RequestException

    try:
        response = session.get(url, timeout=timeout_seconds)
        response.raise_for_status()
    except RequestException as exc:
        LOGGER.warning("No se pudo descargar %s: %s", url, exc)
        return None
    return response.text


def fetch_json(session: Session, url: str, timeout_seconds: float) -> JsonValue | None:
    from requests import JSONDecodeError, RequestException

    try:
        response = session.get(url, timeout=timeout_seconds)
        response.raise_for_status()
        payload: JsonValue = response.json()
    except (JSONDecodeError, RequestException) as exc:
        LOGGER.warning("No se pudo descargar JSON desde %s: %s", url, exc)
        return None
    return payload


def clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def extract_price(text: str) -> str:
    match = PRICE_PATTERN.search(clean_text(text))
    if match is None:
        return "Consultar"
    return clean_text(match.group(0).replace("Precio", ""))


def format_centavos(value: JsonValue, currency: JsonValue) -> str:
    if not isinstance(value, int | float):
        return "Consultar"
    amount = value / 100
    integer, decimals = f"{amount:.2f}".split(".")
    grouped = f"{int(integer):,}".replace(",", ".")
    symbol = "$" if currency == "ARS" else f"{currency} "
    return f"{symbol}{grouped},{decimals}"


def absolute_link(base_url: str, element: Tag) -> str:
    link = element.get("href")
    if not isinstance(link, str):
        return base_url
    return urljoin(base_url, link)


def juan_api_url(page: int, limit: int) -> str:
    query = urlencode(
        {
            "search": "taunus",
            "offset": (page - 1) * limit,
            "limit": limit,
            "ordering": "-id",
        },
    )
    return f"{JUAN_API_URL}?{query}"


def parse_juan_products(payload: JsonValue) -> list[Product]:
    products: list[Product] = []
    if not isinstance(payload, dict):
        return products
    raw_objects = payload.get("objects")
    if not isinstance(raw_objects, list):
        return products

    for item in raw_objects:
        if not isinstance(item, dict):
            continue
        title_value = item.get("title")
        if not isinstance(title_value, str):
            continue
        title = clean_text(title_value)
        search_link = f"https://juanyjuan.com.ar/products/?{urlencode({'search': title})}"

        products.append(
            Product(
                proveedor="Juan y Juan",
                nombre_publicacion=title,
                precio=format_centavos(item.get("min_price"), item.get("currency")),
                link=search_link,
            ),
        )

    return products


def parse_cirigliano_products(html: str, page_url: str) -> list[Product]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    products: list[Product] = []

    # Ajustar estos selectores si Cirigliano cambia su tabla/listado HTML.
    links = [
        link
        for link in soup.select("a[href]")
        if str(link.get("href", "")).startswith("Repuesto.asp")
    ]

    for link_node in links:
        link_text = clean_text(link_node.get_text(" ", strip=True))
        if len(link_text) < 3:
            continue
        title = re.split(r"\bModelos:|\bCalidad:|\bPrecio:", link_text, maxsplit=1)[0]

        products.append(
            Product(
                proveedor="Cirigliano Repuestos",
                nombre_publicacion=clean_text(title),
                precio=extract_price(link_text),
                link=absolute_link(page_url, link_node),
            ),
        )

    return products


def scrape_juan(session: Session, config: ScraperConfig) -> list[Product]:
    products: list[Product] = []
    limit = 12
    for page in range(1, config.max_pages_juan + 1):
        payload = fetch_json(session, juan_api_url(page, limit), config.timeout_seconds)
        if payload is None:
            continue

        page_products = parse_juan_products(payload)
        if not page_products:
            break
        products.extend(page_products)
        time.sleep(config.delay_seconds)
    return products


def scrape_cirigliano(session: Session, config: ScraperConfig) -> list[Product]:
    html = fetch_html(session, CIRIGLIANO_URL, config.timeout_seconds)
    if html is None:
        return []
    time.sleep(config.delay_seconds)
    return parse_cirigliano_products(html, CIRIGLIANO_URL)


def deduplicate(products: list[Product]) -> list[Product]:
    seen: set[tuple[str, str, str]] = set()
    unique: list[Product] = []
    for product in products:
        key = (
            product.proveedor,
            product.nombre_publicacion.casefold(),
            product.link,
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(product)
    return unique


def save_products(products: list[Product], output: Path) -> None:
    payload = [product.to_json() for product in products]
    with output.open("w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)
        file.write("\n")


def scrape(config: ScraperConfig) -> list[Product]:
    with build_session() as session:
        products = [
            *scrape_juan(session, config),
            *scrape_cirigliano(session, config),
        ]
    return deduplicate(products)


def parse_args() -> ScraperConfig:
    parser = argparse.ArgumentParser(
        description="Scrapea precios de repuestos Ford Taunus y genera stock_mercado.json.",
    )
    parser.add_argument("--output", default="stock_mercado.json", type=Path)
    parser.add_argument("--delay", default=1.5, type=float)
    parser.add_argument("--timeout", default=20.0, type=float)
    parser.add_argument("--max-pages-juan", default=10, type=int)
    args = parser.parse_args()
    return ScraperConfig(
        output=args.output,
        delay_seconds=args.delay,
        timeout_seconds=args.timeout,
        max_pages_juan=args.max_pages_juan,
    )


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    config = parse_args()
    products = scrape(config)
    save_products(products, config.output)
    LOGGER.info("Se guardaron %s publicaciones en %s", len(products), config.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
