"""Catalogue views for SHOPY."""

from decimal import Decimal, InvalidOperation

from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from .models import Category, Product

PAGE_SIZE = 9

SORT_OPTIONS = {
    "newest": ("-created_at", "-id"),
    "price_asc": ("price", "name"),
    "price_desc": ("-price", "name"),
}

SORT_LABELS = {
    "newest": "Newest first",
    "price_asc": "Price: low to high",
    "price_desc": "Price: high to low",
}

# Marketplace-style price bands. Values are validated against this mapping, so
# arbitrary user input can never reach the ORM query.
PRICE_BANDS = {
    "under_500": ("Under ₹500", None, Decimal("500")),
    "500_1000": ("₹500 – ₹1,000", Decimal("500"), Decimal("1000")),
    "1000_2000": ("₹1,000 – ₹2,000", Decimal("1000"), Decimal("2000")),
    "over_2000": ("Over ₹2,000", Decimal("2000"), None),
}
PRICE_BAND_CHOICES = [("", "All prices")] + [
    (key, label) for key, (label, _lower, _upper) in PRICE_BANDS.items()
]

# Price inputs are clamped before reaching the ORM. A user can never inject an
# arbitrary expression through min_price / max_price.
MAX_PRICE = Decimal("1000000000")
RECENTLY_VIEWED_KEY = "shopy_recently_viewed"
RECENTLY_VIEWED_LIMIT = 8


def _parse_price(value):
    """Return a safe Decimal for a user supplied price, or ``None``."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        parsed = Decimal(value)
    except (InvalidOperation, ValueError):
        return None
    if not parsed.is_finite() or parsed < 0:
        return None
    return min(parsed, MAX_PRICE)


def _without_param(request_get, key):
    """Build a catalogue URL with one filter removed (and no stale page)."""
    params = request_get.copy()
    for name in (key, "page"):
        if name in params:
            params.pop(name, None)
    query_string = params.urlencode()
    url = reverse("products:product_list")
    return f"{url}?{query_string}" if query_string else url


def _categories_with_counts():
    return Category.objects.annotate(
        active_product_count=Count(
            "products",
            filter=Q(products__is_active=True),
        )
    ).order_by("name")


def product_list(request):
    """Display the active catalogue with search, filtering and sorting."""
    query = request.GET.get("q", "").strip()[:120]
    category_slug = request.GET.get("category", "").strip()
    sort = request.GET.get("sort", "newest")
    if sort not in SORT_OPTIONS:
        sort = "newest"

    products = Product.objects.filter(is_active=True).select_related("category")

    selected_category = None
    category_not_found = False
    if category_slug:
        selected_category = Category.objects.filter(slug=category_slug).first()
        if selected_category:
            products = products.filter(category=selected_category)
        else:
            category_not_found = True
            products = products.none()

    if query:
        products = products.filter(name__icontains=query)

    price_band = request.GET.get("price", "").strip()
    if price_band in PRICE_BANDS:
        _label, lower, upper = PRICE_BANDS[price_band]
        if lower is not None:
            products = products.filter(price__gte=lower)
        if upper is not None:
            products = products.filter(price__lte=upper)
    else:
        price_band = ""

    min_price = _parse_price(request.GET.get("min_price"))
    max_price = _parse_price(request.GET.get("max_price"))
    if min_price is not None and max_price is not None and min_price > max_price:
        min_price, max_price = max_price, min_price
    if min_price is not None:
        products = products.filter(price__gte=min_price)
    if max_price is not None:
        products = products.filter(price__lte=max_price)

    in_stock_only = request.GET.get("in_stock") == "1"
    if in_stock_only:
        products = products.filter(stock_quantity__gt=0)

    products = products.order_by(*SORT_OPTIONS[sort])

    categories = _categories_with_counts()
    paginator = Paginator(products, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))
    page_range = paginator.get_elided_page_range(page_obj.number)

    active_filters = []
    if query:
        active_filters.append(
            {
                "label": "Search",
                "value": query,
                "remove_url": _without_param(request.GET, "q"),
            }
        )
    if selected_category:
        active_filters.append(
            {
                "label": "Category",
                "value": selected_category.name,
                "remove_url": _without_param(request.GET, "category"),
            }
        )
    if price_band:
        active_filters.append(
            {
                "label": "Price",
                "value": PRICE_BANDS[price_band][0],
                "remove_url": _without_param(request.GET, "price"),
            }
        )
    if min_price is not None:
        active_filters.append(
            {
                "label": "Min price",
                "value": str(min_price),
                "remove_url": _without_param(request.GET, "min_price"),
            }
        )
    if max_price is not None:
        active_filters.append(
            {
                "label": "Max price",
                "value": str(max_price),
                "remove_url": _without_param(request.GET, "max_price"),
            }
        )
    if in_stock_only:
        active_filters.append(
            {
                "label": "Availability",
                "value": "In stock",
                "remove_url": _without_param(request.GET, "in_stock"),
            }
        )
    if sort != "newest":
        active_filters.append(
            {
                "label": "Sort",
                "value": SORT_LABELS[sort],
                "remove_url": _without_param(request.GET, "sort"),
            }
        )

    has_filters = bool(active_filters)

    context = {
        "page_obj": page_obj,
        "products": page_obj.object_list,
        "categories": categories,
        "query": query,
        "selected_category": selected_category,
        "selected_category_slug": category_slug,
        "category_not_found": category_not_found,
        "sort": sort,
        "sort_labels": SORT_LABELS,
        "price_band": price_band,
        "price_band_choices": PRICE_BAND_CHOICES,
        "min_price": str(min_price) if min_price is not None else "",
        "max_price": str(max_price) if max_price is not None else "",
        "in_stock_only": in_stock_only,
        "active_filters": active_filters,
        "total_results": paginator.count,
        "has_filters": has_filters,
        "page_range": page_range,
        "ellipsis": Paginator.ELLIPSIS,
    }
    return render(request, "products/product_list.html", context)


def product_detail(request, slug):
    """Display one active product and related products from its category."""
    product = get_object_or_404(
        Product.objects.select_related("category"),
        slug=slug,
        is_active=True,
    )

    related_products = (
        Product.objects.filter(
            is_active=True,
            category=product.category,
        )
        .exclude(pk=product.pk)
        .select_related("category")
        .order_by("-created_at")[:4]
    )

    # Recently viewed is stored in the session only — no model or migration.
    stored_ids = request.session.get(RECENTLY_VIEWED_KEY, [])
    recent_ids = []
    for value in stored_ids:
        if str(value).isdigit() and int(value) != product.pk and int(value) not in recent_ids:
            recent_ids.append(int(value))
    recent_ids = [product.pk] + recent_ids[: RECENTLY_VIEWED_LIMIT - 1]
    request.session[RECENTLY_VIEWED_KEY] = recent_ids

    recent_products = Product.objects.filter(
        pk__in=recent_ids,
        is_active=True,
    ).select_related("category")
    products_by_id = {item.pk: item for item in recent_products}
    recently_viewed_products = [
        products_by_id[pk]
        for pk in recent_ids
        if pk in products_by_id and pk != product.pk
    ][:4]

    return render(
        request,
        "products/product_detail.html",
        {
            "product": product,
            "related_products": related_products,
            "recently_viewed_products": recently_viewed_products,
        },
    )
