"""
Storefront views.

Eleven pages: home, product list, product detail, cart, checkout, order
confirmation, register, login (Django's built-in), profile, order history,
order detail.

Checkout deliberately stops at "Place Order" -- no payment gateway. That is a
declared scope boundary, not an omission.
"""

import json
import random
import string
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Q
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone

from .forms import EmailSignupForm
from .models import (
    Product, ProductVariant, Category, Cart, CartItem,
    Order, OrderItem, UserProfile, ShippingRate, Promotion,
    WishlistItem, Review, StockAlert, ProductView,
)


def _get_cart(request):
    """One open cart per browser session, carried over on login."""
    if not request.session.session_key:
        request.session.create()
    key = request.session.session_key

    cart = Cart.objects.filter(session_key=key, checked_out=False).first()
    if not cart:
        cart = Cart.objects.create(
            session_key=key,
            user=request.user if request.user.is_authenticated else None,
        )
    elif cart.user is None and request.user.is_authenticated:
        cart.user = request.user
        cart.save(update_fields=["user"])
    return cart


def _cart_context(request):
    return {"cart_count": _get_cart(request).item_count}


def home(request):
    today = timezone.now().date()
    return render(request, "store/home.html", {
        "featured": Product.objects.filter(is_active=True)[:8],
        "categories": Category.objects.all(),
        # Four photos for the hero collage.
        #
        # Restricting to apparel matters: the headline promises clothes that FIT,
        # so the collage must show garments with a real size chart. Without
        # this filter the "-price" ordering surfaced the Rolex watches, which
        # are the most expensive products but have no sizes at all -- the one
        # thing the hero is not about.
        # Product.photo is a PROPERTY (uploaded image, else external URL), not
        # a database column, so it cannot be filtered in the query -- the
        # `if p.photo` pass below is doing that job.
        "hero_shots": [
            p for p in Product.objects.filter(
                is_active=True, category__size_system=Category.APPAREL
            ).order_by("-price")[:14]
            if p.photo
        ][:4],
        "promotions": Promotion.objects.filter(
            is_active=True, starts_on__lte=today, ends_on__gte=today
        )[:3],
        **_cart_context(request),
    })


def product_list(request):
    products = Product.objects.filter(is_active=True)

    q = request.GET.get("q", "").strip()
    category = request.GET.get("category", "")
    size = request.GET.get("size", "")
    max_price = request.GET.get("max_price", "")
    sort = request.GET.get("sort", "")
    gender = request.GET.get("gender", "")
    promo = request.GET.get("promo", "")

    if q:
        products = products.filter(
            Q(name__icontains=q) | Q(description__icontains=q)
            | Q(material__icontains=q)
        )
    if category:
        products = products.filter(category__slug=category)
    if size:
        products = products.filter(
            variants__size=size, variants__stock__gt=0
        ).distinct()
    if max_price:
        try:
            products = products.filter(price__lte=Decimal(max_price))
        except Exception:
            pass

    if gender in ("M", "W", "U"):
        products = products.filter(Q(gender=gender) | Q(gender="U"))
    if promo:
        # Items covered by a promotion running today
        today = timezone.now().date()
        live = Promotion.objects.filter(
            is_active=True, starts_on__lte=today, ends_on__gte=today
        )
        cat_ids = set()
        store_wide = False
        for pr in live:
            ids = list(pr.categories.values_list("id", flat=True))
            if ids:
                cat_ids.update(ids)
            else:
                store_wide = True
        if not store_wide and cat_ids:
            products = products.filter(category_id__in=cat_ids)

    if sort == "price_low":
        products = products.order_by("price")
    elif sort == "price_high":
        products = products.order_by("-price")
    elif sort == "newest":
        products = products.order_by("-created_at")

    return render(request, "store/product_list.html", {
        "products": products,
        "categories": Category.objects.all(),
        "sizes": [s[0] for s in ProductVariant.SIZE_CHOICES],
        "selected": {
            "q": q, "category": category, "size": size,
            "max_price": max_price, "sort": sort,
            "gender": gender, "promo": promo,
        },
        "recently_viewed": _recently_viewed(request),
        **_cart_context(request),
    })


def _record_view(request, product):
    """Remember that this browser looked at this product."""
    if not request.session.session_key:
        request.session.create()
    ProductView.objects.update_or_create(
        session_key=request.session.session_key,
        product=product,
        defaults={
            "user": request.user if request.user.is_authenticated else None,
            "viewed_at": timezone.now(),
        },
    )


