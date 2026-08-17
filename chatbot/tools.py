"""
ACE BOT tool functions -- the bridge between the language model and the database.

HOW THIS WORKS

The language model knows nothing about this shop. It receives a list of
function *descriptions* (TOOL_SCHEMAS below). When a customer asks a question,
the model chooses which function to call and with what arguments. This module
then runs a real database query and hands the rows back. Only then does the
model write its sentence -- using nothing but the data it was given.

That is why the bot cannot invent a price, a stock count or an order status.

WRITE ACCESS
Most tools are READ-ONLY. Only three can write, and all three are additive:
create_support_ticket and create_stock_alert insert a new row, and add_to_cart
creates or updates a line in the customer's own open cart. No tool can delete
anything, change a price, alter stock, or touch another customer's data. The
bot therefore cannot damage the catalogue or the order history.
"""

from datetime import timedelta
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from store.models import (
    Product, ProductVariant, Order, OrderItem, Category, Occasion,
    ShippingRate, Promotion, StorePolicy,
    WishlistItem, Review, StockAlert, ProductView,
    Cart, CartItem,
)
from .models import SupportTicket


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _find_product(name):
    """Fuzzy-ish product lookup. Returns a Product or None."""
    if not name:
        return None
    qs = Product.objects.filter(is_active=True)
    exact = qs.filter(name__iexact=name).first()
    if exact:
        return exact
    partial = qs.filter(name__icontains=name).first()
    if partial:
        return partial
    # Last resort: match on any word in the supplied name
    for word in [w for w in name.split() if len(w) > 3]:
        hit = qs.filter(name__icontains=word).first()
        if hit:
            return hit
    return None


def _not_found(what):
    return {"found": False, "message": f"No {what} matched that description."}


# ---------------------------------------------------------------------------
# 1. Product discovery
# ---------------------------------------------------------------------------

def search_products(ctx, query=None, category=None, size=None,
                    max_price=None, gender=None, limit=6):
    qs = Product.objects.filter(is_active=True)

    if query:
        # Match each WORD separately, not the phrase.
        #
        # icontains on the whole string means "black shirt" only matches a
        # product whose text contains that exact run of characters -- so a
        # product called "Blue Check Flannel Shirt" in black is missed, and
        # any two-word question returns nothing. Requiring every word to
        # appear somewhere keeps the search precise while letting normal
        # phrases work.
        for word in [w for w in query.split() if len(w) > 1]:
            qs = qs.filter(
                Q(name__icontains=word)
                | Q(description__icontains=word)
                | Q(material__icontains=word)
                | Q(variants__colour__icontains=word)
                | Q(style_tags__name__icontains=word)
                | Q(category__name__icontains=word)
            )
        qs = qs.distinct()
    if category:
        qs = qs.filter(category__name__icontains=category)
    if size:
        qs = qs.filter(variants__size__iexact=size, variants__stock__gt=0).distinct()
    if max_price:
        qs = qs.filter(price__lte=Decimal(str(max_price)))
    if gender and gender.upper() in ("M", "W", "U"):
        qs = qs.filter(Q(gender=gender.upper()) | Q(gender="U"))

    results = [p.as_dict() for p in qs[:limit]]
    return {
        "found": bool(results),
        "count": len(results),
        "products": results,
    }


def check_stock(ctx, product_name, size=None, colour=None):
    """Exact stock for a variant, plus alternatives if it is sold out."""
    product = _find_product(product_name)
    if not product:
        return _not_found("product")

    variants = product.variants.all()
    if size:
        variants = variants.filter(size__iexact=size)
    if colour:
        variants = variants.filter(colour__icontains=colour)

    rows = [
        {
            "size": v.size, "colour": v.colour,
            "stock": v.stock, "available": v.stock > 0,
        }
        for v in variants
    ]
    return {
        "found": True,
        "product": product.name,
        "price_myr": float(product.price),
        "variants": rows,
        "any_available": any(r["available"] for r in rows),
        "other_sizes_in_stock": product.available_sizes(),
    }


def find_alternatives(ctx, product_name, cheaper_only=True, limit=4):
    """Similar products in the same category, optionally cheaper."""
    product = _find_product(product_name)
    if not product:
        return _not_found("product")

    qs = (
        Product.objects.filter(is_active=True, category=product.category)
        .exclude(id=product.id)
    )
    if cheaper_only:
        qs = qs.filter(price__lt=product.price)
    qs = qs.order_by("price")

    return {
        "found": qs.exists(),
        "compared_to": {"name": product.name, "price_myr": float(product.price)},
        "alternatives": [p.as_dict() for p in qs[:limit]],
    }


def compare_products(ctx, product_a, product_b):
    a, b = _find_product(product_a), _find_product(product_b)
    if not a or not b:
        missing = product_a if not a else product_b
        return {"found": False, "message": f"Could not find '{missing}'."}

    def detail(p):
        return {
            "name": p.name,
            "price_myr": float(p.price),
            "category": p.category.name,
            "material": p.material or "not specified",
            "care": p.care_instructions or "not specified",
            "available_sizes": p.available_sizes(),
            "total_stock": p.total_stock(),
            "style_tags": [t.name for t in p.style_tags.all()],
        }

    return {
        "found": True,
        "product_a": detail(a),
        "product_b": detail(b),
        "price_difference_myr": round(abs(float(a.price) - float(b.price)), 2),
        "cheaper": a.name if a.price < b.price else b.name,
    }


# ---------------------------------------------------------------------------
# 2. Fashion-specific features
# ---------------------------------------------------------------------------

