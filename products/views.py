"""Catalogue views for SHOPY."""

from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, render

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

    products = products.order_by(*SORT_OPTIONS[sort])

    categories = _categories_with_counts()
    paginator = Paginator(products, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))
    page_range = paginator.get_elided_page_range(page_obj.number)

    has_filters = bool(query or category_slug or sort != "newest")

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

    return render(
        request,
        "products/product_detail.html",
        {
            "product": product,
            "related_products": related_products,
        },
    )
