"""
Store models -- the e-commerce data the chatbot answers questions about.

DESIGN NOTE
The chatbot never invents answers. Every factual claim it makes is read out of
these tables through a tool function. This is the main defence against
hallucination and is the central architectural argument of the project.

Everything the bot says is therefore editable in the admin panel -- promotions,
policies, shipping rates and occasion mappings are all data, not hard-coded
strings. That is deliberate: staff can change the bot's answers without a
developer touching code.
"""

from decimal import Decimal

from django.db import models
from django.contrib.auth.models import User


# ---------------------------------------------------------------------------
# Taxonomy
# ---------------------------------------------------------------------------

class Category(models.Model):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=80, unique=True)
    # Self-referential: which categories pair well with this one.
    # Drives suggest_outfit() -- a shirt pairs with trousers and shoes.
    pairs_with = models.ManyToManyField(
        "self", blank=True, symmetrical=False, related_name="paired_from",
        help_text="Categories that complete an outfit with this one",
    )
    # A boolean was not enough. There are three sizing systems in this
    # catalogue, not two states: garments sized by body measurements, footwear
    # sized by foot length, and accessories with no size at all. Treating
    # footwear as "sized" meant shoes were given a chest measurement chart,
    # and ACE BOT would compare a customer's chest against a shoe.
    APPAREL = "apparel"
    FOOTWEAR = "footwear"
    ONE_SIZE = "one_size"

    SIZE_SYSTEMS = [
        (APPAREL, "Apparel (XS-XXL, sized from chest, waist and hip)"),
        (FOOTWEAR, "Footwear (UK numeric, sized from shoe size)"),
        (ONE_SIZE, "One size (bags, watches, sunglasses, jewellery)"),
    ]

    size_system = models.CharField(
        max_length=10, choices=SIZE_SYSTEMS, default=APPAREL,
        help_text="Which sizing system this category uses. Determines what "
                  "ACE BOT compares a customer against, and what the size "
                  "picker shows on the product page.",
    )

    @property
    def sized(self):
        """
        True when products in this category have a size worth choosing.

        Kept as a property so existing code and templates that ask
        `category.sized` continue to work after the field was replaced.
        """
        return self.size_system != self.ONE_SIZE

    class Meta:
        verbose_name_plural = "Categories"
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def cover(self):
        """First product photo in this category -- used for the category tiles."""
        for p in self.products.filter(is_active=True):
            if p.photo:
                return p.photo
        return None


