"""
Seed the database with a realistic fashion catalogue.

    python manage.py seed_data          # add data, keep what exists
    python manage.py seed_data --fresh  # wipe store data first

Creates: 8 categories with outfit-pairing rules, style tags, occasions,
40 products with variants AND size charts, shipping rates for all Malaysian
states, promotions, store policies, and two demo customers with measurements
and past orders.

The demo customers matter: without a logged-in user who has measurements and
orders, you cannot demonstrate recommend_size or get_order_status.

    Login:  demo / demo12345      (chest 98 - lands on L)
            aisyah / demo12345    (chest 86 - lands on S)
"""

import random
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone
from django.utils.text import slugify

from store.models import (
    Category, StyleTag, Occasion, Product, ProductVariant, SizeChart,
    UserProfile, Order, OrderItem, ShippingRate, Promotion, StorePolicy,
    Review, WishlistItem,
)

SIZES = ["XS", "S", "M", "L", "XL", "XXL"]

# UK shoe sizes, stored without the space so they fit the 5-char column.
SHOE_SIZES = ["UK5", "UK6", "UK7", "UK8", "UK9", "UK10", "UK11"]

# Foot length in centimetres for each UK size. This is what recommend_size
# compares a customer's shoe_size_uk against, exactly as SIZE_BANDS is used
# for garments. Real UK sizing runs about 1/3 cm per half size.
SHOE_BANDS = {
    "UK5": (23.5, 24.1), "UK6": (24.2, 24.8), "UK7": (24.9, 25.7),
    "UK8": (25.8, 26.5), "UK9": (26.6, 27.3), "UK10": (27.4, 28.1),
    "UK11": (28.2, 29.0),
}

# Base chest measurement per size; waist and hip are derived from it.
SIZE_BANDS = {
    "XS": (78, 85), "S": (86, 91), "M": (92, 97),
    "L": (98, 103), "XL": (104, 110), "XXL": (111, 118),
}

CDN = "https://cdn.dummyjson.com/product-images"

# (name, pairs_with, size_system)
CATEGORIES = [
    ("Shirts",     ["Shoes", "Watches", "Sunglasses"],            "apparel"),
    ("Tops",       ["Shoes", "Bags", "Jewellery"],                "apparel"),
    ("Dresses",    ["Shoes", "Bags", "Jewellery"],                "apparel"),
    ("Shoes",      ["Shirts", "Tops", "Dresses"],                 "footwear"),
    ("Bags",       ["Dresses", "Tops", "Shoes"],                  "one_size"),
    ("Watches",    ["Shirts", "Shoes"],                           "one_size"),
    ("Sunglasses", ["Shirts", "Tops", "Dresses"],                 "one_size"),
    ("Jewellery",  ["Dresses", "Tops"],                           "one_size"),
]

STYLE_TAGS = ["formal", "smart casual", "casual", "streetwear", "minimalist", "sporty"]

OCCASIONS = [
    ("Wedding", "Formal guest attire - tailored pieces, elegant shoes, refined accessories."),
    ("Job Interview", "Conservative and neat. Shirt, closed shoes, understated watch."),
    ("Casual Outing", "Comfortable everyday wear for weekends and cafes."),
    ("Dinner Date", "Smart casual, a step up from daily wear."),
    ("Office", "Business casual suitable for a Malaysian office."),
    ("Sports", "Breathable, flexible pieces for training and the gym."),
]

