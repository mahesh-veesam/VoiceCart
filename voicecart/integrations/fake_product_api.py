"""Local, API-shaped product catalog backed by a replaceable JSON dataset."""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from voicecart.domain.models import Product


DEFAULT_DATASET = Path(__file__).resolve().parents[2] / "data" / "products.json"
CATEGORY_SEARCH_TERMS = {
    "Dresses": ("कपड़े", "దుస్తులు"),
    "Electronics": ("इलेक्ट्रॉनिक्स", "ఎలక్ట్రానిక్స్"),
    "Groceries": ("किराना", "కిరాణా"),
}


class FakeProductAPI:
    """Small local stand-in for a product REST API.

    The response shape intentionally resembles a paginated API response. Later,
    the dataset loader can be replaced by an HTTP client without changing the
    catalog port consumed by the agents.
    """

    def __init__(self, dataset_path: str | Path = DEFAULT_DATASET):
        self.dataset_path = Path(dataset_path)

    def _read_products(self) -> list[dict[str, Any]]:
        try:
            payload = json.loads(self.dataset_path.read_text(encoding="utf-8"))
        except FileNotFoundError as error:
            raise OSError(f"Product dataset not found: {self.dataset_path}") from error
        except json.JSONDecodeError as error:
            raise ValueError(f"Product dataset is not valid JSON: {self.dataset_path}") from error

        # Accept a plain list as well as common API envelope keys for easy data replacement.
        if isinstance(payload, list):
            products = payload
        elif isinstance(payload, dict):
            products = payload.get("products", payload.get("data", payload.get("items")))
        else:
            products = None
        if not isinstance(products, list) or any(not isinstance(item, dict) for item in products):
            raise ValueError("Dataset must be a product list or an object containing products/data/items.")
        return products

    @staticmethod
    def _normalize(value: str) -> str:
        normalized = value.casefold()
        return "".join(
            character if unicodedata.category(character)[0] in {"L", "N", "M"} or character.isspace() else " "
            for character in normalized
        ).strip()

    def get_products(self, query: str = "", page: int = 1, page_size: int = 50) -> dict[str, Any]:
        """Simulate GET /products?q=... with ranked matching and pagination."""
        products = self._read_products()
        needle = self._normalize(query)
        if needle:
            stop_words = {
                "a", "an", "the", "me", "my", "please", "can", "could", "you", "show",
                "find", "search", "list", "get", "want", "like", "some", "product", "products",
                "item", "items", "for", "of", "to", "is", "are", "under", "below", "within",
            }
            query_tokens = {token for token in needle.split() if len(token) > 1 and token not in stop_words}
            ranked: list[tuple[int, int, dict[str, Any]]] = []
            for product in products:
                aliases = product.get("aliases", [])
                if isinstance(aliases, str):
                    aliases = [aliases]
                tags = product.get("tags", [])
                if isinstance(tags, str):
                    tags = [tags]
                primary_text = " ".join(
                    str(value)
                    for value in (
                        product.get("name", ""),
                        product.get("name_te", ""),
                        product.get("name_hi", ""),
                        product.get("category", ""),
                        *CATEGORY_SEARCH_TERMS.get(str(product.get("category", "")), ()),
                        product.get("subcategory", ""),
                        product.get("brand", ""),
                        *tags,
                        *aliases,
                    )
                    if value
                )
                primary_tokens = set(self._normalize(primary_text).split())
                description_tokens = set(self._normalize(str(product.get("description", ""))).split())
                if not query_tokens:
                    continue

                primary_matches = query_tokens & primary_tokens
                all_primary = query_tokens <= primary_tokens
                all_description = query_tokens <= description_tokens
                normalized_primary = f" {self._normalize(primary_text)} "
                phrase_match = f" {needle} " in normalized_primary

                # Short words such as "pen" must match a product field as a whole
                # word. Descriptions are considered only for a complete multiword
                # phrase/query, so substring matches like "pen" in "ripened" vanish.
                if phrase_match or all_primary:
                    ranked.append((3, len(primary_matches), product))
                elif len(query_tokens) > 1 and all_description:
                    ranked.append((1, len(query_tokens), product))
            ranked.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
            products = [entry[2] for entry in ranked]

        total = len(products)
        safe_page_size = max(1, min(int(page_size), 100))
        safe_page = max(1, int(page))
        start = (safe_page - 1) * safe_page_size
        return {
            "data": products[start : start + safe_page_size],
            "meta": {
                "query": query,
                "page": safe_page,
                "page_size": safe_page_size,
                "total": total,
                "total_pages": (total + safe_page_size - 1) // safe_page_size,
            },
        }

    def get_product(self, product_id: str) -> dict[str, Any] | None:
        """Simulate GET /products/{product_id}."""
        return next(
            (product for product in self._read_products() if str(product.get("id", product.get("product_id", ""))) == product_id),
            None,
        )


class FakeDatasetCatalog:
    """Translate the local fake API responses into the app's catalog contract."""

    def __init__(self, dataset_path: str | Path = DEFAULT_DATASET):
        self.api = FakeProductAPI(dataset_path)

    @staticmethod
    def _to_product(item: dict[str, Any]) -> Product:
        try:
            product_id = item.get("id", item.get("product_id"))
            name = item["name"]
            price = item.get("price_inr", item.get("price"))
            if not product_id or not name or price is None:
                raise ValueError("Each product needs id, name, and price_inr fields.")
            rating = item.get("rating")
            stock = item.get("stock")
            delivery_days = item.get("delivery_days")
            image_url = item.get("image_url") or item.get("image")
            pack_size_g = item.get("pack_size_g")
            if pack_size_g is None:
                match = re.search(r"\b(\d+(?:\.\d+)?)\s*(kg|kgs|kilograms?|g|grams?)\b", name, re.IGNORECASE)
                if match:
                    amount = float(match.group(1))
                    pack_size_g = round(amount * (1000 if match.group(2).lower().startswith("k") else 1))
            if image_url:
                parsed_image_url = urlparse(str(image_url))
                if parsed_image_url.scheme not in {"http", "https"} or not parsed_image_url.netloc:
                    image_url = None
            return Product(
                product_id=str(product_id),
                name=str(name),
                name_te=str(item.get("name_te") or name),
                category=str(item.get("category") or "Other"),
                subcategory=str(item.get("subcategory") or ""),
                price_inr=float(price),
                rating=float(rating) if rating is not None else None,
                stock=int(stock) if stock is not None else None,
                delivery_days=int(delivery_days) if delivery_days is not None else None,
                description=str(item.get("description") or ""),
                source="VoiceCart catalog",
                availability=str(item["availability"]) if item.get("availability") is not None else None,
                name_hi=str(item.get("name_hi") or name),
                image_url=str(image_url) if image_url else None,
                pack_size_g=int(pack_size_g) if pack_size_g is not None else None,
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"Invalid product record: {error}") from error

    def list_products(self) -> list[Product]:
        return [self._to_product(item) for item in self._fetch_all()]

    def search(self, query: str) -> list[Product]:
        return [self._to_product(item) for item in self._fetch_all(query)]

    def _fetch_all(self, query: str = "") -> list[dict[str, Any]]:
        response = self.api.get_products(query=query, page=1, page_size=100)
        items = list(response["data"])
        for page in range(2, response["meta"]["total_pages"] + 1):
            items.extend(self.api.get_products(query=query, page=page, page_size=100)["data"])
        return items

    def get(self, product_id: str) -> Product | None:
        item = self.api.get_product(product_id)
        return self._to_product(item) if item else None
