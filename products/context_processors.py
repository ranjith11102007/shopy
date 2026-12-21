"""Small template context helpers used by the marketplace navigation."""

from django.db.models import Count, Q

from .models import Category


def marketplace_categories(request):
    """Expose real categories to every page for the header category rail.

    This deliberately adds no new database field and no migration. The rail is
    built from the same catalogue categories used elsewhere on the site, with
    a live count of their active products for the mega menu.
    """
    categories = Category.objects.annotate(
        active_product_count=Count(
            "products",
            filter=Q(products__is_active=True),
        )
    ).order_by("name")
    return {"marketplace_categories": list(categories)}
