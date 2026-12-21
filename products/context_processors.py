"""Small template context helpers used by the marketplace navigation."""

from .models import Category


def marketplace_categories(request):
    """Expose real categories to every page for the header category rail.

    This deliberately adds no new database field and no migration. The rail is
    built from the same active catalogue categories used elsewhere on the site.
    """
    return {
        "marketplace_categories": list(Category.objects.order_by("name")),
    }