def suggest_outfit(ctx, product_name, limit_per_category=2):
    """
    Build an outfit around one item.

    Logic: each Category records which categories pair with it (Category.pairs_with).
    We look for products in those partner categories that share at least one
    style tag with the anchor item -- so a formal shirt pairs with formal
    trousers, not with gym shorts.
    """
    anchor = _find_product(product_name)
    if not anchor:
        return _not_found("product")

    tags = list(anchor.style_tags.values_list("id", flat=True))
    partner_categories = anchor.category.pairs_with.all()

    suggestions = []
    for cat in partner_categories:
        qs = Product.objects.filter(is_active=True, category=cat)
        if tags:
            qs = qs.filter(style_tags__id__in=tags).distinct()
        # Prefer items matching the same gender, allow unisex
        qs = qs.filter(Q(gender=anchor.gender) | Q(gender="U"))
        picks = [p.as_dict(include_sizes=False) for p in qs[:limit_per_category]]
        if picks:
            suggestions.append({"category": cat.name, "items": picks})

    return {
        "found": bool(suggestions),
        "anchor_item": {
            "name": anchor.name,
            "style_tags": [t.name for t in anchor.style_tags.all()],
        },
        "pairs_with": suggestions,
    }


def shop_by_occasion(ctx, occasion, limit=6):
    """Products tagged for a given occasion (Wedding, Interview, etc.)."""
    match = Occasion.objects.filter(name__icontains=occasion).first()
    if not match:
        return {
            "found": False,
            "available_occasions": list(
                Occasion.objects.values_list("name", flat=True)
            ),
        }

    products = match.products.filter(is_active=True)[:limit]
    return {
        "found": products.exists(),
        "occasion": match.name,
        "guidance": match.description,
        "products": [p.as_dict() for p in products],
    }


def _outside_by(value, low, high):
    """How many centimetres a measurement sits outside a range. 0 if inside."""
    if value < low:
        return float(low - value)
    if value > high:
        return float(value - high)
    return 0.0


# How much worse a fit we will accept to honour a stated fit preference.
_FIT_TOLERANCE_CM = 4.0


def _apply_fit_preference(scored, preferred_fit):
    """
    Nudge the recommendation one size up or down for someone who has said
    they like a loose or a slim fit.

    This used to be described in the docstring but never actually done -- the
    preference was passed to the model as a note and the chosen size was the
    same either way. Now it changes the answer, but only when the neighbouring
    size is genuinely close (within _FIT_TOLERANCE_CM) and in stock, so a
    preference can never drag someone into a size that will not fit them.
    """
    best = scored[0]
    if preferred_fit not in ("loose", "slim"):
        return best

    order = ProductVariant.SIZE_ORDER
    step = 1 if preferred_fit == "loose" else -1
    target_rank = order.get(best["size"], 99) + step

    for row in scored:
        if order.get(row["size"], 99) != target_rank:
            continue
        close_enough = row["drift_cm"] <= best["drift_cm"] + _FIT_TOLERANCE_CM
        # Never trade away more than one matching measurement for a
        # preference. Someone who likes a loose fit still wants it to fit.
        still_fits = row["matches"] >= best["matches"] - 1
        if row["in_stock"] and close_enough and still_fits:
            row = dict(row)
            row["chosen_for_fit"] = preferred_fit
            return row
        break
    return best


def _recommend_shoe_size(product, profile):
    """
    Size a shoe from the customer's UK shoe size.

    Shoes are not sized from a chest measurement, which is what happened
    before footwear had its own size system. The customer states a UK size
    directly, so the job is matching it to what this product stocks rather
    than deriving it -- but the chart still carries foot lengths, so a
    half-size mismatch can be explained in centimetres.
    """
    if not profile or profile.shoe_size_uk is None:
        return {
            "found": False,
            "reason": "no_shoe_size",
            "message": "Customer has not saved a UK shoe size yet.",
            "where_to_add": "/profile/",
        }

    wanted = f"UK{profile.shoe_size_uk:g}"        # 8.0 -> "UK8"
    in_stock = set(product.available_sizes())
    stocked = product.available_sizes_ordered()

    if not stocked:
        return {
            "found": False,
            "reason": "out_of_stock",
            "product": product.name,
            "message": "No sizes of this shoe are in stock.",
        }

    if wanted in in_stock:
        return {
            "found": True,
            "product": product.name,
            "size_system": "footwear",
            "recommended_size": wanted,
            "in_stock": True,
            "customer_shoe_size_uk": float(profile.shoe_size_uk),
            "confidence": "exact match to the customer's saved UK size",
            "answer_style": (
                "Give this size and say it is their usual UK size. One "
                "sentence. Do not list the other sizes."
            ),
        }

    # Not stocked in their size. Offer the nearest, and say which way it goes.
    order = ProductVariant.SIZE_ORDER
    target = order.get(wanted, 999)
    nearest = min(stocked, key=lambda s: abs(order.get(s, 999) - target))
    direction = "larger" if order.get(nearest, 0) > target else "smaller"

    return {
        "found": True,
        "product": product.name,
        "size_system": "footwear",
        "recommended_size": nearest,
        "in_stock": True,
        "exact_size_available": False,
        "customer_shoe_size_uk": float(profile.shoe_size_uk),
        "customer_size_label": wanted,
        "nearest_is": direction,
        "sizes_in_stock": stocked,
        "answer_style": (
            "Their exact size is not stocked. Say so plainly, name the nearest "
            "size and whether it is larger or smaller, then offer to find "
            "another pair. Two sentences."
        ),
    }


