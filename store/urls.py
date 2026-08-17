from django.urls import path

from . import views

app_name = "store"

urlpatterns = [
    path("", views.home, name="home"),
    path("products/", views.product_list, name="product_list"),
    path("product/<slug:slug>/", views.product_detail, name="product_detail"),

    path("cart/", views.cart_view, name="cart"),
    path("cart/add/<int:variant_id>/", views.cart_add, name="cart_add"),
    path("cart/update/<int:item_id>/", views.cart_update, name="cart_update"),
    path("cart/remove/<int:item_id>/", views.cart_remove, name="cart_remove"),

    path("checkout/", views.checkout, name="checkout"),
    path("order/<str:order_number>/confirmed/", views.order_confirmation,
         name="order_confirmation"),

    path("wishlist/", views.wishlist, name="wishlist"),
    path("wishlist/<slug:slug>/toggle/", views.wishlist_toggle, name="wishlist_toggle"),
    path("product/<slug:slug>/review/", views.review_add, name="review_add"),
    path("stock-alert/<int:variant_id>/", views.stock_alert, name="stock_alert"),

    path("register/", views.register, name="register"),
    path("profile/", views.profile, name="profile"),
    path("orders/", views.order_history, name="order_history"),
    path("orders/<str:order_number>/", views.order_detail, name="order_detail"),
]
