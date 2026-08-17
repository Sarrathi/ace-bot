from django.urls import path
from . import views

app_name = "manage"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("products/", views.products, name="products"),
    path("orders/", views.orders, name="orders"),
    path("orders/<str:order_number>/update/", views.order_update, name="order_update"),
    path("customers/", views.customers, name="customers"),
    path("chat/", views.chat_analytics, name="chat"),
    path("content/", views.content, name="content"),
]