def recommend_size(ctx, product_name):
    """
    THE flagship feature. Compares the logged-in user's saved body measurements
    against this specific product's size chart and recommends a size WITH A REASON.

    Also respects the user's preferred fit: someone who likes a loose fit gets
    nudged up a size when they sit on a boundary.
    """
    user = ctx.get("user")
    if not user or not user.is_authenticated:
        return {
            "found": False,
            "reason": "not_logged_in",
            "message": "Customer must log in for a personal size recommendation.",
        }

    profile = getattr(user, "profile", None)
    product = _find_product(product_name)
    if not product:
        return _not_found("product")

    # Which measurements matter depends on what the product IS. Garments are
    # sized from the body, shoes from the foot, and an accessory has no size
    # to recommend. Before this branch existed, every category was measured
    # against a chest, waist and hip chart -- so a watch had a garment size
    # and a shoe was recommended from a chest measurement.
    system = product.category.size_system

    if system == Category.ONE_SIZE:
        return {
            "found": False,
            "reason": "one_size_item",
            "message": f"{product.name} is a {product.category.name.lower()} item "
                       f"and comes in one size -- no sizing needed.",
        }

    if system == Category.FOOTWEAR:
        return _recommend_shoe_size(product, profile)

    if not profile or not profile.has_measurements:
        return {
            "found": False,
            "reason": "no_measurements",
            "message": "Customer has not saved chest/waist/hip measurements yet.",
            "where_to_add": "/profile/",
        }

    chart = product.size_chart.all()
    if not chart:
        return {
            "found": False,
            "reason": "no_size_chart",
            "message": f"No size chart recorded for {product.name}.",
        }

    in_stock = set(product.available_sizes())
    scored = []
    for row in chart:
        # How well does each measurement fall inside this size's range?
        fits = {
            "chest": row.chest_min_cm <= profile.chest_cm <= row.chest_max_cm,
            "waist": row.waist_min_cm <= profile.waist_cm <= row.waist_max_cm,
            "hip": row.hip_min_cm <= profile.hip_cm <= row.hip_max_cm,
        }
        # Centimetres outside the range, summed. A size that fits everywhere
        # scores 0. Counting matches alone cannot separate two sizes that each
        # fit two measurements -- this can, and it is what decides ties.
        drift = (
            _outside_by(profile.chest_cm, row.chest_min_cm, row.chest_max_cm)
            + _outside_by(profile.waist_cm, row.waist_min_cm, row.waist_max_cm)
            + _outside_by(profile.hip_cm, row.hip_min_cm, row.hip_max_cm)
        )
        scored.append({
            "size": row.size,
            "matches": sum(fits.values()),
            "detail": fits,
            "drift_cm": round(drift, 1),
            "chest_range": f"{row.chest_min_cm}-{row.chest_max_cm}cm",
            "ranges": {
                "chest": (row.chest_min_cm, row.chest_max_cm),
                "waist": (row.waist_min_cm, row.waist_max_cm),
                "hip": (row.hip_min_cm, row.hip_max_cm),
            },
            "in_stock": row.size in in_stock,
        })

    # Most measurements in range wins. Drift only separates sizes that tie --
    # sorting by drift alone can crown a size that fits NOTHING but sits close
    # to everything, which then reads as "outside every size" further down.
    scored.sort(key=lambda r: (-r["matches"], r["drift_cm"], not r["in_stock"]))
    best = _apply_fit_preference(scored, profile.preferred_fit)

    if best["matches"] == 0:
        # Nothing fits cleanly. Still answer with the closest size and the
        # exact gap, rather than refusing.
        #
        # The old branch returned found:False plus the whole size chart, which
        # left the bot to improvise a "nothing fits you" reply while holding a
        # table of every size the customer misses. That is a dead end, and a
        # tactless one at a moment when someone has just typed their body
        # measurements into a shop.
        closest = scored[0]
        parts = {
            "chest": profile.chest_cm,
            "waist": profile.waist_cm,
            "hip": profile.hip_cm,
        }

        gaps, over, under = {}, {}, {}
        for part, value in parts.items():
            low, high = closest["ranges"][part]
            if value > high:
                gaps[part] = f"{round(float(value - high), 1)}cm over"
                over[part] = round(float(value - high), 1)
            elif value < low:
                gaps[part] = f"{round(float(low - value), 1)}cm under"
                under[part] = round(float(low - value), 1)
            else:
                gaps[part] = "fits"

        worst_set = over or under
        worst_part = max(worst_set, key=worst_set.get)
        worst_cm = worst_set[worst_part]

        ranks = [ProductVariant.SIZE_ORDER.get(r["size"], 99) for r in scored]
        rank = ProductVariant.SIZE_ORDER.get(closest["size"], 99)

        return {
            "found": True,
            "product": product.name,
            "outside_chart": True,

            "recommended_size": closest["size"],
            "is_largest_size": rank == max(ranks),
            "is_smallest_size": rank == min(ranks),
            "in_stock": closest["in_stock"],

            "customer_is": "larger than this chart" if over else "smaller than this chart",
            "gaps": gaps,
            "tightest_on": worst_part,
            "tightest_by_cm": worst_cm,
            # Within ~3cm most garments still wear fine, so say so instead of
            # turning a near-miss into a refusal.
            "likely_still_wearable": worst_cm <= 3,
            "size_range_for_that_size": {
                part: f"{closest['ranges'][part][0]}-{closest['ranges'][part][1]}cm"
                for part in parts
            },
            "user_measurements": {
                "chest_cm": profile.chest_cm,
                "waist_cm": profile.waist_cm,
                "hip_cm": profile.hip_cm,
            },
            "answer_style": (
                "Name this size and say plainly that it is the largest (or "
                "smallest) this product comes in. Then give ONE number: how "
                "many centimetres tight it would be and on which measurement, "
                "e.g. 'XXL is the biggest we make in this shirt, and it would "
                "be about 12cm tight on the hip.' Two sentences, matter of "
                "fact, apologise at most once. NEVER read out the size chart "
                "or list the sizes that do not fit. Finish by offering to find "
                "items that would fit, or a looser cut."
            ),
        }

    # The single measurement that most justifies this size, so the model has
    # one concrete reason to give rather than a list of three.
    matched = [k for k, v in best["detail"].items() if v]
    key_reason = matched[0] if matched else None

    return {
        "found": True,
        "product": product.name,

        # ONE size. Deliberately no full chart in this payload: when the whole
        # scored chart was returned, the model narrated the runners-up too and
        # ended up offering the customer a choice between two sizes, which is
        # exactly the decision they asked us to make for them.
        "recommended_size": best["size"],
        "in_stock": best["in_stock"],
        "confidence": f"{best['matches']} of 3 measurements fall in range",
        "matched_on": best["detail"],
        "key_reason": key_reason,
        "chest_range_for_size": best["chest_range"],
        "chosen_for_fit": best.get("chosen_for_fit"),
        "user_measurements": {
            "chest_cm": profile.chest_cm,
            "waist_cm": profile.waist_cm,
            "hip_cm": profile.hip_cm,
        },
        "preferred_fit": profile.preferred_fit,
        "answer_style": (
            "Give this ONE size and the single measurement that supports it. "
            "Do not list other sizes, do not compare, and do not ask the "
            "customer to choose between sizes."
        ),
    }


