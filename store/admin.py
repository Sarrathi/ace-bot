"""
Admin configuration for the store.

Django generates the whole interface from these classes: list views, search,
filters, add/edit forms, permissions and change history.

Note that everything the chatbot says is editable here: promotions, store
policies, shipping rates and occasion mappings are all data. Staff can change
the bot's answers without a developer touching code.
"""

from django.contrib import admin
from django.utils.html import format_html

from .models import (
    Category, StyleTag, Occasion, UserProfile, Product, ProductVariant,
    SizeChart, Cart, CartItem, Order, OrderItem,
    ShippingRate, Promotion, StorePolicy,
    WishlistItem, Review, StockAlert, ProductView,
)

admin.site.site_header = "ACE BOT Administration"
admin.site.site_title = "ACE BOT Admin"
admin.site.index_title = "Fashion E-Commerce Management"


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "size_system", "product_count", "pairing_list")
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name",)
    list_editable = ("size_system",)
    list_filter = ("size_system",)
    filter_horizontal = ("pairs_with",)

    @admin.display(description="Products")
    def product_count(self, obj):
        return obj.products.count()

    @admin.display(description="Pairs with (outfit logic)")
    def pairing_list(self, obj):
        return ", ".join(c.name for c in obj.pairs_with.all()) or "-"


@admin.register(StyleTag)
class StyleTagAdmin(admin.ModelAdmin):
    list_display = ("name", "product_count")
    search_fields = ("name",)

    @admin.display(description="Products")
    def product_count(self, obj):
        return obj.products.count()


@admin.register(Occasion)
class OccasionAdmin(admin.ModelAdmin):
    list_display = ("name", "description", "product_count")
    search_fields = ("name",)

    @admin.display(description="Products")
    def product_count(self, obj):
        return obj.products.count()


class ProductVariantInline(admin.TabularInline):
    model = ProductVariant
    extra = 1


class SizeChartInline(admin.TabularInline):
    model = SizeChart
    extra = 0


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "thumb", "name", "category", "gender", "price", "stock_badge",
        "size_chart_ok", "is_active",
    )
    list_filter = ("category", "gender", "is_active", "style_tags", "occasions")
    search_fields = ("name", "description", "material")
    prepopulated_fields = {"slug": ("name",)}
    list_editable = ("is_active",)
    filter_horizontal = ("style_tags", "occasions")
    inlines = [ProductVariantInline, SizeChartInline]

    @admin.display(description="")
    def thumb(self, obj):
        if obj.photo:
            return format_html(
                '<img src="{}" style="width:42px;height:54px;object-fit:cover;border-radius:6px">',
                obj.photo,
            )
        return format_html('<div style="width:42px;height:54px;border-radius:6px;'
                           'background:#f7dce8"></div>')

    @admin.display(description="Stock")
    def stock_badge(self, obj):
        total = obj.total_stock()
        colour = "green" if total > 10 else "orange" if total > 0 else "red"
        return format_html('<b style="color:{}">{} units</b>', colour, total)

    @admin.display(description="Size chart")
    def size_chart_ok(self, obj):
        """Without a size chart the bot cannot recommend a size for this item."""
        if not obj.category.sized:
            return format_html('<span style="color:#999">n/a</span>')
        if obj.size_chart.exists():
            return format_html('<b style="color:green">&#10003;</b>')
        return format_html('<b style="color:red" title="Bot cannot size this">&times;</b>')


@admin.register(ProductVariant)
class ProductVariantAdmin(admin.ModelAdmin):
    list_display = ("sku", "product", "size", "colour", "stock")
    list_filter = ("size", "colour")
    search_fields = ("sku", "product__name")
    list_editable = ("stock",)


@admin.register(SizeChart)
class SizeChartAdmin(admin.ModelAdmin):
    list_display = ("product", "size", "chest_min_cm", "chest_max_cm",
                    "waist_min_cm", "waist_max_cm", "hip_min_cm", "hip_max_cm")
    list_filter = ("size",)
    search_fields = ("product__name",)


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = (
        "user", "state", "height_cm", "chest_cm", "waist_cm", "hip_cm",
        "preferred_fit", "measurements_ok",
    )
    list_filter = ("preferred_fit", "state")
    search_fields = ("user__username", "user__email")
    filter_horizontal = ("preferred_categories",)

    @admin.display(boolean=True, description="Sizes set")
    def measurements_ok(self, obj):
        return obj.has_measurements


class CartItemInline(admin.TabularInline):
    model = CartItem
    extra = 0


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "item_count", "subtotal", "checked_out", "created_at")
    list_filter = ("checked_out", "created_at")
    inlines = [CartItemInline]


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ("line_total",)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "order_number", "user", "status", "total",
        "courier", "tracking_number", "placed_at",
    )
    list_filter = ("status", "courier", "shipping_state", "placed_at")
    search_fields = ("order_number", "user__username", "tracking_number")
    list_editable = ("status",)
    inlines = [OrderItemInline]
    date_hierarchy = "placed_at"


@admin.register(ShippingRate)
class ShippingRateAdmin(admin.ModelAdmin):
    list_display = ("state", "cost", "min_days", "max_days")
    list_editable = ("cost", "min_days", "max_days")
    search_fields = ("state",)


@admin.register(Promotion)
class PromotionAdmin(admin.ModelAdmin):
    list_display = (
        "code", "title", "percent_off", "starts_on",
        "ends_on", "is_active", "running_now",
    )
    list_filter = ("is_active", "starts_on")
    search_fields = ("code", "title")
    filter_horizontal = ("categories",)
    list_editable = ("is_active",)

    @admin.display(boolean=True, description="Live now")
    def running_now(self, obj):
        return obj.currently_running


@admin.register(StorePolicy)
class StorePolicyAdmin(admin.ModelAdmin):
    list_display = ("question", "topic", "is_active")
    list_filter = ("topic", "is_active")
    search_fields = ("question", "answer")
    list_editable = ("is_active",)


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("product", "user", "stars", "title", "fit_feedback",
                    "is_approved", "created_at")
    list_filter = ("rating", "fit_feedback", "is_approved", "created_at")
    search_fields = ("product__name", "user__username", "title", "body")
    list_editable = ("is_approved",)
    date_hierarchy = "created_at"

    @admin.display(description="Rating", ordering="rating")
    def stars(self, obj):
        return format_html(
            '<span style="color:#E8B33C;font-size:15px">{}</span>'
            '<span style="color:#ddd;font-size:15px">{}</span>',
            "\u2605" * obj.rating, "\u2605" * (5 - obj.rating),
        )


@admin.register(WishlistItem)
class WishlistItemAdmin(admin.ModelAdmin):
    list_display = ("user", "product", "added_at")
    list_filter = ("added_at",)
    search_fields = ("user__username", "product__name")


@admin.register(StockAlert)
class StockAlertAdmin(admin.ModelAdmin):
    list_display = ("variant", "user", "email", "notified", "created_at")
    list_filter = ("notified", "created_at")
    search_fields = ("variant__product__name", "user__username", "email")
    list_editable = ("notified",)


@admin.register(ProductView)
class ProductViewAdmin(admin.ModelAdmin):
    list_display = ("product", "user", "session_key", "viewed_at")
    list_filter = ("viewed_at",)
    search_fields = ("product__name", "user__username")
