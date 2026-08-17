"""
Custom staff dashboard at /manage/.

Django's built-in admin (still at /admin/) is powerful but looks like a
developer tool. This is the operator-facing panel: a sidebar, a dashboard with
live figures, and clean list pages.

Everything here is READ + light edit; deep editing still happens in /admin/.
"""

from datetime import timedelta

from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Sum, Count, Avg, Q
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone

from store.models import (
    Product, ProductVariant, Order, OrderItem, Category,
    UserProfile, Promotion, StorePolicy, ShippingRate,
)
from chatbot.models import ChatSession, ChatLog, SupportTicket
from django.contrib.auth.models import User


def _nav(active):
    return {"active": active}


@staff_member_required
def dashboard(request):
    now = timezone.now()
    week_ago = now - timedelta(days=7)

    orders = Order.objects.exclude(status="cancelled")
    logs = ChatLog.objects.all()

    # Headline figures
    revenue = orders.aggregate(t=Sum("total"))["t"] or 0
    revenue_week = orders.filter(placed_at__gte=week_ago).aggregate(t=Sum("total"))["t"] or 0
    avg_ms = logs.exclude(response_time_ms=None).aggregate(a=Avg("response_time_ms"))["a"]

    helpful = logs.filter(was_helpful=True).count()
    rated = logs.exclude(was_helpful=None).count()
    resolution = round(helpful / rated * 100) if rated else None

    # Tool usage -- which features customers actually use
    tool_counts = {}
    for row in logs.exclude(tools_called=[]).values_list("tools_called", flat=True):
        for t in (row or []):
            tool_counts[t] = tool_counts.get(t, 0) + 1
    tools = sorted(tool_counts.items(), key=lambda x: -x[1])[:8]
    tool_max = tools[0][1] if tools else 1

    # Orders per status, for the little bar strip
    status_rows = (
        Order.objects.values("status")
        .annotate(n=Count("id"))
        .order_by("-n")
    )

    voice = logs.filter(input_mode="voice").count()
    text = logs.filter(input_mode="text").count()

    return render(request, "manage/dashboard.html", {
        **_nav("dashboard"),
        "revenue": revenue,
        "revenue_week": revenue_week,
        "order_count": orders.count(),
        "orders_week": orders.filter(placed_at__gte=week_ago).count(),
        "product_count": Product.objects.filter(is_active=True).count(),
        "customer_count": User.objects.filter(is_staff=False).count(),
        "session_count": ChatSession.objects.count(),
        "turn_count": logs.count(),
        "avg_ms": round(avg_ms) if avg_ms else None,
        "resolution": resolution,
        "rated": rated,
        "voice": voice,
        "text": text,
        "voice_pct": round(voice / (voice + text) * 100) if (voice + text) else 0,
        "tools": tools,
        "tool_max": tool_max,
        "status_rows": status_rows,
        "recent_orders": Order.objects.select_related("user")[:8],
        "low_stock": ProductVariant.objects.filter(stock__lte=3).select_related("product")[:8],
        "open_tickets": SupportTicket.objects.filter(status="open")[:5],
        "recent_chats": logs.select_related("session")[:6],
        "no_chart": Product.objects.filter(size_chart__isnull=True).count(),
    })


@staff_member_required
def products(request):
    qs = Product.objects.select_related("category").prefetch_related("variants", "size_chart")
    q = request.GET.get("q", "").strip()
    cat = request.GET.get("category", "")
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(material__icontains=q))
    if cat:
        qs = qs.filter(category__slug=cat)
    return render(request, "manage/products.html", {
        **_nav("products"),
        "products": qs,
        "categories": Category.objects.all(),
        "q": q, "cat": cat,
    })


@staff_member_required
def orders(request):
    qs = Order.objects.select_related("user").prefetch_related("items")
    status = request.GET.get("status", "")
    q = request.GET.get("q", "").strip()
    if status:
        qs = qs.filter(status=status)
    if q:
        qs = qs.filter(Q(order_number__icontains=q) | Q(user__username__icontains=q))
    return render(request, "manage/orders.html", {
        **_nav("orders"),
        "orders": qs,
        "statuses": Order.STATUS_CHOICES,
        "status": status, "q": q,
    })


@staff_member_required
def order_update(request, order_number):
    """Advance an order's status from the dashboard."""
    order = get_object_or_404(Order, order_number=order_number)
    new = request.POST.get("status")
    if new in dict(Order.STATUS_CHOICES):
        order.status = new
        order.save(update_fields=["status"])
    return redirect("manage:orders")


@staff_member_required
def customers(request):
    qs = User.objects.filter(is_staff=False).prefetch_related("orders")
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(username__icontains=q) | Q(email__icontains=q))
    rows = []
    for u in qs:
        p = getattr(u, "profile", None)
        rows.append({
            "user": u,
            "profile": p,
            "orders": u.orders.count(),
            "spent": u.orders.exclude(status="cancelled").aggregate(t=Sum("total"))["t"] or 0,
            "sized": bool(p and p.has_measurements),
        })
    return render(request, "manage/customers.html", {
        **_nav("customers"), "rows": rows, "q": q,
    })


@staff_member_required
def chat_analytics(request):
    logs = ChatLog.objects.select_related("session", "session__user")
    mode = request.GET.get("mode", "")
    if mode:
        logs = logs.filter(input_mode=mode)

    tool_counts = {}
    for row in ChatLog.objects.values_list("tools_called", flat=True):
        for t in (row or []):
            tool_counts[t] = tool_counts.get(t, 0) + 1
    tools = sorted(tool_counts.items(), key=lambda x: -x[1])
    tool_max = tools[0][1] if tools else 1

    errors = ChatLog.objects.exclude(error="").count()

    return render(request, "manage/chat.html", {
        **_nav("chat"),
        "logs": logs[:120],
        "sessions": ChatSession.objects.select_related("user")[:20],
        "tools": tools, "tool_max": tool_max,
        "total": ChatLog.objects.count(),
        "errors": errors,
        "mode": mode,
        "tickets": SupportTicket.objects.select_related("user")[:20],
    })


@staff_member_required
def content(request):
    """Everything the bot says that staff can edit: promos, policies, shipping."""
    return render(request, "manage/content.html", {
        **_nav("content"),
        "promotions": Promotion.objects.prefetch_related("categories"),
        "policies": StorePolicy.objects.all(),
        "rates": ShippingRate.objects.all(),
    })