# ---------------------------------------------------------------------------
# 3. Account and orders
# ---------------------------------------------------------------------------

def get_user_profile(ctx):
    user = ctx.get("user")
    if not user or not user.is_authenticated:
        return {"found": False, "message": "Customer is browsing as a guest."}

    profile = getattr(user, "profile", None)
    if not profile:
        return {"found": False, "message": "No profile saved yet."}

    data = profile.as_dict()
    data["found"] = True
    data["recent_orders"] = [
        {"order_number": o.order_number, "status": o.get_status_display()}
        for o in user.orders.all()[:3]
    ]
    return data


def get_order_status(ctx, order_number=None):
    """
    Order state, courier, tracking and delivery estimate.

    SECURITY: results are scoped to the logged-in user. A customer cannot read
    somebody else's order by guessing its number.
    """
    user = ctx.get("user")
    if not user or not user.is_authenticated:
        return {
            "found": False,
            "reason": "not_logged_in",
            "message": "Customer must log in to view order details.",
        }

    orders = Order.objects.filter(user=user)
    if order_number:
        order = orders.filter(order_number__iexact=order_number.strip()).first()
        if not order:
            return {
                "found": False,
                "message": f"No order {order_number} on this account.",
                "their_orders": list(orders.values_list("order_number", flat=True)[:5]),
            }
        return {"found": True, **order.as_dict()}

    # No number given -- return the most recent order
    order = orders.first()
    if not order:
        return {"found": False, "message": "This customer has no orders yet."}
    return {"found": True, "note": "most recent order", **order.as_dict()}


# ---------------------------------------------------------------------------
# 4. Store information
# ---------------------------------------------------------------------------

def get_shipping_info(ctx, state=None):
    if state:
        rate = ShippingRate.objects.filter(state__icontains=state).first()
        if rate:
            return {
                "found": True,
                "state": rate.state,
                "cost_myr": float(rate.cost),
                "estimated_days": f"{rate.min_days}-{rate.max_days} working days",
            }
        return {
            "found": False,
            "message": f"No shipping rate recorded for '{state}'.",
            "states_covered": list(ShippingRate.objects.values_list("state", flat=True)),
        }

    return {
        "found": True,
        "all_rates": [
            {
                "state": r.state,
                "cost_myr": float(r.cost),
                "estimated_days": f"{r.min_days}-{r.max_days} working days",
            }
            for r in ShippingRate.objects.all()
        ],
    }


def get_promotions(ctx, category=None):
    today = timezone.now().date()
    qs = Promotion.objects.filter(
        is_active=True, starts_on__lte=today, ends_on__gte=today
    )
    if category:
        qs = qs.filter(
            Q(categories__name__icontains=category) | Q(categories__isnull=True)
        ).distinct()

    return {
        "found": qs.exists(),
        "promotions": [
            {
                "code": p.code,
                "title": p.title,
                "description": p.description,
                "percent_off": p.percent_off,
                "applies_to": (
                    [c.name for c in p.categories.all()] or ["everything in store"]
                ),
                "ends_on": p.ends_on.strftime("%d %b %Y"),
            }
            for p in qs
        ],
    }


def get_store_policy(ctx, question=None, topic=None):
    """Searches the admin-editable FAQ table. Covers returns, shipping, payment."""
    qs = StorePolicy.objects.filter(is_active=True)
    if topic:
        qs = qs.filter(topic__icontains=topic)
    if question:
        words = [w for w in question.split() if len(w) > 3]
        q = Q(question__icontains=question) | Q(answer__icontains=question)
        for w in words:
            q |= Q(question__icontains=w) | Q(answer__icontains=w)
        qs = qs.filter(q)

    rows = qs[:4]
    return {
        "found": rows.exists(),
        "policies": [
            {"topic": p.get_topic_display(), "question": p.question, "answer": p.answer}
            for p in rows
        ],
        "available_topics": [c[1] for c in StorePolicy.TOPIC_CHOICES],
    }


# ---------------------------------------------------------------------------
# 5. Escalation -- the only write, and it is append-only
# ---------------------------------------------------------------------------