def _recently_viewed(request, exclude=None, limit=4):
    if not request.session.session_key:
        return Product.objects.none()
    qs = ProductView.objects.filter(
        session_key=request.session.session_key
    ).select_related("product")
    if exclude:
        qs = qs.exclude(product=exclude)
    return [v.product for v in qs[:limit]]


def product_detail(request, slug):
    product = get_object_or_404(Product, slug=slug, is_active=True)
    _record_view(request, product)

    wished = (
        request.user.is_authenticated
        and WishlistItem.objects.filter(user=request.user, product=product).exists()
    )

    # Only people who bought it can review it, and only once.
    can_review = False
    my_review = None
    if request.user.is_authenticated:
        bought = OrderItem.objects.filter(
            order__user=request.user, variant__product=product
        ).exists()
        my_review = Review.objects.filter(product=product, user=request.user).first()
        can_review = bought and my_review is None

    return render(request, "store/product_detail.html", {
        "product": product,
        "variants": product.variants.all(),
        "colour_json": json.dumps(product.colour_options()),
        "size_chart": product.size_chart.all(),
        "reviews": product.reviews.filter(is_approved=True).select_related("user")[:8],
        "fit_consensus": product.fit_consensus(),
        "can_review": can_review,
        "my_review": my_review,
        "wished": wished,
        "recently_viewed": _recently_viewed(request, exclude=product),
        "related": Product.objects.filter(
            is_active=True, category=product.category
        ).exclude(id=product.id)[:4],
        **_cart_context(request),
    })


def cart_view(request):
    cart = _get_cart(request)
    return render(request, "store/cart.html", {
        "cart": cart,
        "items": cart.items.select_related("variant__product"),
        "cart_count": cart.item_count,
    })


def cart_add(request, variant_id):
    variant = get_object_or_404(ProductVariant, id=variant_id)
    if variant.stock < 1:
        messages.error(request, f"{variant.product.name} ({variant.size}) is sold out.")
        return redirect("store:product_detail", slug=variant.product.slug)

    cart = _get_cart(request)
    item, created = CartItem.objects.get_or_create(cart=cart, variant=variant)
    if not created:
        if item.quantity + 1 > variant.stock:
            messages.warning(request, f"Only {variant.stock} left in {variant.size}.")
            return redirect("store:cart")
        item.quantity += 1
        item.save()

    messages.success(request, f"Added {variant.product.name} ({variant.size}) to cart.")
    return redirect("store:cart")


def cart_update(request, item_id):
    item = get_object_or_404(CartItem, id=item_id, cart=_get_cart(request))
    try:
        qty = int(request.POST.get("quantity", 1))
    except (TypeError, ValueError):
        qty = 1

    if qty < 1:
        item.delete()
    elif qty > item.variant.stock:
        messages.warning(request, f"Only {item.variant.stock} in stock.")
        item.quantity = item.variant.stock
        item.save()
    else:
        item.quantity = qty
        item.save()
    return redirect("store:cart")


def cart_remove(request, item_id):
    get_object_or_404(CartItem, id=item_id, cart=_get_cart(request)).delete()
    return redirect("store:cart")


def _make_order_number():
    while True:
        num = "ACE-" + "".join(random.choices(string.digits, k=4))
        if not Order.objects.filter(order_number=num).exists():
            return num


@login_required
def checkout(request):
    cart = _get_cart(request)
    items = cart.items.select_related("variant__product")

    if not items:
        messages.info(request, "Your cart is empty.")
        return redirect("store:product_list")

    profile = getattr(request.user, "profile", None)
    rates = ShippingRate.objects.all()

    if request.method == "POST":
        state = request.POST.get("state", "")
        rate = ShippingRate.objects.filter(state=state).first()
        shipping_fee = rate.cost if rate else Decimal("10.00")

        with transaction.atomic():
            order = Order.objects.create(
                order_number=_make_order_number(),
                user=request.user,
                status="paid",
                subtotal=cart.subtotal,
                shipping_fee=shipping_fee,
                total=cart.subtotal + shipping_fee,
                recipient_name=request.POST.get("recipient_name", ""),
                shipping_address=request.POST.get("address", ""),
                shipping_state=state,
                courier=random.choice(["J&T Express", "Pos Laju", "Ninja Van"]),
                tracking_number="MY" + "".join(random.choices(string.digits, k=9)),
                estimated_delivery=(
                    timezone.now().date()
                    + timedelta(days=rate.max_days if rate else 5)
                ),
            )
            for item in items:
                OrderItem.objects.create(
                    order=order,
                    variant=item.variant,
                    quantity=item.quantity,
                    unit_price=item.variant.product.price,
                )
                item.variant.stock = max(0, item.variant.stock - item.quantity)
                item.variant.save(update_fields=["stock"])

            cart.checked_out = True
            cart.save(update_fields=["checked_out"])

        return redirect("store:order_confirmation", order_number=order.order_number)

    return render(request, "store/checkout.html", {
        "cart": cart,
        "items": items,
        "profile": profile,
        "rates": rates,
        "cart_count": cart.item_count,
    })


