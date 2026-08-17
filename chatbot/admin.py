"""
Admin views over the chat logs.

The ChatSession list shows turns per session and average latency at a glance.
Use the CSV export action to pull the raw data out for analysis.
"""

import csv

from django.contrib import admin
from django.http import HttpResponse

from .models import ChatSession, ChatLog, SupportTicket


@admin.action(description="Export selected rows to CSV")
def export_csv(modeladmin, request, queryset):
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="chatlogs.csv"'
    writer = csv.writer(response)
    writer.writerow([
        "id", "session", "created_at", "input_mode", "user_message",
        "bot_response", "tools_called", "response_time_ms", "was_helpful", "error",
    ])
    for log in queryset:
        writer.writerow([
            log.id, log.session_id, log.created_at, log.input_mode,
            log.user_message, log.bot_response, ",".join(log.tools_called or []),
            log.response_time_ms, log.was_helpful, log.error,
        ])
    return response


class ChatLogInline(admin.TabularInline):
    model = ChatLog
    extra = 0
    readonly_fields = (
        "user_message", "bot_response", "input_mode",
        "tools_called", "response_time_ms", "was_helpful", "created_at",
    )
    can_delete = False


@admin.register(ChatSession)
class ChatSessionAdmin(admin.ModelAdmin):
    list_display = (
        "id", "user", "turn_count", "avg_response_ms",
        "satisfaction_rating", "started_at",
    )
    list_filter = ("satisfaction_rating", "started_at")
    search_fields = ("user__username", "session_key")
    inlines = [ChatLogInline]
    date_hierarchy = "started_at"


@admin.register(ChatLog)
class ChatLogAdmin(admin.ModelAdmin):
    list_display = (
        "created_at", "session", "input_mode", "short_message",
        "tool_list", "response_time_ms", "was_helpful",
    )
    list_filter = ("input_mode", "was_helpful", "created_at")
    search_fields = ("user_message", "bot_response")
    readonly_fields = ("created_at",)
    date_hierarchy = "created_at"
    actions = [export_csv]

    @admin.display(description="User said")
    def short_message(self, obj):
        return obj.user_message[:55]

    @admin.display(description="Tools")
    def tool_list(self, obj):
        return ", ".join(obj.tools_called or []) or "-"


@admin.register(SupportTicket)
class SupportTicketAdmin(admin.ModelAdmin):
    list_display = ("id", "summary", "user", "contact_email", "status", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("summary", "full_question", "contact_email")
    list_editable = ("status",)
