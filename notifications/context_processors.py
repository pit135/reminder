from .models import Notification

def unread_notifications(request):
    if not request.user.is_authenticated:
        return {}
    qs = Notification.objects.filter(
        user=request.user, channel=Notification.Channel.WEB
    ).select_related("report", "report__entity").order_by("-sent_at")
    return {
        "nav_unread_count": qs.filter(is_read=False).count(),
        "nav_recent_notifications": qs[:5],
    }
