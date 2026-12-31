"""Shared product lookup, pack sizing and display for the catalog and checkout."""

import re

from voicecart.domain.models import Product
from voicecart.integrations.ports import CatalogPort
from voicecart.services.intent_service import IntentService


def products_for(catalog: CatalogPort, query: str) -> list[Product]:
    product_ids = [piece.strip() for piece in query.split(",") if piece.strip()]
    if product_ids:
        products = {product.product_id: product for product in catalog.list_products()}
        if all(piece in products for piece in product_ids):
            return [products[piece] for piece in dict.fromkeys(product_ids)]
    return catalog.search(query)


def clean_budget_query(query: str) -> str:
    """Remove command and budget wording while retaining a requested category/item."""
    cleaned = IntentService.without_budget(query)
    cleaned = re.sub(r"₹|\brs\.?\b|\brupees?\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(?:less\s+than|up\s+to)\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(
        r"\b(?:show|find|search|list|give|me|some|all|the|products?|items?|under|below|within|maximum|max|price|cost|for)\b",
        " ", cleaned, flags=re.IGNORECASE,
    )
    return " ".join(cleaned.split())


def package_count_for_weight(product: Product, requested_weight_g: int | None, fallback_count: int) -> int:
    if not requested_weight_g:
        return fallback_count
    if not product.pack_size_g or requested_weight_g % product.pack_size_g:
        return 0
    return requested_weight_g // product.pack_size_g


def product_line(product: Product, language: str) -> str:
    name = product_name(product, language)
    price = f"₹{product.price_inr:,.2f}" if product.price_inr % 1 else f"₹{product.price_inr:,.0f}"
    if product.source == "VoiceCart catalog":
        details = []
        if product.rating is not None:
            details.append(f"★ {product.rating:g}")
        if product.stock is not None:
            stock_text = {
                "te": f"{product.stock} స్టాక్‌లో",
                "hi": f"{product.stock} उपलब्ध",
            }.get(language, f"{product.stock} in stock")
            details.append(stock_text)
        if product.delivery_days is not None:
            delivery_text = {
                "te": f"{product.delivery_days} రోజుల్లో డెలివరీ",
                "hi": f"{product.delivery_days} दिन में डिलीवरी",
            }.get(language, f"{product.delivery_days} day(s) delivery")
            details.append(delivery_text)
        return f"{name} — {price}" + (" | " + " | ".join(details) if details else "")
    details = [product.source]
    if product.rating is not None:
        details.append(f"★ {product.rating:g}")
    if product.availability:
        details.append(product.availability)
    return f"{name} — {price} | " + " | ".join(details)


def product_name(product: Product, language: str) -> str:
    if language == "te":
        return product.name_te
    if language == "hi":
        return product.name_hi or product.name
    return product.name