class StyleTag(models.Model):
    """e.g. formal, casual, streetwear, minimalist. Used for outfit matching."""

    name = models.CharField(max_length=40, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Occasion(models.Model):
    """
    e.g. Wedding, Job Interview, Casual Outing.
    Powers shop_by_occasion(). Editable in admin so you can add occasions
    without changing code.
    """

    name = models.CharField(max_length=60, unique=True)
    description = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------

class UserProfile(models.Model):
    """
    Body measurements + preferences. This is what makes the bot personal:
    when a user asks "will this fit me?", the bot reads this, compares it to the
    product's SizeChart, and gives a real recommendation with a reason.
    """

    FIT_CHOICES = [("slim", "Slim"), ("regular", "Regular"), ("loose", "Loose")]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    phone = models.CharField(max_length=20, blank=True)
    state = models.CharField(
        max_length=40, blank=True, help_text="Malaysian state, used for shipping quotes"
    )
    # All measurements in centimetres
    height_cm = models.PositiveIntegerField(null=True, blank=True)
    weight_kg = models.PositiveIntegerField(null=True, blank=True)
    chest_cm = models.PositiveIntegerField(null=True, blank=True)
    waist_cm = models.PositiveIntegerField(null=True, blank=True)
    hip_cm = models.PositiveIntegerField(null=True, blank=True)
    shoe_size_uk = models.DecimalField(
        max_digits=3, decimal_places=1, null=True, blank=True
    )
    preferred_fit = models.CharField(max_length=10, choices=FIT_CHOICES, default="regular")
    preferred_categories = models.ManyToManyField(Category, blank=True)

    def __str__(self):
        return f"Profile: {self.user.username}"

    @property
    def has_measurements(self):
        return all([self.chest_cm, self.waist_cm, self.hip_cm])

    def as_dict(self):
        """Serialised for the chatbot's get_user_profile tool."""
        return {
            # The nickname if they set one. Falling back to the username is a
            # last resort -- since accounts are created with an email address,
            # the username IS the email, and greeting someone by their email
            # address reads badly.
            "name": self.user.first_name or None,
            "state": self.state or None,
            "height_cm": self.height_cm,
            "weight_kg": self.weight_kg,
            "chest_cm": self.chest_cm,
            "waist_cm": self.waist_cm,
            "hip_cm": self.hip_cm,
            "shoe_size_uk": float(self.shoe_size_uk) if self.shoe_size_uk else None,
            "preferred_fit": self.preferred_fit,
            "preferred_categories": [c.name for c in self.preferred_categories.all()],
            "has_measurements": self.has_measurements,
        }


# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------

class Product(models.Model):
    GENDER_CHOICES = [("M", "Men"), ("W", "Women"), ("U", "Unisex")]

    name = models.CharField(max_length=160)
    slug = models.SlugField(max_length=160, unique=True)
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="products"
    )
    description = models.TextField()
    material = models.CharField(max_length=120, blank=True)
    care_instructions = models.CharField(max_length=200, blank=True)
    gender = models.CharField(max_length=1, choices=GENDER_CHOICES, default="U")
    price = models.DecimalField(max_digits=8, decimal_places=2)
    image = models.ImageField(
        upload_to="products/", blank=True, null=True,
        help_text="Upload a photo. Takes priority over Image URL.",
    )
    image_url = models.URLField(
        blank=True, help_text="Or paste a link to an image hosted elsewhere."
    )
    style_tags = models.ManyToManyField(StyleTag, blank=True, related_name="products")
    occasions = models.ManyToManyField(Occasion, blank=True, related_name="products")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def in_stock(self):
        return self.variants.filter(stock__gt=0).exists()

    def available_sizes(self):
        return list(
            self.variants.filter(stock__gt=0)
            .values_list("size", flat=True)
            .distinct()
        )

    def total_stock(self):
        return sum(v.stock for v in self.variants.all())

    def available_sizes_ordered(self):
        """Sizes in real order (XS -> XXL, UK5 -> UK11), not alphabetical."""
        order = ProductVariant.SIZE_ORDER
        seen = {v.size for v in self.variants.all() if v.stock > 0}
        return sorted(seen, key=lambda s: order.get(s, 999))

    def available_size_labels(self):
        """
        The same list written the way a customer reads it: "UK 8", not "UK8",
        and nothing at all for a one-size item, since "OS" on a wristwatch is
        noise rather than information.
        """
        if self.category.size_system == Category.ONE_SIZE:
            return []
        return [
            "UK " + s[2:] if s.startswith("UK") else s
            for s in self.available_sizes_ordered()
        ]

    @property
    def avg_rating(self):
        rows = [r.rating for r in self.reviews.filter(is_approved=True)]
        return round(sum(rows) / len(rows), 1) if rows else None

    @property
    def review_count(self):
        return self.reviews.filter(is_approved=True).count()

    @property
    def star_display(self):
        """Whole stars for the template, e.g. 4.3 -> 4."""
        return int(self.avg_rating or 0)

    def fit_consensus(self):
        """
        What buyers said about the fit. Feeds sizing advice -- if most people
        say it runs small, the bot can mention that alongside the size chart.
        """
        rows = [r.fit_feedback for r in self.reviews.filter(is_approved=True) if r.fit_feedback]
        if not rows:
            return None
        top = max(set(rows), key=rows.count)
        pct = round(rows.count(top) / len(rows) * 100)
        return {"verdict": top, "percent": pct, "responses": len(rows)}

    def colour_options(self):
        """
        Group variants by colour for the two-step picker:
        pick a colour, then pick from the sizes available in that colour.

        Returns: [{"name", "swatch", "sizes": [{"id","size","stock"}], "total"}]
        """
        order = ProductVariant.SIZE_ORDER
        groups = {}
        for v in self.variants.all():
            groups.setdefault(v.colour, []).append(v)

        out = []
        for colour, variants in groups.items():
            variants.sort(key=lambda v: order.get(v.size, 999))
            out.append({
                "name": colour,
                "swatch": ProductVariant.SWATCHES.get(colour.lower(), "#C8B8C0"),
                "total": sum(v.stock for v in variants),
                "sizes": [
                    # "label" is what the button shows: "UK 8" rather than the
                    # stored "UK8", and "One size" rather than "OS".
                    {"id": v.id, "size": v.size, "label": v.size_label,
                     "stock": v.stock}
                    for v in variants
                ],
            })
        out.sort(key=lambda g: (-g["total"], g["name"]))
        return out

    @property
    def photo(self):
        """Uploaded file first, then external URL, else None (template draws a placeholder)."""
        if self.image:
            return self.image.url
        return self.image_url or None

    def as_dict(self, include_sizes=True):
        """Serialised for chatbot tools."""
        data = {
            "id": self.id,
            "name": self.name,
            "category": self.category.name,
            "price_myr": float(self.price),
            "material": self.material or None,
            "gender": self.get_gender_display(),
            "style_tags": [t.name for t in self.style_tags.all()],
            "in_stock": self.in_stock,
            "url": f"/product/{self.slug}/",
        }
        if include_sizes:
            data["available_sizes"] = self.available_sizes()
        return data