# (name, category, price, material, gender, style tags, occasions, photo path)
PRODUCTS = [
    # ---- SHIRTS (sized) ----
    ("Oxford Cotton Shirt", "Shirts", 89, "100% cotton", "M",
     ["formal", "smart casual"], ["Office", "Job Interview", "Wedding"],
     "mens-shirts/men-check-shirt/1.webp"),
    ("Blue Check Flannel Shirt", "Shirts", 119, "Brushed cotton flannel", "M",
     ["casual", "smart casual"], ["Casual Outing"],
     "mens-shirts/blue-%26-black-check-shirt/1.webp"),
    ("Classic Plaid Shirt", "Shirts", 105, "Cotton twill", "M",
     ["casual"], ["Casual Outing", "Dinner Date"],
     "mens-shirts/man-plaid-shirt/1.webp"),
    ("Short Sleeve Resort Shirt", "Shirts", 99, "Viscose blend", "U",
     ["casual", "smart casual"], ["Casual Outing", "Dinner Date"],
     "mens-shirts/man-short-sleeve-shirt/1.webp"),
    ("Graphic Cotton Tee", "Shirts", 59, "Cotton jersey", "U",
     ["streetwear", "casual"], ["Casual Outing", "Sports"],
     "mens-shirts/gigabyte-aorus-men-tshirt/1.webp"),

    # ---- TOPS (sized) ----
    ("Blue Tiered Frock", "Tops", 129, "Cotton poplin", "W",
     ["casual", "smart casual"], ["Casual Outing", "Dinner Date"],
     "tops/blue-frock/1.webp"),
    ("Summer Day Dress", "Tops", 115, "Linen blend", "W",
     ["casual"], ["Casual Outing"],
     "tops/girl-summer-dress/1.webp"),
    ("Grey Knit Dress", "Tops", 145, "Rib knit", "W",
     ["minimalist", "smart casual"], ["Office", "Dinner Date"],
     "tops/gray-dress/1.webp"),
    ("Short Ruffle Frock", "Tops", 109, "Chiffon", "W",
     ["casual"], ["Casual Outing", "Dinner Date"],
     "tops/short-frock/1.webp"),
    ("Tartan Wool Dress", "Tops", 169, "Wool blend", "W",
     ["smart casual", "formal"], ["Office", "Wedding"],
     "tops/tartan-dress/1.webp"),

    # ---- DRESSES (sized) ----
    ("Black Evening Gown", "Dresses", 289, "Satin crepe", "W",
     ["formal"], ["Wedding", "Dinner Date"],
     "womens-dresses/black-women%27s-gown/1.webp"),
    ("Corset Leather Skirt Set", "Dresses", 245, "Faux leather", "W",
     ["streetwear", "formal"], ["Dinner Date"],
     "womens-dresses/corset-leather-with-skirt/1.webp"),
    ("Corset Midi Skirt Set", "Dresses", 229, "Cotton sateen", "W",
     ["formal", "minimalist"], ["Dinner Date", "Wedding"],
     "womens-dresses/corset-with-black-skirt/1.webp"),
    ("Pea Green Midi Dress", "Dresses", 199, "Viscose", "W",
     ["smart casual"], ["Office", "Casual Outing"],
     "womens-dresses/dress-pea/1.webp"),
    ("Red & Black Tailored Suit", "Dresses", 359, "Wool blend", "W",
     ["formal"], ["Office", "Job Interview", "Wedding"],
     "womens-dresses/marni-red-%26-black-suit/1.webp"),

    # ---- SHOES (sized) ----
    ("Air Jordan 1 Retro", "Shoes", 549, "Leather and rubber", "U",
     ["streetwear", "sporty"], ["Casual Outing"],
     "mens-shoes/nike-air-jordan-1-red-and-black/1.webp"),
    ("Baseball Cleats", "Shoes", 299, "Synthetic mesh", "M",
     ["sporty"], ["Sports"],
     "mens-shoes/nike-baseball-cleats/1.webp"),
    ("Puma Future Rider Trainers", "Shoes", 329, "Suede and mesh", "U",
     ["sporty", "casual"], ["Casual Outing", "Sports"],
     "mens-shoes/puma-future-rider-trainers/1.webp"),
    ("Off White Court Sneakers", "Shoes", 379, "Leather", "U",
     ["streetwear", "minimalist"], ["Casual Outing"],
     "mens-shoes/sports-sneakers-off-white-%26-red/1.webp"),
    ("Low Top Canvas Sneakers", "Shoes", 189, "Canvas", "U",
     ["casual", "minimalist"], ["Casual Outing"],
     "mens-shoes/sports-sneakers-off-white-red/1.webp"),
    ("Leather Slide Sandals", "Shoes", 149, "Full grain leather", "W",
     ["casual"], ["Casual Outing"],
     "womens-shoes/black-%26-brown-slipper/1.webp"),
    ("Calvin Klein Heels", "Shoes", 429, "Patent leather", "W",
     ["formal"], ["Office", "Dinner Date", "Wedding"],
     "womens-shoes/calvin-klein-heel-shoes/1.webp"),
    ("Golden Party Heels", "Shoes", 349, "Metallic leather", "W",
     ["formal"], ["Wedding", "Dinner Date"],
     "womens-shoes/golden-shoes-woman/1.webp"),
    ("Pampi Flat Shoes", "Shoes", 179, "Soft leather", "W",
     ["minimalist", "casual"], ["Office", "Casual Outing"],
     "womens-shoes/pampi-shoes/1.webp"),
    ("Red Statement Heels", "Shoes", 389, "Suede", "W",
     ["formal"], ["Dinner Date", "Wedding"],
     "womens-shoes/red-shoes/1.webp"),

    # ---- BAGS (one size) ----
    ("Blue Structured Handbag", "Bags", 259, "Saffiano leather", "W",
     ["formal", "minimalist"], ["Office", "Wedding"],
     "womens-bags/blue-women%27s-handbag/1.webp"),
    ("Heshe Leather Tote", "Bags", 319, "Full grain leather", "W",
     ["smart casual"], ["Office", "Casual Outing"],
     "womens-bags/heshe-women%27s-leather-bag/1.webp"),
    ("Prada Shoulder Bag", "Bags", 899, "Nappa leather", "W",
     ["formal"], ["Wedding", "Dinner Date"],
     "womens-bags/prada-women-bag/1.webp"),
    ("White Faux Leather Backpack", "Bags", 189, "Faux leather", "U",
     ["casual", "streetwear"], ["Casual Outing"],
     "womens-bags/white-faux-leather-backpack/1.webp"),
    ("Black Everyday Handbag", "Bags", 229, "Pebbled leather", "W",
     ["minimalist"], ["Office", "Casual Outing"],
     "womens-bags/women-handbag-black/1.webp"),

    # ---- WATCHES (one size) ----
    ("Brown Leather Belt Watch", "Watches", 459, "Stainless steel, leather strap", "M",
     ["smart casual", "formal"], ["Office", "Job Interview"],
     "mens-watches/brown-leather-belt-watch/1.webp"),
    ("Longines Master Collection", "Watches", 2890, "Stainless steel", "M",
     ["formal"], ["Wedding", "Office"],
     "mens-watches/longines-master-collection/1.webp"),
    ("Rolex Cellini Black Dial", "Watches", 3990, "18k gold", "M",
     ["formal"], ["Wedding"],
     "mens-watches/rolex-cellini-date-black-dial/1.webp"),
    ("Rolex Cellini Moonphase", "Watches", 4290, "18k gold", "M",
     ["formal"], ["Wedding"],
     "mens-watches/rolex-cellini-moonphase/1.webp"),
    ("Rolex Datejust", "Watches", 3590, "Oystersteel", "U",
     ["formal", "minimalist"], ["Office", "Wedding"],
     "mens-watches/rolex-datejust/1.webp"),
    ("Rolex Submariner", "Watches", 4590, "Oystersteel", "M",
     ["sporty", "formal"], ["Casual Outing", "Sports"],
     "mens-watches/rolex-submariner-watch/1.webp"),

    # ---- SUNGLASSES (one size) ----
    ("Black Sun Glasses", "Sunglasses", 129, "Acetate frame", "U",
     ["minimalist", "casual"], ["Casual Outing"],
     "sunglasses/black-sun-glasses/1.webp"),
    ("Classic Sun Glasses", "Sunglasses", 149, "Metal frame", "U",
     ["smart casual"], ["Casual Outing", "Office"],
     "sunglasses/classic-sun-glasses/1.webp"),
    ("Green & Black Frames", "Sunglasses", 139, "Acetate frame", "U",
     ["streetwear"], ["Casual Outing"],
     "sunglasses/green-and-black-glasses/1.webp"),
    ("Party Glasses", "Sunglasses", 79, "Plastic frame", "U",
     ["streetwear", "casual"], ["Casual Outing"],
     "sunglasses/party-glasses/1.webp"),
    ("Everyday Sunglasses", "Sunglasses", 119, "Polycarbonate", "U",
     ["casual", "sporty"], ["Casual Outing", "Sports"],
     "sunglasses/sunglasses/1.webp"),

    # ---- JEWELLERY (one size) ----
    ("Green Crystal Earrings", "Jewellery", 189, "Sterling silver, crystal", "W",
     ["formal"], ["Wedding", "Dinner Date"],
     "womens-jewellery/green-crystal-earring/1.webp"),
    ("Green Oval Earrings", "Jewellery", 159, "Gold plated", "W",
     ["formal", "minimalist"], ["Dinner Date", "Office"],
     "womens-jewellery/green-oval-earring/1.webp"),
    ("Tropical Drop Earrings", "Jewellery", 139, "Enamel and brass", "W",
     ["casual"], ["Casual Outing", "Dinner Date"],
     "womens-jewellery/tropical-earring/1.webp"),
]

