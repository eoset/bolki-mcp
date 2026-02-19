"""
Systembolaget API MCP Server.

Exposes the Swedish Systembolaget product search API as an MCP tool
with configurable launch date range and optional query parameters.
Filtering and formatting (e.g. beer list) are done inside the server
so the client does not need to run parsing scripts.
"""

import os
from urllib.parse import urlencode

import httpx
from fastmcp import FastMCP

BASE_URL = "https://api-extern.systembolaget.se/sb-api-ecommerce/v1/productsearch/search"
HEADER_KEY = "Ocp-Apim-Subscription-Key"
ENV_KEY = "SYSTEMBOLAGET_SUBSCRIPTION_KEY"

# Systembolaget top-level category for beer (same as CategoryLevel1 == "öl" elsewhere).
BEER_CATEGORY_LEVEL1 = "öl"

# Product keys to keep in trimmed response (small payload, no parsing needed).
TRIM_PRODUCT_KEYS = (
    "productId",
    "productNumber",
    "productNameBold",
    "productNameThin",
    "producerName",
    "price",
    "volume",
    "volumeText",
    "alcoholPercentage",
    "country",
    "categoryLevel1",
    "customCategoryTitle",
    "assortmentText",
    "productLaunchDate",
    "taste",
    "usage",
    "vintage",
)

mcp = FastMCP(name="Systembolaget")


def _trim_product(p: dict) -> dict:
    """Return a product with only the most useful fields."""
    return {k: p.get(k) for k in TRIM_PRODUCT_KEYS if k in p}


def _trim_response(data: dict) -> dict:
    """Return a small response: minimal metadata + trimmed products (no filters)."""
    meta = data.get("metadata") or {}
    return {
        "metadata": {
            "docCount": meta.get("docCount"),
            "totalPages": meta.get("totalPages"),
            "nextPage": meta.get("nextPage"),
            "previousPage": meta.get("previousPage"),
        },
        "products": [_trim_product(p) for p in data.get("products") or []],
    }


def _fetch_search(
    launch_date_min: str,
    launch_date_max: str,
    page: int = 1,
    size: int = 100,
    sort_by: str = "Score",
    sort_direction: str = "Ascending",
    assortment_text: str = "Tillfälligt sortiment",
) -> dict:
    """Call the API and return raw JSON. Raises if API key missing or request fails."""
    key = os.environ.get(ENV_KEY)
    if not key:
        raise RuntimeError(
            f"Missing {ENV_KEY} environment variable. "
            "Set it to your Systembolaget API subscription key (Ocp-Apim-Subscription-Key)."
        )
    params = {
        "page": page,
        "size": size,
        "sortBy": sort_by,
        "sortDirection": sort_direction,
        "productLaunch.min": launch_date_min,
        "productLaunch.max": launch_date_max,
        "assortmentText": assortment_text,
    }
    url = f"{BASE_URL}?{urlencode(params)}"
    with httpx.Client() as client:
        response = client.get(
            url,
            headers={HEADER_KEY: key},
            timeout=30.0,
        )
        response.raise_for_status()
        return response.json()


def _fetch_all_pages(
    launch_date_min: str,
    launch_date_max: str,
    size: int = 100,
    sort_by: str = "Score",
    sort_direction: str = "Ascending",
    assortment_text: str = "Tillfälligt sortiment",
) -> dict:
    """Fetch all pages from the search API and return a single combined response."""
    data1 = _fetch_search(
        launch_date_min=launch_date_min,
        launch_date_max=launch_date_max,
        page=1,
        size=size,
        sort_by=sort_by,
        sort_direction=sort_direction,
        assortment_text=assortment_text,
    )
    products = list(data1.get("products") or [])
    meta = (data1.get("metadata") or {}).copy()
    total_pages = meta.get("totalPages") or 1

    for pagenum in range(2, total_pages + 1):
        next_data = _fetch_search(
            launch_date_min=launch_date_min,
            launch_date_max=launch_date_max,
            page=pagenum,
            size=size,
            sort_by=sort_by,
            sort_direction=sort_direction,
            assortment_text=assortment_text,
        )
        products.extend(next_data.get("products") or [])

    meta["docCount"] = len(products)
    meta["fullAssortmentDocCount"] = len(products)
    meta["totalPages"] = 1
    meta["nextPage"] = -1
    meta["previousPage"] = -1

    return {
        "metadata": meta,
        "products": products,
        "suggestedProducts": data1.get("suggestedProducts") or [],
        "filters": data1.get("filters") or [],
        "filterMenuItems": data1.get("filterMenuItems") or [],
        "trackingUrlParameters": data1.get("trackingUrlParameters") or "",
    }


