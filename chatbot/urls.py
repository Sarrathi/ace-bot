from django.urls import path

from . import views

app_name = "chatbot"

urlpatterns = [
    path("send/", views.send, name="send"),
    path("feedback/", views.feedback, name="feedback"),
    path("rate/", views.rate, name="rate"),
    path("tts/", views.tts, name="tts"),
]