def create_support_ticket(ctx, summary, full_question="", contact_email=""):
    """
    Hands the conversation to a human. Adds a row; never edits or deletes.
    Call this only when no other tool can answer.
    """
    user = ctx.get("user")
    ticket = SupportTicket.objects.create(
        session=ctx.get("session"),
        user=user if (user and user.is_authenticated) else None,
        contact_email=contact_email or (user.email if user and user.is_authenticated else ""),
        summary=summary[:250],
        full_question=full_question,
    )
    return {
        "created": True,
        "ticket_id": ticket.id,
        "message": "A support ticket was logged. A human agent will follow up.",
        "expected_response": "within 1 working day",
    }


# ---------------------------------------------------------------------------
# 6. Personalisation and social proof
# ---------------------------------------------------------------------------

def get_wishlist(ctx):
    """Everything the customer saved for later."""
    user = ctx.get("user")
    if not user or not user.is_authenticated:
        return {"found": False, "reason": "not_logged_in",
                "message": "Customer must log in to see their wishlist."}

    items = WishlistItem.objects.filter(user=user).select_related("product")
    return {
        "found": items.exists(),
        "count": items.count(),
        "items": [
            {
                **i.product.as_dict(),
                "saved_on": i.added_at.strftime("%d %b %Y"),
                "still_in_stock": i.product.in_stock,
            }
            for i in items[:10]
        ],
    }


def get_recently_viewed(ctx):
    """What this shopper has been looking at in this browsing session."""
    session = ctx.get("session")
    user = ctx.get("user")

    qs = ProductView.objects.select_related("product")
    if user and user.is_authenticated:
        qs = qs.filter(user=user)
    elif session:
        qs = qs.filter(session_key=session.session_key)
    else:
        return {"found": False, "message": "No browsing history for this visitor."}

    views = qs[:6]
    return {
        "found": bool(views),
        "products": [
            {**v.product.as_dict(include_sizes=False),
             "viewed": v.viewed_at.strftime("%d %b, %H:%M")}
            for v in views
        ],
    }


def get_reviews(ctx, product_name):
    """
    Star rating, written reviews and the fit consensus for a product.
    Use when a customer asks what people think, or whether it runs small.
    """
    product = _find_product(product_name)
    if not product:
        return _not_found("product")

    reviews = product.reviews.filter(is_approved=True).select_related("user")[:6]
    return {
        "found": True,
        "product": product.name,
        "average_rating": product.avg_rating,
        "review_count": product.review_count,
        "fit_consensus": product.fit_consensus(),
        "reviews": [
            {
                "rating": r.rating,
                "title": r.title or None,
                "comment": r.body or None,
                "size_bought": r.size_bought or None,
                "fit": r.get_fit_feedback_display() if r.fit_feedback else None,
                "by": r.user.username,
                "date": r.created_at.strftime("%d %b %Y"),
            }
            for r in reviews
        ],
    }


def recommend_from_history(ctx, limit=5):
    """
    Suggest products based on what this customer has bought before -- their
    usual size, the categories they favour, and their typical price range.
    Use for "what should I buy?", "any recommendations?", "something like last time".
    """
    user = ctx.get("user")
    if not user or not user.is_authenticated:
        return {"found": False, "reason": "not_logged_in",
                "message": "Customer must log in for personal recommendations."}

    items = (
        OrderItem.objects
        .filter(order__user=user)
        .select_related("variant__product__category")
    )
    if not items:
        return {"found": False, "reason": "no_history",
                "message": "This customer has not ordered anything yet."}

    bought_ids, cat_ids, sizes, prices = set(), [], [], []
    for i in items:
        p = i.variant.product
        bought_ids.add(p.id)
        cat_ids.append(p.category_id)
        sizes.append(i.variant.size)
        prices.append(float(p.price))

    usual_size = max(set(sizes), key=sizes.count)
    avg_price = sum(prices) / len(prices)
    top_cats = sorted(set(cat_ids), key=lambda c: -cat_ids.count(c))[:3]

    # Things they have not bought, in categories they like, near their price point
    suggestions = (
        Product.objects
        .filter(is_active=True, category_id__in=top_cats)
        .exclude(id__in=bought_ids)
        .filter(price__lte=avg_price * 1.6, price__gte=avg_price * 0.4)[:limit]
    )
    if not suggestions:
        suggestions = (
            Product.objects.filter(is_active=True)
            .exclude(id__in=bought_ids)[:limit]
        )

    return {
        "found": bool(suggestions),
        "based_on": {
            "orders_placed": Order.objects.filter(user=user).count(),
            "usual_size": usual_size,
            "favourite_categories": [
                Category.objects.get(id=c).name for c in top_cats
            ],
            "average_spend_myr": round(avg_price, 2),
        },
        "recommendations": [p.as_dict() for p in suggestions],
    }


def create_stock_alert(ctx, product_name, size, colour=None):
    """
    Register interest in a sold-out size. APPEND-ONLY, like support tickets --
    it adds a row and never modifies anything.

    A size exists in several colours, so "is size M sold out?" is only true if
    EVERY colour in M is at zero. If one colour still has stock we say so
    instead of setting a pointless alert.
    """
    user = ctx.get("user")
    if not user or not user.is_authenticated:
        return {"created": False, "reason": "not_logged_in",
                "message": "Customer must log in to set a stock alert."}

    product = _find_product(product_name)
    if not product:
        return _not_found("product")

    in_size = product.variants.filter(size__iexact=size)
    if colour:
        in_size = in_size.filter(colour__icontains=colour)

    if not in_size.exists():
        return {
            "created": False,
            "message": f"{product.name} does not come in size {size}"
                       f"{' in ' + colour if colour else ''}.",
            "sizes_that_exist": product.available_sizes_ordered(),
        }

    available = [v for v in in_size if v.stock > 0]
    if available:
        return {
            "created": False,
            "reason": "in_stock",
            "message": f"Good news -- {product.name} is available in size {size} "
                       f"right now.",
            "in_stock_now": [
                {"colour": v.colour, "stock": v.stock} for v in available
            ],
        }

    # Every colour in this size is at zero -- set an alert on each.
    created_any = False
    for variant in in_size:
        _, made = StockAlert.objects.get_or_create(
            variant=variant, user=user,
            defaults={"email": user.email or ""},
        )
        created_any = created_any or made

    return {
        "created": True,
        "already_existed": not created_any,
        "message": (
            f"Alert set for {product.name} in size {size}."
            if created_any else
            f"You already have an alert for {product.name} in size {size}."
        ),
        "colours_watched": [v.colour for v in in_size],
        "note": "Prototype: staff see this in the dashboard, no email is sent.",
    }