@login_required
def order_confirmation(request, order_number):
    order = get_object_or_404(Order, order_number=order_number, user=request.user)
    return render(request, "store/order_confirmation.html", {
        "order": order, **_cart_context(request),
    })


class AceLoginView(LoginView):
    """
    Django's login, plus a "Remember me" that actually does something.

    Django has no built-in remember-me. Left alone, every session lasts
    SESSION_COOKIE_AGE and ticking the box would change nothing at all -- a
    checkbox that lies to the user. Unticked, we set the session to expire at
    0, which means the cookie lives only until the browser closes. That is
    the behaviour people expect on a shared or lab machine, which is exactly
    where this will be demonstrated.
    """

    template_name = "registration/login.html"

    def form_valid(self, form):
        if self.request.POST.get("remember"):
            self.request.session.set_expiry(settings.SESSION_COOKIE_AGE)
        else:
            self.request.session.set_expiry(0)
        return super().form_valid(form)


def register(request):
    if request.method == "POST":
        form = EmailSignupForm(request.POST)
        if form.is_valid():
            user = form.save()
            UserProfile.objects.create(user=user)
            # An explicit backend is required because more than one is
            # configured; without it login() cannot tell which authenticated.
            login(request, user,
                  backend="store.auth.EmailOrUsernameBackend")
            messages.success(
                request,
                "Account created. Add a nickname and your measurements below."
            )
            return redirect("store:profile")
    else:
        form = EmailSignupForm()
    return render(request, "registration/register.html", {
        "form": form, **_cart_context(request),
    })


# Plausible human ranges, in the units each field is stored in. These are not
# fussy validation for its own sake: chest_cm is a PositiveIntegerField, so
# "1000" saved silently before, and recommend_size then produced confident
# nonsense from it. A size recommendation is only as trustworthy as the number
# it was derived from.
MEASUREMENT_LIMITS = {
    "chest_cm": (50, 200),
    "waist_cm": (40, 200),
    "hip_cm": (50, 200),
    "height_cm": (100, 250),
    "weight_kg": (25, 300),
}


@login_required
def profile(request):
    profile_obj, _ = UserProfile.objects.get_or_create(user=request.user)

    if request.method == "POST":
        errors = []

        for field, (low, high) in MEASUREMENT_LIMITS.items():
            raw = request.POST.get(field, "").strip()
            if not raw:
                setattr(profile_obj, field, None)
                continue
            if not raw.isdigit():
                errors.append(f"{field.split('_')[0].title()} must be a number.")
                continue
            value = int(raw)
            if not low <= value <= high:
                unit = "kg" if field.endswith("_kg") else "cm"
                errors.append(
                    f"{field.split('_')[0].title()} should be between "
                    f"{low}{unit} and {high}{unit}."
                )
                continue
            setattr(profile_obj, field, value)

        shoe = request.POST.get("shoe_size_uk", "").strip()
        if shoe:
            try:
                shoe_value = Decimal(shoe)
                if not Decimal("1") <= shoe_value <= Decimal("15"):
                    errors.append("Shoe size should be between UK 1 and UK 15.")
                else:
                    profile_obj.shoe_size_uk = shoe_value
            except Exception:
                errors.append("Shoe size must be a number, e.g. 9.5")
        else:
            profile_obj.shoe_size_uk = None

        # Name and email live on the User model, not the profile. They were
        # never exposed, so get_full_name() always fell back to the username
        # -- which is why the bot addressed people by their login -- and an
        # account with no email address cannot use the password reset flow.
        user = request.user
        email = request.POST.get("email", "").strip()
        if email:
            try:
                validate_email(email)
            except DjangoValidationError:
                errors.append("That email address doesn't look right.")
                email = user.email

        if errors:
            for message in errors:
                messages.error(request, message)
            return redirect("store:profile")

        # first_name holds the customer's chosen nickname. Django's User model
        # already has the column, so this needs no migration, and
        # UserProfile.as_dict() already prefers it over the username -- which
        # is what stops ACE BOT addressing people by their email address.
        user.first_name = request.POST.get("first_name", "").strip()[:150]
        user.email = email
        user.save(update_fields=["first_name", "email"])

        profile_obj.preferred_fit = request.POST.get("preferred_fit", "regular")
        profile_obj.state = request.POST.get("state", "")
        profile_obj.phone = request.POST.get("phone", "")
        profile_obj.save()
        messages.success(request, "Profile saved. ACE BOT can now size for you.")
        return redirect("store:profile")

    return render(request, "store/profile.html", {
        "profile": profile_obj,
        "states": ShippingRate.objects.values_list("state", flat=True),
        "fit_choices": UserProfile.FIT_CHOICES,
        **_cart_context(request),
    })


