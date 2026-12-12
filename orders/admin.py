"""Admin management for SHOPY orders."""

from django.contrib import admin
from django.db.models import Sum

from .models import (
    Order,
    OrderItem,
    PaymentAttempt,
    PaymentWebhookEvent,
)


class PaymentAttemptInline(admin.TabularInline):
    """Read-only history of gateway payment attempts for an order."""

    model = PaymentAttempt
    extra = 0
    can_delete = False
    fields = (
        "provider",
        "gateway_order_id",
        "gateway_payment_id",
        "amount",
        "currency",
        "status",
        "signature_verified",
        "failure_code",
        "created_at",
    )
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class OrderItemInline(admin.TabularInline):
    """Read-only purchase-time snapshots shown inside an order."""

    model = OrderItem
    extra = 0
    can_delete = False
    fields = (
        "product",
        "product_name",
        "product_price",
        "quantity",
        "line_total",
    )
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    """Order administration with protected historical financial data."""

    list_display = (
        "order_number",
        "full_name",
        "email",
        "status",
        "payment_status",
        "total_amount",
        "item_units",
        "created_at",
    )
    list_filter = (
        "status",
        "payment_status",
        ("created_at", admin.DateFieldListFilter),
        "country",
    )
    search_fields = (
        "order_number",
        "full_name",
        "email",
        "phone_number",
        "user__username",
        "user__email",
    )
    ordering = ("-created_at", "-pk")
    date_hierarchy = "created_at"
    list_per_page = 25
    list_select_related = ("user",)
    actions = None
    inlines = (OrderItemInline, PaymentAttemptInline)

    fieldsets = (
        (
            "Order",
            {
                "fields": (
                    "order_number",
                    "user",
                    "status",
                    "payment_status",
                    "created_at",
                    "updated_at",
                )
            },
        ),
        (
            "Customer",
            {"fields": ("full_name", "email", "phone_number")},
        ),
        (
            "Shipping address",
            {
                "fields": (
                    "address_line_1",
                    "address_line_2",
                    "city",
                    "state",
                    "postal_code",
                    "country",
                )
            },
        ),
        (
            "Totals",
            {"fields": ("subtotal", "total_amount")},
        ),
    )

    readonly_fields = (
        "order_number",
        "user",
        "payment_status",
        "full_name",
        "email",
        "phone_number",
        "address_line_1",
        "address_line_2",
        "city",
        "state",
        "postal_code",
        "country",
        "subtotal",
        "total_amount",
        "created_at",
        "updated_at",
    )

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return queryset.annotate(purchased_units=Sum("items__quantity"))

    @admin.display(description="Units", ordering="purchased_units")
    def item_units(self, obj):
        return obj.purchased_units or 0

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    """Standalone, read-only view of order-item snapshots."""

    list_display = (
        "order",
        "product_name",
        "product_price",
        "quantity",
        "line_total",
        "created_at",
    )
    list_filter = (
        "order__status",
        ("created_at", admin.DateFieldListFilter),
    )
    search_fields = (
        "order__order_number",
        "order__email",
        "product_name",
    )
    readonly_fields = (
        "order",
        "product",
        "product_name",
        "product_price",
        "quantity",
        "line_total",
        "created_at",
    )
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PaymentAttempt)
class PaymentAttemptAdmin(admin.ModelAdmin):
    """Read-only payment-attempt visibility without any payment secrets."""

    list_display = (
        "order",
        "provider",
        "gateway_order_id",
        "gateway_payment_id",
        "amount",
        "currency",
        "status",
        "signature_verified",
        "created_at",
    )
    list_filter = (
        "status",
        "provider",
        "signature_verified",
        "currency",
        ("created_at", admin.DateFieldListFilter),
    )
    search_fields = (
        "order__order_number",
        "gateway_order_id",
        "gateway_payment_id",
        "order__email",
    )
    ordering = ("-created_at", "-pk")
    date_hierarchy = "created_at"
    list_per_page = 25
    list_select_related = ("order",)
    actions = None

    fieldsets = (
        (
            "Attempt",
            {
                "fields": (
                    "order",
                    "provider",
                    "status",
                    "signature_verified",
                    "is_test_mode",
                    "created_at",
                    "updated_at",
                    "verified_at",
                )
            },
        ),
        (
            "Gateway identifiers",
            {
                "fields": (
                    "gateway_order_id",
                    "gateway_payment_id",
                )
            },
        ),
        (
            "Financial details",
            {
                "fields": (
                    "amount",
                    "currency",
                )
            },
        ),
        (
            "Failure details",
            {
                "fields": (
                    "failure_code",
                    "failure_description",
                )
            },
        ),
    )

    readonly_fields = (
        "order",
        "provider",
        "gateway_order_id",
        "gateway_payment_id",
        "amount",
        "currency",
        "status",
        "signature_verified",
        "failure_code",
        "failure_description",
        "is_test_mode",
        "verified_at",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PaymentWebhookEvent)
class PaymentWebhookEventAdmin(admin.ModelAdmin):
    """Read-only audit trail of verified webhook event IDs."""

    list_display = (
        "event_id",
        "event_type",
        "gateway_order_id",
        "gateway_payment_id",
        "processed",
        "note",
        "created_at",
    )
    list_filter = (
        "event_type",
        "processed",
        ("created_at", admin.DateFieldListFilter),
    )
    search_fields = (
        "event_id",
        "gateway_order_id",
        "gateway_payment_id",
    )
    ordering = ("-created_at", "-pk")
    date_hierarchy = "created_at"
    list_per_page = 25
    actions = None

    fields = (
        "event_id",
        "event_type",
        "gateway_order_id",
        "gateway_payment_id",
        "processed",
        "note",
        "created_at",
    )
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