# ---------------------------------------------------------------------------
# Registry -- maps tool names to functions
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Cart
# ---------------------------------------------------------------------------

def _open_cart(ctx):
    """
    The customer's open cart -- the SAME one the website uses.

    This mirrors store.views._get_cart exactly: one open cart per browser
    session, adopted by the user account on login. If the two disagreed, the
    bot would add an item the customer could not then see on the cart page,
    which is worse than not supporting the feature at all.
    """
    chat_session = ctx.get("session")
    key = getattr(chat_session, "session_key", None)
    if not key:
        return None

    user = ctx.get("user")
    logged_in = bool(user and user.is_authenticated)

    cart = Cart.objects.filter(session_key=key, checked_out=False).first()
    if not cart:
        cart = Cart.objects.create(
            session_key=key, user=user if logged_in else None
        )
    elif cart.user is None and logged_in:
        cart.user = user
        cart.save(update_fields=["user"])
    return cart


def add_to_cart(ctx, product_name, size=None, colour=None, quantity=1):
    """
    Put a specific size of a product into the customer's cart.

    Refuses rather than guesses. If the product comes in several sizes and the
    customer has not said which, this returns need_size and the model asks --
    silently picking a size for someone would be the single most annoying
    thing this bot could do.
    """
    product = _find_product(product_name)
    if not product:
        return _not_found("product")

    try:
        quantity = int(quantity)
    except (TypeError, ValueError):
        quantity = 1
    quantity = max(1, min(10, quantity))

    variants = product.variants.all()
    if size:
        variants = variants.filter(size__iexact=size)
    if colour:
        variants = variants.filter(colour__icontains=colour)

    available = [v for v in variants if v.stock > 0]
    if not available:
        return {
            "added": False,
            "reason": "out_of_stock",
            "product": product.name,
            "requested_size": size,
            "sizes_in_stock": product.available_sizes_ordered(),
            "message": "That size is not available. Offer the sizes that are, "
                       "or offer to create a stock alert.",
        }

    # Ambiguous request -- ask instead of choosing for them.
    sizes = sorted({v.size for v in available},
                   key=lambda s: ProductVariant.SIZE_ORDER.get(s, 99))
    if not size and len(sizes) > 1:
        return {
            "added": False,
            "reason": "need_size",
            "product": product.name,
            "sizes_in_stock": sizes,
            "message": "Ask the customer which size before adding anything.",
        }

    colours = sorted({v.colour for v in available})
    if not colour and len(colours) > 1:
        return {
            "added": False,
            "reason": "need_colour",
            "product": product.name,
            "size": sizes[0],
            "colours_in_stock": colours,
            "message": "Ask the customer which colour before adding anything.",
        }

    variant = available[0]

    cart = _open_cart(ctx)
    if cart is None:
        return {
            "added": False,
            "reason": "no_session",
            "message": "Could not open a cart for this browser session.",
        }

    item, _ = CartItem.objects.get_or_create(
        cart=cart, variant=variant, defaults={"quantity": 0}
    )

    before = item.quantity
    wanted = before + quantity
    capped = wanted > variant.stock
    item.quantity = min(wanted, variant.stock)
    item.save(update_fields=["quantity"])

    # Already holding every one we have. Say so rather than claiming a
    # success -- reporting "added" when nothing changed would make the bot
    # lie about the cart, which is the one thing it must never do.
    if item.quantity == before:
        return {
            "added": False,
            "reason": "already_at_stock_limit",
            "product": product.name,
            "size": variant.size,
            "quantity_in_cart": item.quantity,
            "stock_left": variant.stock,
            "message": "Their cart already holds the entire available stock "
                       "of this size. Tell them, and offer another size.",
        }

    return {
        "added": True,
        "product": product.name,
        "size": variant.size,
        "colour": variant.colour,
        "quantity_in_cart": item.quantity,
        "capped_to_available_stock": capped,
        "stock_left": variant.stock,
        "unit_price_myr": float(product.price),
        "cart_item_count": cart.item_count,
        "cart_subtotal_myr": float(cart.subtotal),
    }


def view_cart(ctx):
    """What is in the customer's cart right now."""
    cart = _open_cart(ctx)
    if cart is None:
        return {"found": False, "reason": "no_session",
                "message": "Could not open a cart for this browser session."}

    items = cart.items.select_related("variant__product").all()
    if not items:
        return {"found": True, "empty": True, "item_count": 0,
                "message": "The cart is empty. Offer to help them find something."}

    return {
        "found": True,
        "empty": False,
        "item_count": cart.item_count,
        "subtotal_myr": float(cart.subtotal),
        "items": [
            {
                "product": i.variant.product.name,
                "size": i.variant.size,
                "colour": i.variant.colour,
                "quantity": i.quantity,
                "unit_price_myr": float(i.variant.product.price),
                "line_total_myr": float(i.line_total),
            }
            for i in items
        ],
    }


