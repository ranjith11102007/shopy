"""Forms for the catalogue, including admin image validation."""

from django import forms

from .models import Product


class ProductAdminForm(forms.ModelForm):
    """Admin product form.

    The model field validator performs full content, format, dimension and
    size checks; this form keeps the image optional for products without art.
    """

    class Meta:
        model = Product
        fields = "__all__"