STATES = [
    ("Johor", 8, 2, 4), ("Selangor", 5, 1, 3), ("Kuala Lumpur", 5, 1, 2),
    ("Penang", 7, 2, 4), ("Perak", 7, 2, 4), ("Melaka", 7, 2, 4),
    ("Negeri Sembilan", 7, 2, 4), ("Pahang", 9, 3, 5), ("Kedah", 9, 3, 5),
    ("Kelantan", 10, 3, 6), ("Terengganu", 10, 3, 6), ("Perlis", 10, 3, 6),
    ("Sabah", 18, 5, 9), ("Sarawak", 18, 5, 9),
]

POLICIES = [
    ("returns", "What is your return policy?",
     "You may return any unworn item with tags attached within 14 days of delivery "
     "for a full refund. Sale items are exchange only."),
    ("returns", "How do I start a return?",
     "Open your order in My Orders and click Request Return, or ask ACE BOT to raise "
     "a ticket. We send a prepaid label within one working day."),
    ("returns", "When will I get my refund?",
     "Refunds are processed within 5 working days of us receiving the item, back to "
     "your original payment method."),
    ("shipping", "How much is delivery?",
     "Delivery is RM5 to RM18 depending on your state. West Malaysia is RM5 to RM10; "
     "Sabah and Sarawak are RM18. Free shipping on orders above RM250."),
    ("shipping", "Do you ship internationally?",
     "Not at the moment. We deliver within Malaysia only."),
    ("payment", "What payment methods do you accept?",
     "FPX online banking, Visa, Mastercard, GrabPay and Touch n Go eWallet."),
    ("sizing", "How do I know what size to order?",
     "Save your chest, waist and hip measurements in your profile, then ask ACE BOT "
     "on any product page and it will compare them to that item's size chart."),
    ("sizing", "What if the size does not fit?",
     "Exchange it free within 14 days. We cover the return postage on your first "
     "exchange for each order."),
    ("account", "How do I change my password?",
     "Go to your profile page and choose Change Password, or use the Forgot Password "
     "link on the login screen."),
    ("general", "What are your customer service hours?",
     "ACE BOT answers 24 hours a day. Human agents are available Monday to Friday, "
     "9am to 6pm Malaysian time."),
]


