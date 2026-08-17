"""
Root URL configuration for ACE BOT.

  /            -> storefront (store.urls)
  /admin/      -> Django admin panel
  /chat/       -> chatbot API endpoints
  /accounts/   -> Django's built-in login/logout
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include

from store.views import AceLoginView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("chat/", include("chatbot.urls")),
    path("manage/", include("manage_panel.urls")),
    # Our login must be declared BEFORE the auth include, or Django's plain
    # LoginView matches first and "Remember me" is silently ignored.
    path("accounts/login/", AceLoginView.as_view(), name="login"),
    path("accounts/", include("django.contrib.auth.urls")),
    path("", include("store.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
