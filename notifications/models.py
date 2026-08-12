from django.conf import settings
from django.db import models

class Notification(models.Model):
    class NotifType(models.TextChoices):
        D7 = "7d", "H-7"
        D5 = "5d", "H-5"
        D3 = "3d", "H-3"
        D2 = "2d", "H-2"
        D1 = "1d", "H-1"
        OVERDUE = "overdue", "Lewat Deadline"
        MENTION = "mention", "Mention"

    class Channel(models.TextChoices):
        WEB = "web", "Website"
        EMAIL = "email", "Email"

    report = models.ForeignKey("reports.Report", on_delete=models.CASCADE, related_name="notifications")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    notif_type = models.CharField(max_length=20, choices=NotifType.choices)
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.WEB)
    message = models.CharField(max_length=255)
    sent_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-sent_at"]

    def __str__(self):
        return f"[{self.notif_type}] {self.report.nama_laporan} -> {self.user}"
