from django.contrib import admin
from .models import Notification

@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("report", "user", "notif_type", "channel", "sent_at", "is_read")
    list_filter = ("notif_type", "channel", "is_read")