class Command(BaseCommand):
    help = "Seed the ACE BOT database with demo catalogue and customers"

    def add_arguments(self, parser):
        parser.add_argument(
            "--fresh", action="store_true",
            help="Delete existing store data before seeding",
        )

    def handle(self, *args, **options):
        random.seed(42)  # reproducible demo data

        if options["fresh"]:
            self.stdout.write("Clearing existing store data...")
            Review.objects.all().delete()
            WishlistItem.objects.all().delete()
            OrderItem.objects.all().delete()
            Order.objects.all().delete()
            SizeChart.objects.all().delete()
            ProductVariant.objects.all().delete()
            Product.objects.all().delete()
            Category.objects.all().delete()
            StyleTag.objects.all().delete()
            Occasion.objects.all().delete()
            ShippingRate.objects.all().delete()
            Promotion.objects.all().delete()
            StorePolicy.objects.all().delete()

        cats = self._categories()
        tags = self._style_tags()
        occs = self._occasions()
        self._products(cats, tags, occs)
        self._shipping()
        self._promotions(cats)
        self._policies()
        self._customers()
        self._reviews_and_wishlist()

        self.stdout.write(self.style.SUCCESS(
            f"\nDone. {Product.objects.count()} products, "
            f"{ProductVariant.objects.count()} variants, "
            f"{SizeChart.objects.count()} size chart rows, "
            f"{Order.objects.count()} orders.\n"
        ))
        self.stdout.write(
            "Demo logins:  demo / demo12345   (chest 98cm -> size L)\n"
            "              aisyah / demo12345 (chest 86cm -> size S)\n\n"
            "Try asking ACE BOT: 'will the oxford shirt fit me?'\n"
        )

    # -- builders ----------------------------------------------------------

    def _categories(self):
        made = {}
        for name, _partners, system in CATEGORIES:
            cat, _ = Category.objects.get_or_create(
                name=name, defaults={"slug": slugify(name), "size_system": system}
            )
            cat.size_system = system
            cat.save(update_fields=["size_system"])
            made[name] = cat
        # Second pass: wire up the outfit-pairing graph
        for name, partners, _system in CATEGORIES:
            made[name].pairs_with.set([made[p] for p in partners if p in made])
        self.stdout.write(f"  {len(made)} categories (with pairing rules)")
        return made

    def _style_tags(self):
        made = {}
        for name in STYLE_TAGS:
            made[name], _ = StyleTag.objects.get_or_create(name=name)
        self.stdout.write(f"  {len(made)} style tags")
        return made

    def _occasions(self):
        made = {}
        for name, desc in OCCASIONS:
            made[name], _ = Occasion.objects.get_or_create(
                name=name, defaults={"description": desc}
            )
        self.stdout.write(f"  {len(made)} occasions")
        return made

    def _products(self, cats, tags, occs):
        colours = ["Black", "White", "Navy", "Beige", "Olive"]
        count = 0

        for name, cat, price, material, gender, style, occasions, photo in PRODUCTS:
            product, created = Product.objects.get_or_create(
                slug=slugify(name),
                defaults={
                    "name": name,
                    "category": cats[cat],
                    "description": (
                        f"A {style[0]} {name.lower()} cut from {material.lower()}. "
                        f"Designed for everyday wear with a comfortable, considered fit."
                    ),
                    "material": material,
                    "care_instructions": random.choice([
                        "Machine wash cold, hang dry",
                        "Hand wash cold, do not tumble dry",
                        "Dry clean only",
                        "Machine wash warm, tumble dry low",
                    ]),
                    "gender": gender,
                    "price": Decimal(price),
                    "image_url": f"{CDN}/{photo}",
                },
            )
            if not created:
                continue

            product.style_tags.set([tags[s] for s in style if s in tags])
            product.occasions.set([occs[o] for o in occasions if o in occs])

            system = cats[cat].size_system

            # Accessories genuinely have no size. One variant, labelled so,
            # and no size chart -- previously these were given size "M",
            # which showed a garment size on a wristwatch.
            if system == Category.ONE_SIZE:
                ProductVariant.objects.get_or_create(
                    product=product, size=ProductVariant.ONE_SIZE,
                    colour="One size",
                    defaults={
                        "sku": f"{slugify(name)[:16].upper()}-OS",
                        "stock": random.choice([4, 7, 11, 15, 22]),
                    },
                )
                count += 1
                continue

            # Footwear: UK numeric sizes, and a chart of foot lengths rather
            # than chest measurements. Shoes used to be given S/M/L/XL and a
            # chest chart, so the assistant sized a shoe from a chest.
            if system == Category.FOOTWEAR:
                for size in SHOE_SIZES:
                    for colour in random.sample(colours, 2):
                        ProductVariant.objects.get_or_create(
                            product=product, size=size, colour=colour,
                            defaults={
                                "sku": f"{slugify(name)[:12].upper()}-{size}-{colour[:3].upper()}",
                                "stock": random.choice([0, 3, 5, 8, 12, 20]),
                            },
                        )
                for size in SHOE_SIZES:
                    low, high = SHOE_BANDS[size]
                    SizeChart.objects.get_or_create(
                        product=product, size=size,
                        defaults={
                            "foot_min_cm": low, "foot_max_cm": high,
                        },
                    )
                count += 1
                continue

            # Apparel: XS-XXL, sized from chest, waist and hip.
            for size in SIZES:
                for colour in random.sample(colours, 2):
                    ProductVariant.objects.get_or_create(
                        product=product, size=size, colour=colour,
                        defaults={
                            "sku": f"{slugify(name)[:12].upper()}-{size}-{colour[:3].upper()}",
                            "stock": random.choice([0, 3, 5, 8, 12, 20]),
                        },
                    )

            for size in SIZES:
                chest_min, chest_max = SIZE_BANDS[size]
                SizeChart.objects.get_or_create(
                    product=product, size=size,
                    defaults={
                        "chest_min_cm": chest_min, "chest_max_cm": chest_max,
                        "waist_min_cm": chest_min - 12, "waist_max_cm": chest_max - 12,
                        "hip_min_cm": chest_min + 2, "hip_max_cm": chest_max + 2,
                    },
                )
            count += 1

        self.stdout.write(f"  {count} products with variants and size charts")

    def _shipping(self):
        for state, cost, lo, hi in STATES:
            ShippingRate.objects.get_or_create(
                state=state,
                defaults={"cost": Decimal(cost), "min_days": lo, "max_days": hi},
            )
        self.stdout.write(f"  {len(STATES)} shipping rates")

    def _promotions(self, cats):
        today = timezone.now().date()
        promos = [
            ("RAYA15", "Raya Sale", "15% off everything", 15, [], 0, 30),
            ("DENIM20", "Denim Week", "20% off all jeans", 20, ["Jeans"], -3, 10),
            ("NEWBIE10", "First Order", "10% off your first order", 10, [], -30, 60),
        ]
        for code, title, desc, pct, cat_names, start_off, end_off in promos:
            promo, created = Promotion.objects.get_or_create(
                code=code,
                defaults={
                    "title": title, "description": desc, "percent_off": pct,
                    "starts_on": today + timedelta(days=start_off),
                    "ends_on": today + timedelta(days=end_off),
                },
            )
            if created and cat_names:
                promo.categories.set([cats[c] for c in cat_names if c in cats])
        self.stdout.write(f"  {len(promos)} promotions")

    def _policies(self):
        for topic, question, answer in POLICIES:
            StorePolicy.objects.get_or_create(
                question=question, defaults={"topic": topic, "answer": answer}
            )
        self.stdout.write(f"  {len(POLICIES)} store policies")

    def _customers(self):
        """Two demo customers with measurements and order history."""
        people = [
            # username, first, chest, waist, hip, height, fit, state
            ("demo", "Demo", 98, 86, 100, 175, "regular", "Johor"),
            ("aisyah", "Aisyah", 86, 70, 92, 162, "slim", "Selangor"),
        ]

        for username, first, chest, waist, hip, height, fit, state in people:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={"first_name": first, "email": f"{username}@example.com"},
            )
            if created:
                user.set_password("demo12345")
                user.save()

            profile, _ = UserProfile.objects.get_or_create(user=user)
            profile.chest_cm = chest
            profile.waist_cm = waist
            profile.hip_cm = hip
            profile.height_cm = height
            profile.weight_kg = round(height - 105)
            profile.preferred_fit = fit
            profile.state = state
            profile.save()

            if user.orders.exists():
                continue

            # Three orders in different states so the bot has something to report
            variants = list(ProductVariant.objects.filter(stock__gt=0)[:30])
            if not variants:
                continue

            for i, status in enumerate(["delivered", "shipped", "packed"]):
                picked = random.sample(variants, 2)
                subtotal = sum(v.product.price for v in picked)
                rate = ShippingRate.objects.filter(state=state).first()
                fee = rate.cost if rate else Decimal("10.00")

                order = Order.objects.create(
                    order_number=f"ACE-{1000 + i + (0 if username == 'demo' else 50)}",
                    user=user,
                    status=status,
                    subtotal=subtotal,
                    shipping_fee=fee,
                    total=subtotal + fee,
                    recipient_name=first,
                    shipping_address=f"12 Jalan Contoh, 81100 {state}",
                    shipping_state=state,
                    courier=random.choice(["J&T Express", "Pos Laju", "Ninja Van"]),
                    tracking_number="MY" + "".join(random.choices("0123456789", k=9)),
                    estimated_delivery=timezone.now().date() + timedelta(days=3 + i),
                )
                for v in picked:
                    OrderItem.objects.create(
                        order=order, variant=v, quantity=1, unit_price=v.product.price
                    )

        self.stdout.write("  2 demo customers with measurements and 3 orders each")

    def _reviews_and_wishlist(self):
        """
        Reviews only from people who actually bought the item -- the same
        verified-purchase rule the site enforces. Wishlist gets a few saves so
        get_wishlist() has something to return in a demo.
        """
        blurbs = [
            (5, "Exactly as described", "Fabric feels premium and the fit is spot on. ACE BOT said L and it was right.", "true"),
            (5, "Buying another", "Second one I've ordered. Washes well, colour hasn't faded.", "true"),
            (4, "Good, sizing is snug", "Quality is great but it's a little tight across the shoulders. Size up.", "small"),
            (4, "Happy with it", "Arrived in three days. Looks better in person than the photos.", "true"),
            (3, "Decent for the price", "Nothing wrong with it, just a bit plainer than I expected.", "true"),
            (5, "Perfect fit", "The size recommendation was accurate. Saved me a return.", "true"),
            (4, "Runs a bit big", "Comfortable, but roomier than expected. I'd size down next time.", "large"),
            (2, "Not for me", "Material feels thinner than I hoped. Returned it without trouble.", "small"),
        ]

        made = 0
        for item in OrderItem.objects.select_related("order__user", "variant__product"):
            product, user = item.variant.product, item.order.user
            if Review.objects.filter(product=product, user=user).exists():
                continue
            if random.random() > 0.75:      # not everyone reviews
                continue
            rating, title, body, fit = random.choice(blurbs)
            Review.objects.create(
                product=product, user=user, rating=rating, title=title,
                body=body, size_bought=item.variant.size, fit_feedback=fit,
            )
            made += 1

        saves = 0
        for user in User.objects.filter(is_staff=False):
            for product in random.sample(list(Product.objects.filter(is_active=True)), 4):
                _, created = WishlistItem.objects.get_or_create(user=user, product=product)
                saves += 1 if created else 0

        self.stdout.write(f"  {made} verified reviews, {saves} wishlist saves")