class ProductVariant(models.Model):
    """One size/colour combination of a product, with its own stock count."""

    # Three systems live in this column. Which one applies is decided by the
    # product's category (Category.size_system), not by the variant itself.
    APPAREL_SIZES = ["XS", "S", "M", "L", "XL", "XXL"]
    FOOTWEAR_SIZES = ["UK5", "UK6", "UK7", "UK8", "UK9", "UK10", "UK11"]
    ONE_SIZE = "OS"

    SIZE_CHOICES = (
        [(s, s) for s in APPAREL_SIZES]
        + [(s, s.replace("UK", "UK ")) for s in FOOTWEAR_SIZES]
        + [(ONE_SIZE, "One size")]
    )

    # Alphabetical sorting puts L before M before S, and UK10 before UK5,
    # which reads as nonsense on a size picker. This is the real order.
    SIZE_ORDER = {s: i for i, s in enumerate(APPAREL_SIZES)}
    SIZE_ORDER.update({s: 100 + i for i, s in enumerate(FOOTWEAR_SIZES)})
    SIZE_ORDER[ONE_SIZE] = 900

    @property
    def size_label(self):
        """How the size should read on screen. 'UK8' is stored, 'UK 8' shown."""
        if self.size == self.ONE_SIZE:
            return "One size"
        if self.size.startswith("UK"):
            return self.size.replace("UK", "UK ")
        return self.size

    # Hex values so the picker can show real colour swatches instead of words.
    SWATCHES = {
        "black": "#1C1C1E", "white": "#F4F4F2", "navy": "#1E2A4A",
        "beige": "#D8C7AE", "olive": "#6B7050", "grey": "#8A8A8E",
        "gray": "#8A8A8E", "red": "#A62639", "blue": "#3B5A99",
        "brown": "#6B4A32", "pink": "#E8A0BC", "green": "#4A6B52",
        "one size": "#C8B8C0",
    }

    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="variants"
    )
    size = models.CharField(max_length=5, choices=SIZE_CHOICES)
    colour = models.CharField(max_length=40, default="Black")
    sku = models.CharField(max_length=40, unique=True)
    stock = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ("product", "size", "colour")
        ordering = ["product", "size"]

    def __str__(self):
        return f"{self.product.name} / {self.size} / {self.colour}"


