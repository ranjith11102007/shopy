"""Forms for the catalogue, including admin image validation."""

from django import forms

from .models import Product
from .zip_import import MAX_ZIP_UPLOAD_BYTES


class ProductAdminForm(forms.ModelForm):
    """Admin product form.

    The model field validator performs full content, format, dimension and
    size checks; this form keeps the image optional for products without art.
    """

    class Meta:
        model = Product
        fields = "__all__"


class ZipImportForm(forms.Form):
    """First step: upload the ZIP for validation and preview."""

    zip_file = forms.FileField(
        label="Products ZIP file",
        help_text=(
            "A .zip containing products.csv, optional categories.csv and optional "
            "image files. Maximum 25 MB."
        ),
    )

    def clean_zip_file(self):
        uploaded = self.cleaned_data["zip_file"]
        if not uploaded.name.lower().endswith(".zip"):
            raise forms.ValidationError("Upload a .zip file.")
        if uploaded.size > MAX_ZIP_UPLOAD_BYTES:
            raise forms.ValidationError("The ZIP file is too large (maximum 25 MB).")
        uploaded.seek(0)
        return uploaded


class ZipImportConfirmForm(forms.Form):
    """Second step: confirm a previously validated and previewed ZIP."""

    token = forms.CharField(widget=forms.HiddenInput())
