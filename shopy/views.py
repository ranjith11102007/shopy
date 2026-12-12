"""Public views for the SHOPY project."""

from django.db.models import Count, Q
from django.shortcuts import render

from products.models import Category, Product


def home(request):
    """Render the SHOPY storefront with real catalogue data."""
    categories = list(
        Category.objects.annotate(
            active_product_count=Count(
                "products",
                filter=Q(products__is_active=True),
            )
        ).order_by("name")
    )

    active_products = Product.objects.filter(is_active=True).select_related(
        "category"
    )
    featured_products = active_products.filter(stock_quantity__gt=0).order_by(
        "-created_at"
    )[:4]
    latest_products = active_products.order_by("-created_at")[:8]

    context = {
        "categories": categories,
        "featured_products": featured_products,
        "latest_products": latest_products,
        "total_products": active_products.count(),
        "category_count": len(categories),
    }
    return render(request, "pages/home.html", context)


def handler404(request, exception):
    """Render a branded page for unknown URLs."""
    return render(request, "errors/404.html", status=404)


def handler500(request):
    """Render a branded page for server errors."""
    return render(request, "errors/500.html", status=500)
