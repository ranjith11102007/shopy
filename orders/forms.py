"""Shipping-details form for the SHOPY checkout."""

import re

from django import forms

INPUT_CLASS = "form-input"

PHONE_ALLOWED = re.compile(r"^\+?[0-9()\-\s]+$")
POSTAL_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 \-]{1,10}[A-Za-z0-9]$")


PAYMENT_METHOD_CHOICES = [
    ("razorpay", "Pay online (Razorpay - Test Mode)"),
    ("cod", "Cash on delivery"),
]


class CheckoutForm(forms.Form):
    """Collect the minimum shipping information needed to fulfil an order."""

    full_name = forms.CharField(
        label="Full name",
        max_length=120,
        widget=forms.TextInput(
            attrs={
                "class": INPUT_CLASS,
                "autocomplete": "name",
                "placeholder": "e.g. Alex Morgan",
                "autofocus": True,
            }
        ),
    )
    email = forms.EmailField(
        label="Email address",
        max_length=254,
        widget=forms.EmailInput(
            attrs={
                "class": INPUT_CLASS,
                "autocomplete": "email",
                "placeholder": "you@example.com",
            }
        ),
    )
    phone_number = forms.CharField(
        label="Phone number",
        max_length=20,
        help_text="7–15 digits. Spaces, brackets and a leading + are accepted.",
        widget=forms.TextInput(
            attrs={
                "class": INPUT_CLASS,
                "autocomplete": "tel",
                "inputmode": "tel",
                "placeholder": "+91 98765 43210",
            }
        ),
    )
    address_line_1 = forms.CharField(
        label="Address line 1",
        max_length=200,
        widget=forms.TextInput(
            attrs={
                "class": INPUT_CLASS,
                "autocomplete": "address-line1",
                "placeholder": "House number and street",
            }
        ),
    )
    address_line_2 = forms.CharField(
        label="Address line 2 (optional)",
        max_length=200,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": INPUT_CLASS,
                "autocomplete": "address-line2",
                "placeholder": "Apartment, suite or landmark",
            }
        ),
    )
    city = forms.CharField(
        label="City",
        max_length=100,
        widget=forms.TextInput(
            attrs={
                "class": INPUT_CLASS,
                "autocomplete": "address-level2",
                "placeholder": "City",
            }
        ),
    )
    state = forms.CharField(
        label="State or province",
        max_length=100,
        widget=forms.TextInput(
            attrs={
                "class": INPUT_CLASS,
                "autocomplete": "address-level1",
                "placeholder": "State or province",
            }
        ),
    )
    postal_code = forms.CharField(
        label="Postal code",
        max_length=12,
        help_text="3–12 letters, numbers, spaces or hyphens.",
        widget=forms.TextInput(
            attrs={
                "class": INPUT_CLASS,
                "autocomplete": "postal-code",
                "placeholder": "Postal or ZIP code",
            }
        ),
    )
    country = forms.CharField(
        label="Country",
        max_length=100,
        widget=forms.TextInput(
            attrs={
                "class": INPUT_CLASS,
                "autocomplete": "country-name",
                "placeholder": "Country",
            }
        ),
    )
    payment_method = forms.ChoiceField(
        label="Payment method",
        choices=PAYMENT_METHOD_CHOICES,
        initial="razorpay",
        required=False,
        widget=forms.RadioSelect(
            attrs={"class": "form-radio"}
        ),
    )

    def clean_payment_method(self):
        value = (self.cleaned_data.get("payment_method") or "razorpay").strip()
        valid = {choice for choice, _ in PAYMENT_METHOD_CHOICES}
        if value not in valid:
            raise forms.ValidationError("Select a valid payment method.")
        return value

    def clean_full_name(self):
        value = self.cleaned_data["full_name"].strip()
        if len(value) < 2:
            raise forms.ValidationError("Enter your full name.")
        return value

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean_phone_number(self):
        value = self.cleaned_data["phone_number"].strip()
        if not PHONE_ALLOWED.fullmatch(value):
            raise forms.ValidationError(
                "Enter a valid phone number using digits, spaces, brackets, "
                "hyphens and an optional leading +."
            )
        digits = re.sub(r"\D", "", value)
        if not 7 <= len(digits) <= 15:
            raise forms.ValidationError(
                "Enter a phone number with between 7 and 15 digits."
            )
        return value

    def clean_address_line_1(self):
        value = self.cleaned_data["address_line_1"].strip()
        if len(value) < 3:
            raise forms.ValidationError("Enter your street address.")
        return value

    def clean_address_line_2(self):
        return self.cleaned_data["address_line_2"].strip()

    def clean_city(self):
        value = self.cleaned_data["city"].strip()
        if len(value) < 2:
            raise forms.ValidationError("Enter your city.")
        return value

    def clean_state(self):
        value = self.cleaned_data["state"].strip()
        if len(value) < 2:
            raise forms.ValidationError("Enter your state or province.")
        return value

    def clean_postal_code(self):
        value = self.cleaned_data["postal_code"].strip()
        if not POSTAL_PATTERN.fullmatch(value):
            raise forms.ValidationError(
                "Enter a valid postal code of 3–12 letters, numbers, spaces "
                "or hyphens."
            )
        return value

    def clean_country(self):
        value = self.cleaned_data["country"].strip()
        if len(value) < 2:
            raise forms.ValidationError("Enter your country.")
        return value