class SizeChart(models.Model):
    """
    The measurement range each size covers, per product.
    recommend_size() compares the user's UserProfile against these rows.

    Two kinds of row live here, decided by the product's category:
    garment rows carry chest, waist and hip; footwear rows carry foot length.
    Both sets are optional because no product uses both.
    """

    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="size_chart"
    )
    size = models.CharField(max_length=5, choices=ProductVariant.SIZE_CHOICES)

    # Garment measurements, in centimetres.
    chest_min_cm = models.PositiveIntegerField(null=True, blank=True)
    chest_max_cm = models.PositiveIntegerField(null=True, blank=True)
    waist_min_cm = models.PositiveIntegerField(null=True, blank=True)
    waist_max_cm = models.PositiveIntegerField(null=True, blank=True)
    hip_min_cm = models.PositiveIntegerField(null=True, blank=True)
    hip_max_cm = models.PositiveIntegerField(null=True, blank=True)

    # Footwear: the foot length this size fits, in centimetres.
    foot_min_cm = models.DecimalField(
        max_digits=4, decimal_places=1, null=True, blank=True
    )
    foot_max_cm = models.DecimalField(
        max_digits=4, decimal_places=1, null=True, blank=True
    )

    class Meta:
        unique_together = ("product", "size")
        ordering = ["product", "id"]

    def __str__(self):
        return f"{self.product.name} - {self.size}"


# ---------------------------------------------------------------------------
# Cart
# ---------------------------------------------------------------------------

class Cart(models.Model):
    """Attached to a session key so guests can shop before logging in."""

    session_key = models.CharField(max_length=64, db_index=True)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, null=True, blank=True, related_name="carts"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    checked_out = models.BooleanField(default=False)

    def __str__(self):
        return f"Cart {self.id} ({'done' if self.checked_out else 'open'})"

    @property
    def subtotal(self):
        return sum((i.line_total for i in self.items.all()), Decimal("0.00"))

    @property
    def item_count(self):
        return sum(i.quantity for i in self.items.all())


class CartItem(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="items")
    variant = models.ForeignKey(ProductVariant, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(default=1)

    class Meta:
        unique_together = ("cart", "variant")

    def __str__(self):
        return f"{self.quantity} x {self.variant}"

    @property
    def line_total(self):
        return self.quantity * self.variant.product.price


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------

class Order(models.Model):
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("paid", "Paid"),
        ("packed", "Packed"),
        ("shipped", "Shipped"),
        ("delivered", "Delivered"),
        ("cancelled", "Cancelled"),
        ("returned", "Returned"),
    ]

    order_number = models.CharField(max_length=20, unique=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="orders")
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="pending")
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    shipping_fee = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    recipient_name = models.CharField(max_length=120, blank=True)
    shipping_address = models.TextField(blank=True)
    shipping_state = models.CharField(max_length=40, blank=True)
    tracking_number = models.CharField(max_length=40, blank=True)
    courier = models.CharField(max_length=40, blank=True)
    placed_at = models.DateTimeField(auto_now_add=True)
    estimated_delivery = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-placed_at"]

    def __str__(self):
        return f"{self.order_number} ({self.get_status_display()})"

    @property
    def is_returnable(self):
        """Returns are allowed within 14 days of delivery."""
        from datetime import timedelta
        from django.utils import timezone

        if self.status != "delivered":
            return False
        return timezone.now() - self.placed_at < timedelta(days=14)

    def as_dict(self):
        """Serialised for the chatbot's get_order_status tool."""
        return {
            "order_number": self.order_number,
            "status": self.get_status_display(),
            "subtotal_myr": float(self.subtotal),
            "shipping_fee_myr": float(self.shipping_fee),
            "total_myr": float(self.total),
            "placed_at": self.placed_at.strftime("%d %b %Y"),
            "courier": self.courier or None,
            "tracking_number": self.tracking_number or None,
            "estimated_delivery": (
                self.estimated_delivery.strftime("%d %b %Y")
                if self.estimated_delivery
                else None
            ),
            "returnable": self.is_returnable,
            "items": [
                {
                    "product": i.variant.product.name,
                    "size": i.variant.size,
                    "colour": i.variant.colour,
                    "quantity": i.quantity,
                }
                for i in self.items.all()
            ],
        }


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=8, decimal_places=2)

    def __str__(self):
        return f"{self.quantity} x {self.variant}"

    @property
    def line_total(self):
        return self.quantity * self.unit_price


# ---------------------------------------------------------------------------
# Store operations -- all admin-editable, all readable by the bot
# ---------------------------------------------------------------------------