@mcp.tool
def search_products(
    launch_date_min: str,
    launch_date_max: str,
    size: int = 100,
    sort_by: str = "Score",
    sort_direction: str = "Ascending",
    assortment_text: str = "Tillfälligt sortiment",
    full_response: bool = False,
) -> dict:
    """
    Search Systembolaget (Swedish liquor store) products by product launch date range.
    Fetches all pages automatically and returns the combined result.

    Returns products that have a launch date between launch_date_min and launch_date_max.
    By default returns a compact response (metadata + key product fields only). Set
    full_response=True to get the complete API-style response (all fields, filters, etc.).

    Args:
        launch_date_min: Start of launch date range (YYYY-MM-DD). Maps to productLaunch.min.
        launch_date_max: End of launch date range (YYYY-MM-DD). Maps to productLaunch.max.
        size: Page size used when fetching (default 100). All pages are fetched automatically.
        sort_by: Sort field (e.g. "Score"). Default "Score".
        sort_direction: "Ascending" or "Descending". Default "Ascending".
        assortment_text: Assortment filter (e.g. "Tillfälligt sortiment"). Default "Tillfälligt sortiment".
        full_response: If False (default), return only metadata and key product fields for speed.
            If True, return the full response structure (all fields, filters, etc.).

    Returns:
        By default: metadata (docCount, totalPages, nextPage, previousPage) and products
        with productId, productNameBold, productNameThin, producerName, price, volume,
        volumeText, alcoholPercentage, country, categoryLevel1, customCategoryTitle,
        assortmentText, productLaunchDate, taste, usage, vintage. If full_response=True,
        the complete response with all products and filters is returned.
    """
    data = _fetch_all_pages(
        launch_date_min=launch_date_min,
        launch_date_max=launch_date_max,
        size=size,
        sort_by=sort_by,
        sort_direction=sort_direction,
        assortment_text=assortment_text,
    )

    if full_response:
        return data
    return _trim_response(data)


@mcp.tool
def list_products_formatted(
    launch_date_min: str,
    launch_date_max: str,
    product_filter: str = "beer",
    size: int = 100,
    sort_by: str = "Score",
    sort_direction: str = "Ascending",
    assortment_text: str = "Tillfälligt sortiment",
) -> list[str]:
    """
    Search products by launch date and return a ready-to-use list of formatted lines.
    All filtering and formatting is done inside the MCP (no client-side parsing needed).
    Fetches all pages automatically so the list is complete.

    Use product_filter="beer" to get only products where CategoryLevel1 is "Öl", or
    product_filter="all" to get every product in the same format. Each line is
    "Product Name — volume, alcohol%".

    Args:
        launch_date_min: Start of launch date range (YYYY-MM-DD).
        launch_date_max: End of launch date range (YYYY-MM-DD).
        product_filter: "beer" (default) returns only products with CategoryLevel1 "Öl";
            "all" returns every product.
        size: Page size when fetching (default 100). All pages are fetched automatically.
        sort_by: Sort field. Default "Score".
        sort_direction: "Ascending" or "Descending". Default "Ascending".
        assortment_text: Assortment filter. Default "Tillfälligt sortiment".

    Returns:
        Sorted unique list of strings, e.g. ["Vreta klosters Våröl — 330 ml, 5.6%", ...].
    """
    data = _fetch_all_pages(
        launch_date_min=launch_date_min,
        launch_date_max=launch_date_max,
        size=size,
        sort_by=sort_by,
        sort_direction=sort_direction,
        assortment_text=assortment_text,
    )
    products = data.get("products") or []

    if (product_filter or "").strip().lower() == "all":
        selected = products
    else:
        # Same as elsewhere: CategoryLevel1.ToLower() == "öl"
        selected = [
            p for p in products
            if (p.get("categoryLevel1") or "").strip().lower() == BEER_CATEGORY_LEVEL1
        ]

    lines = []
    for p in selected:
        name = ((p.get("productNameBold") or "") + " " + (p.get("productNameThin") or "")).strip()
        vol = (p.get("volumeText") or "").strip()
        alc = p.get("alcoholPercentage")
        mid = f"{vol}, " if vol else ""
        alc_str = f"{alc}%" if alc is not None else ""
        line = f"{name} — {mid}{alc_str}".rstrip(" ,")
        lines.append(line)

    return sorted(set(lines))


if __name__ == "__main__":
    mcp.run()