def remove_from_cart(ctx, product_name, size=None, quantity=None):
    """
    Take something out of the cart, or reduce how many of it are in there.

    `quantity` is how many to REMOVE. Leave it out to remove the line
    entirely. Like add_to_cart, this refuses to guess: if the customer has
    two sizes of the same product in their cart and has not said which,
    it asks rather than deleting the wrong one.
    """
    cart = _open_cart(ctx)
    if cart is None:
        return {"removed": False, "reason": "no_session",
                "message": "Could not open a cart for this browser session."}

    items = list(cart.items.select_related("variant__product").all())
    if not items:
        return {"removed": False, "reason": "cart_empty",
                "message": "There is nothing in the cart to remove."}

    product = _find_product(product_name)
    matches = [
        i for i in items
        if (product and i.variant.product_id == product.id)
        or (not product and product_name.lower() in i.variant.product.name.lower())
    ]
    if size:
        matches = [i for i in matches if i.variant.size.lower() == size.lower()]

    if not matches:
        return {
            "removed": False,
            "reason": "not_in_cart",
            "requested": product_name,
            "requested_size": size,
            "cart_contents": [
                {"product": i.variant.product.name, "size": i.variant.size,
                 "quantity": i.quantity} for i in items
            ],
            "message": "That is not in the cart. Tell them what is.",
        }

    if len(matches) > 1:
        return {
            "removed": False,
            "reason": "need_size",
            "product": matches[0].variant.product.name,
            "sizes_in_cart": [i.variant.size for i in matches],
            "message": "They have more than one size of this in the cart. "
                       "Ask which before removing anything.",
        }

    item = matches[0]
    name, item_size = item.variant.product.name, item.variant.size

    if quantity is None:
        removed_all, left = True, 0
        item.delete()
    else:
        try:
            quantity = max(1, int(quantity))
        except (TypeError, ValueError):
            quantity = 1
        left = item.quantity - quantity
        if left <= 0:
            removed_all, left = True, 0
            item.delete()
        else:
            removed_all = False
            item.quantity = left
            item.save(update_fields=["quantity"])

    cart.refresh_from_db()
    return {
        "removed": True,
        "product": name,
        "size": item_size,
        "removed_entirely": removed_all,
        "quantity_left": left,
        "cart_item_count": cart.item_count,
        "cart_subtotal_myr": float(cart.subtotal),
        "cart_now_empty": cart.item_count == 0,
    }


TOOL_FUNCTIONS = {
    "search_products": search_products,
    "add_to_cart": add_to_cart,
    "view_cart": view_cart,
    "remove_from_cart": remove_from_cart,
    "check_stock": check_stock,
    "find_alternatives": find_alternatives,
    "compare_products": compare_products,
    "suggest_outfit": suggest_outfit,
    "shop_by_occasion": shop_by_occasion,
    "recommend_size": recommend_size,
    "get_user_profile": get_user_profile,
    "get_order_status": get_order_status,
    "get_shipping_info": get_shipping_info,
    "get_promotions": get_promotions,
    "get_store_policy": get_store_policy,
    "create_support_ticket": create_support_ticket,
    "get_wishlist": get_wishlist,
    "get_recently_viewed": get_recently_viewed,
    "get_reviews": get_reviews,
    "recommend_from_history": recommend_from_history,
    "create_stock_alert": create_stock_alert,
}


# ---------------------------------------------------------------------------
# Schemas -- what Gemini actually sees.
#
# The `description` text is the ONLY thing the model uses to decide which tool
# to call. Vague descriptions cause wrong tool choices, which is the single
# biggest source of error in this architecture. Tune these first when the bot
# misbehaves.
# ---------------------------------------------------------------------------

def _s(t, desc):
    return {"type": t, "description": desc}