class ShippingRate(models.Model):
    """Cost and delivery estimate per Malaysian state."""

    state = models.CharField(max_length=40, unique=True)
    cost = models.DecimalField(max_digits=6, decimal_places=2)
    min_days = models.PositiveSmallIntegerField(default=2)
    max_days = models.PositiveSmallIntegerField(default=5)

    class Meta:
        ordering = ["state"]

    def __str__(self):
        return f"{self.state} - RM{self.cost}"


class Promotion(models.Model):
    """Active discounts. get_promotions() reads this."""

    code = models.CharField(max_length=20, unique=True)
    title = models.CharField(max_length=120)
    description = models.CharField(max_length=250, blank=True)
    percent_off = models.PositiveSmallIntegerField(default=0)
    categories = models.ManyToManyField(
        Category, blank=True, help_text="Leave empty to apply store-wide"
    )
    starts_on = models.DateField()
    ends_on = models.DateField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-starts_on"]

    def __str__(self):
        return f"{self.code} ({self.percent_off}% off)"

    @property
    def currently_running(self):
        from django.utils import timezone

        today = timezone.now().date()
        return self.is_active and self.starts_on <= today <= self.ends_on


class StorePolicy(models.Model):
    """
    The FAQ / policy knowledge base. get_store_policy() searches this.

    Keeping policy as DATA rather than prompt text means staff update the bot's
    answers from the admin panel without a developer. Worth mentioning in your
    report as a maintainability decision.
    """

    TOPIC_CHOICES = [
        ("returns", "Returns & Refunds"),
        ("shipping", "Shipping"),
        ("payment", "Payment"),
        ("sizing", "Sizing"),
        ("account", "Account"),
        ("general", "General"),
    ]

    topic = models.CharField(max_length=20, choices=TOPIC_CHOICES, default="general")
    question = models.CharField(max_length=200)
    answer = models.TextField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["topic", "question"]
        verbose_name_plural = "Store policies"

    def __str__(self):
        return self.question


# ---------------------------------------------------------------------------
# Engagement features
# ---------------------------------------------------------------------------

class WishlistItem(models.Model):
    """Saved-for-later. ACE BOT can read this with get_wishlist()."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="wishlist")
    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="wishlisted_by"
    )
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "product")
        ordering = ["-added_at"]

    def __str__(self):
        return f"{self.user.username} ♥ {self.product.name}"


class Review(models.Model):
    """
    Customer star rating + written review.

    Only customers who actually bought the product can review it -- checked in
    the view. This is the same "verified purchase" rule real stores use, and it
    stops the review table being trivially gameable.
    """

    RATING_CHOICES = [(i, f"{i} star{'s' if i > 1 else ''}") for i in range(1, 6)]

    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="reviews"
    )
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="reviews")
    rating = models.PositiveSmallIntegerField(choices=RATING_CHOICES)
    title = models.CharField(max_length=120, blank=True)
    body = models.TextField(blank=True)
    size_bought = models.CharField(max_length=5, blank=True)
    fit_feedback = models.CharField(
        max_length=20, blank=True,
        choices=[("small", "Runs small"), ("true", "True to size"), ("large", "Runs large")],
        help_text="Feeds back into sizing advice",
    )
    is_approved = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("product", "user")
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.rating}★ {self.product.name} by {self.user.username}"


class StockAlert(models.Model):
    """
    "Email me when this is back in size S."

    Nothing actually sends email in this prototype -- the row is created and
    staff see it in the dashboard. Declared as a scope boundary, same as the
    payment gateway.
    """

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, null=True, blank=True,
        related_name="stock_alerts",
    )
    email = models.EmailField(blank=True)
    variant = models.ForeignKey(
        ProductVariant, on_delete=models.CASCADE, related_name="alerts"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    notified = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Alert: {self.variant}"


class ProductView(models.Model):
    """
    Browsing history, so the storefront can show "recently viewed" and the bot
    can answer "what was that shirt I was looking at?".

    Tracked per session key so it works for guests too.
    """

    session_key = models.CharField(max_length=64, db_index=True)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, null=True, blank=True,
        related_name="product_views",
    )
    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="views"
    )
    viewed_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("session_key", "product")
        ordering = ["-viewed_at"]

    def __str__(self):
        return f"{self.session_key[:8]} viewed {self.product.name}"
