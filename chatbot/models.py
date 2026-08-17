"""
Chatbot models.

ChatLog is the evaluation record for the assistant. Every turn is stored with
its latency, the tools the bot called, and whether the user marked it helpful.
"""

from django.db import models
from django.contrib.auth.models import User


class ChatSession(models.Model):
    """One continuous conversation. Guests are tracked by session key."""

    session_key = models.CharField(max_length=64, db_index=True)
    user = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="chat_sessions",
    )
    started_at = models.DateTimeField(auto_now_add=True)
    # Filled in by the post-interaction questionnaire
    satisfaction_rating = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="1-5, collected after the session"
    )
    feedback = models.TextField(blank=True)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        who = self.user.username if self.user else "guest"
        return f"Session {self.id} ({who})"

    @property
    def turn_count(self):
        return self.logs.count()

    @property
    def avg_response_ms(self):
        rows = self.logs.exclude(response_time_ms=None)
        if not rows.exists():
            return None
        return round(sum(r.response_time_ms for r in rows) / rows.count())

    def history_for_model(self, limit=10):
        """Recent turns, formatted for the LLM's conversation history."""
        turns = []
        for log in self.logs.order_by("-created_at")[:limit][::-1]:
            turns.append({"role": "user", "text": log.user_message})
            turns.append({"role": "model", "text": log.bot_response})
        return turns


class ChatLog(models.Model):
    """One user message plus one bot reply. The unit of measurement."""

    INPUT_MODES = [("text", "Text"), ("voice", "Voice")]

    session = models.ForeignKey(
        ChatSession, on_delete=models.CASCADE, related_name="logs"
    )
    user_message = models.TextField()
    bot_response = models.TextField()
    input_mode = models.CharField(max_length=6, choices=INPUT_MODES, default="text")
    # Which tool functions the model chose to call, e.g. ["recommend_size"]
    tools_called = models.JSONField(default=list, blank=True)
    response_time_ms = models.PositiveIntegerField(null=True, blank=True)
    was_helpful = models.BooleanField(
        null=True, blank=True, help_text="Thumbs up/down from the user"
    )
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return self.user_message[:50]


class SupportTicket(models.Model):
    """
    Created when the bot cannot answer and hands over to a human.

    APPEND-ONLY: the bot may create a ticket but can never modify or delete
    existing data. This is the single write operation in the whole tool set,
    and it is additive, so it cannot corrupt the store.
    """

    STATUS_CHOICES = [
        ("open", "Open"),
        ("in_progress", "In Progress"),
        ("resolved", "Resolved"),
    ]

    session = models.ForeignKey(
        ChatSession, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="tickets",
    )
    user = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="tickets",
    )
    contact_email = models.EmailField(blank=True)
    summary = models.CharField(max_length=250)
    full_question = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="open")
    created_at = models.DateTimeField(auto_now_add=True)
    staff_notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"#{self.id} {self.summary[:40]}"
