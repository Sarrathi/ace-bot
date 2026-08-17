"""
Chatbot HTTP endpoints.

/chat/send/      POST  -- ask the bot something, get a reply
/chat/feedback/  POST  -- thumbs up/down on a reply
/chat/rate/      POST  -- end-of-session satisfaction score (1-5)

Every call to /chat/send/ writes a ChatLog row with its response time, so the
evaluation data is captured at the point of use and cannot be skipped.
"""

import json
import time

from django.http import JsonResponse, HttpResponse
from django.views.decorators.http import require_POST

from .engine import get_response
from .models import ChatSession, ChatLog


def _get_session(request):
    """One ChatSession per browser session. Created on first message."""
    if not request.session.session_key:
        request.session.create()
    key = request.session.session_key

    session = ChatSession.objects.filter(session_key=key).order_by("-started_at").first()
    if not session:
        session = ChatSession.objects.create(
            session_key=key,
            user=request.user if request.user.is_authenticated else None,
        )
    elif session.user is None and request.user.is_authenticated:
        session.user = request.user
        session.save(update_fields=["user"])
    return session


@require_POST
def send(request):
    try:
        body = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    message = (body.get("message") or "").strip()
    input_mode = body.get("input_mode", "text")
    if input_mode not in ("text", "voice"):
        input_mode = "text"

    if not message:
        return JsonResponse({"error": "Empty message"}, status=400)
    if len(message) > 1000:
        return JsonResponse({"error": "Message too long"}, status=400)

    session = _get_session(request)
    ctx = {"user": request.user, "session": session}

    started = time.perf_counter()
    reply, tools_called, error = get_response(
        message, ctx, history=session.history_for_model(limit=6)
    )
    elapsed_ms = int((time.perf_counter() - started) * 1000)

    log = ChatLog.objects.create(
        session=session,
        user_message=message,
        bot_response=reply,
        input_mode=input_mode,
        tools_called=tools_called,
        response_time_ms=elapsed_ms,
        error=error or "",
    )

    return JsonResponse({
        "reply": reply,
        "log_id": log.id,
        "tools_called": tools_called,
        "response_time_ms": elapsed_ms,
        "logged_in": request.user.is_authenticated,
    })


@require_POST
def feedback(request):
    """Thumbs up/down. Feeds the resolution-rate metric."""
    try:
        body = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    log = ChatLog.objects.filter(id=body.get("log_id")).first()
    if not log:
        return JsonResponse({"error": "Unknown log id"}, status=404)

    log.was_helpful = bool(body.get("helpful"))
    log.save(update_fields=["was_helpful"])
    return JsonResponse({"ok": True})


@require_POST
def rate(request):
    """End-of-session 1-5 satisfaction rating plus optional free text."""
    try:
        body = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    session = _get_session(request)
    rating = body.get("rating")
    if rating is not None:
        try:
            rating = int(rating)
        except (TypeError, ValueError):
            return JsonResponse({"error": "Rating must be 1-5"}, status=400)
        if not 1 <= rating <= 5:
            return JsonResponse({"error": "Rating must be 1-5"}, status=400)
        session.satisfaction_rating = rating

    if body.get("feedback"):
        session.feedback = body["feedback"][:2000]

    session.save()
    return JsonResponse({"ok": True})


@require_POST
def tts(request):
    """
    Turn text into speech with the local Kokoro model and return the WAV.
    Returns 503 if the model files are not installed -- the frontend then
    stays silent and shows the reply as text, which still works.
    """
    try:
        body = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    text = (body.get("text") or "").strip()[:900]
    if not text:
        return JsonResponse({"error": "Empty text"}, status=400)

    # The voice is fixed server-side (settings.KOKORO_VOICE). The client does
    # not get to choose it -- one consistent voice for the whole store.
    from .tts import synthesize
    audio = synthesize(text)
    if not audio:
        return JsonResponse({"error": "tts_unavailable"}, status=503)

    resp = HttpResponse(audio, content_type="audio/wav")
    resp["Cache-Control"] = "no-store"
    return resp