@login_required
def order_history(request):
    return render(request, "store/order_history.html", {
        "orders": request.user.orders.all(), **_cart_context(request),
    })


@login_required
def order_detail(request, order_number):
    order = get_object_or_404(Order, order_number=order_number, user=request.user)
    return render(request, "store/order_detail.html", {
        "order": order,
        "items": order.items.select_related("variant__product"),
        **_cart_context(request),
    })


# ---------------------------------------------------------------------------
# Wishlist
# ---------------------------------------------------------------------------

@login_required
def wishlist(request):
    items = WishlistItem.objects.filter(
        user=request.user
    ).select_related("product__category")
    return render(request, "store/wishlist.html", {
        "items": items, **_cart_context(request),
    })


@login_required
def wishlist_toggle(request, slug):
    """One button that adds or removes -- the classic heart toggle."""
    product = get_object_or_404(Product, slug=slug)
    item = WishlistItem.objects.filter(user=request.user, product=product).first()
    if item:
        item.delete()
        messages.info(request, f"Removed {product.name} from your wishlist.")
    else:
        WishlistItem.objects.create(user=request.user, product=product)
        messages.success(request, f"Saved {product.name} to your wishlist.")
    return redirect(request.POST.get("next") or request.META.get("HTTP_REFERER") or "store:wishlist")


# ---------------------------------------------------------------------------
# Reviews
# ---------------------------------------------------------------------------

@login_required
def review_add(request, slug):
    product = get_object_or_404(Product, slug=slug)

    # Verified purchase check -- you can only review what you bought.
    bought = OrderItem.objects.filter(
        order__user=request.user, variant__product=product
    ).select_related("variant").first()
    if not bought:
        messages.error(request, "You can only review products you have bought.")
        return redirect("store:product_detail", slug=slug)

    if Review.objects.filter(product=product, user=request.user).exists():
        messages.info(request, "You have already reviewed this product.")
        return redirect("store:product_detail", slug=slug)

    if request.method == "POST":
        try:
            rating = int(request.POST.get("rating", 0))
        except (TypeError, ValueError):
            rating = 0
        if not 1 <= rating <= 5:
            messages.error(request, "Please choose a star rating.")
            return redirect("store:product_detail", slug=slug)

        Review.objects.create(
            product=product,
            user=request.user,
            rating=rating,
            title=request.POST.get("title", "")[:120],
            body=request.POST.get("body", ""),
            size_bought=bought.variant.size,
            fit_feedback=request.POST.get("fit_feedback", ""),
        )
        messages.success(request, "Thanks for your review.")
    return redirect("store:product_detail", slug=slug)


# ---------------------------------------------------------------------------
# Stock alerts
# ---------------------------------------------------------------------------

def stock_alert(request, variant_id):
    """Notify me when this size is back. Creates a row; no email is sent."""
    variant = get_object_or_404(ProductVariant, id=variant_id)
    email = request.POST.get("email", "").strip()

    if not request.user.is_authenticated and not email:
        messages.error(request, "Please give us an email address for the alert.")
        return redirect("store:product_detail", slug=variant.product.slug)

    StockAlert.objects.get_or_create(
        variant=variant,
        user=request.user if request.user.is_authenticated else None,
        email=email or (request.user.email if request.user.is_authenticated else ""),
        defaults={"notified": False},
    )
    messages.success(
        request,
        f"We'll let you know when {variant.product.name} is back in {variant.size}.",
    )
    return redirect("store:product_detail", slug=variant.product.slug)