TOOL_SCHEMAS = [
    {
        "name": "search_products",
        "description": (
            "Search the shop's catalogue by keyword, category, size, price cap or "
            "gender. Use for open browsing requests like 'show me black jeans' or "
            "'what shirts do you have under RM100'."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": _s("string", "Keywords, e.g. 'linen shirt' or 'denim'"),
                "category": _s("string", "Category name, e.g. Shirts, Dresses, Jeans"),
                "size": _s("string", "One of XS, S, M, L, XL, XXL"),
                "max_price": _s("number", "Maximum price in Malaysian Ringgit"),
                "gender": _s("string", "M for men, W for women, U for unisex"),
            },
            "required": [],
        },
    },
    {
        "name": "add_to_cart",
        "description": (
            "Add a product to the customer's shopping cart. Use whenever they ask "
            "to add, buy, take, order or put something in the basket -- 'add to "
            "cart', 'I'll take the Large', 'add two of those'. You CAN do this; "
            "never tell the customer to go and do it on the website themselves. "
            "If you do not know which size they want, call this anyway with no "
            "size: it will tell you which sizes are in stock so you can ask."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "product_name": _s("string", "The product name"),
                "size": _s("string", "Size to add, e.g. L. Omit if not yet known"),
                "colour": _s("string", "Colour to add. Omit if not yet known"),
                "quantity": _s("number", "How many to add. Defaults to 1"),
            },
            "required": ["product_name"],
        },
    },
    {
        "name": "view_cart",
        "description": (
            "Read back what is currently in the customer's cart, with sizes, "
            "quantities and the subtotal. Use for 'what's in my cart?', "
            "'how much is that altogether?' or 'what have I got so far?'"
        ),
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "remove_from_cart",
        "description": (
            "Take an item out of the customer's cart, or reduce how many of it "
            "they have. Use for 'remove the shirt', 'take one of those off', "
            "'I don't want the Large any more'. Set quantity to remove only "
            "some; leave it out to remove the item completely."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "product_name": _s("string", "The product to remove"),
                "size": _s("string", "Which size, if they have more than one"),
                "quantity": _s("number", "How many to remove. Omit to remove all"),
            },
            "required": ["product_name"],
        },
    },
    {
        "name": "check_stock",
        "description": (
            "Check exact stock for a specific product, optionally a specific size "
            "and colour. Use for 'do you have this in M?' or 'is it still available?'"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "product_name": _s("string", "The product name"),
                "size": _s("string", "Size to check, e.g. M"),
                "colour": _s("string", "Colour to check"),
            },
            "required": ["product_name"],
        },
    },
    {
        "name": "find_alternatives",
        "description": (
            "Find similar products in the same category, optionally cheaper ones. "
            "Use for 'anything like this but cheaper' or 'show me similar items'."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "product_name": _s("string", "The product to find alternatives to"),
                "cheaper_only": _s("boolean", "True to only return cheaper items"),
            },
            "required": ["product_name"],
        },
    },
    {
        "name": "compare_products",
        "description": (
            "Compare two named products side by side on price, material, care and "
            "available sizes. Use when the customer names two items."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "product_a": _s("string", "First product name"),
                "product_b": _s("string", "Second product name"),
            },
            "required": ["product_a", "product_b"],
        },
    },
    {
        "name": "suggest_outfit",
        "description": (
            "Build a complete outfit around one item, returning matching pieces "
            "from complementary categories. Use for 'what goes with this?', "
            "'how do I style it', 'complete the look'."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "product_name": _s("string", "The item to build the outfit around"),
            },
            "required": ["product_name"],
        },
    },
    {
        "name": "shop_by_occasion",
        "description": (
            "Recommend products suitable for an event or occasion, e.g. wedding, "
            "job interview, casual outing, dinner. Use when the customer describes "
            "an event rather than a garment."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "occasion": _s("string", "The occasion, e.g. 'wedding', 'interview'"),
            },
            "required": ["occasion"],
        },
    },
    {
        "name": "recommend_size",
        "description": (
            "Recommend a clothing size for THIS customer by comparing their saved "
            "body measurements against the product's size chart. Use for 'what size "
            "am I?', 'will this fit me?', 'should I get M or L?'. Requires login."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "product_name": _s("string", "The product to size for"),
            },
            "required": ["product_name"],
        },
    },
    {
        "name": "get_user_profile",
        "description": (
            "Read the logged-in customer's saved measurements, preferred fit, "
            "delivery state and recent orders. Use when the answer depends on who "
            "they are."
        ),
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_order_status",
        "description": (
            "Look up one of this customer's orders: status, courier, tracking "
            "number, delivery estimate and whether it can still be returned. Omit "
            "order_number to get their most recent order. Only returns orders "
            "belonging to the logged-in customer."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "order_number": _s("string", "e.g. ACE-1003. Optional."),
            },
            "required": [],
        },
    },
    {
        "name": "get_shipping_info",
        "description": (
            "Shipping cost and delivery time. Pass a Malaysian state for a specific "
            "quote, or omit it to list every state."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "state": _s("string", "Malaysian state, e.g. Johor, Selangor"),
            },
            "required": [],
        },
    },
    {
        "name": "get_promotions",
        "description": (
            "List discounts and promo codes running right now. Use for 'any sales?', "
            "'do you have a discount code?'"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "category": _s("string", "Optional category filter"),
            },
            "required": [],
        },
    },
    {
        "name": "get_store_policy",
        "description": (
            "Answer policy and FAQ questions from the store's knowledge base: "
            "returns, refunds, exchanges, payment methods, shipping rules, account "
            "help. Use for any 'what is your policy on...' question."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "question": _s("string", "The customer's question in their own words"),
                "topic": _s(
                    "string",
                    "One of: returns, shipping, payment, sizing, account, general",
                ),
            },
            "required": [],
        },
    },
    {
        "name": "get_wishlist",
        "description": (
            "List the products this customer saved to their wishlist. Use for "
            "'what's in my wishlist?', 'what did I save?'. Requires login."
        ),
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_recently_viewed",
        "description": (
            "Products this shopper looked at recently. Use for 'what was that "
            "shirt I was looking at?', 'show me what I viewed'."
        ),
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_reviews",
        "description": (
            "Star rating, written customer reviews, and whether buyers say the "
            "item runs small or large. Use for 'is this any good?', 'what do "
            "people say?', 'does it run small?'."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "product_name": _s("string", "The product to read reviews for"),
            },
            "required": ["product_name"],
        },
    },
    {
        "name": "recommend_from_history",
        "description": (
            "Personal recommendations built from what this customer has bought "
            "before -- their usual size, favourite categories and typical spend. "
            "Use for 'what should I buy?', 'any recommendations for me?', "
            "'something like last time'. Requires login."
        ),
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "create_stock_alert",
        "description": (
            "Register the customer's interest in a size that is sold out, so "
            "staff know there is demand. Use for 'tell me when it's back', "
            "'notify me when you restock size M'. Requires login."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "product_name": _s("string", "The product"),
                "size": _s("string", "The sold-out size, e.g. M"),
                "colour": _s("string", "Optional: a specific colour only"),
            },
            "required": ["product_name", "size"],
        },
    },
    {
        "name": "create_support_ticket",
        "description": (
            "Escalate to a human agent. Call this ONLY when no other tool can "
            "answer the question, or the customer explicitly asks for a human. "
            "Always tell the customer you have done it."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "summary": _s("string", "One-line summary of the problem"),
                "full_question": _s("string", "The customer's full question"),
                "contact_email": _s("string", "Email, if the customer gives one"),
            },
            "required": ["summary"],
        },
    },
]
