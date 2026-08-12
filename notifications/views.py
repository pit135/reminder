from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, StreamingHttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_POST
from django.utils import timezone
from .models import Notification
from django.core.paginator import Paginator

import time
import json

# tampilin halaman daftar notifikasi
@login_required
def notification_list(request):
    notifs_query = Notification.objects.filter(
        user=request.user, channel=Notification.Channel.WEB
    ).select_related("report", "report__entity").order_by("-sent_at")
    paginator = Paginator(notifs_query, 15)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)
    return render(request, "notifications/list.html", {
        "page_obj": page_obj,
    })

# hitung jumlah notifikasi unread
@login_required
def unread_count(request):
    count = Notification.objects.filter(
        user=request.user, channel=Notification.Channel.WEB, is_read=False
    ).count()
    return JsonResponse({"count": count})

# tandain sebuah notif sudah dibaca
@login_required
@require_POST
def mark_read(request, pk):
    notif = get_object_or_404(Notification, pk=pk, user=request.user)
    if not notif.is_read:
        notif.is_read = True
        notif.read_at = timezone.now() # catat waktu sekarang
        notif.save(update_fields=["is_read", "read_at"]) # simpan field baru
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True})
    return redirect("notifications:list")

# tandain semua notif sudah dibawa
@login_required
@require_POST
def mark_all_read(request):
    Notification.objects.filter(
        user=request.user, channel=Notification.Channel.WEB, is_read=False
    ).update(is_read=True, read_at=timezone.now())
    return redirect("notifications:list")

@login_required
def sse_notifications(request):
    def event_stream():
        user = request.user
        last_notif = Notification.objects.filter(user=user).order_by('-id').first()
        last_notif_id = last_notif.id if last_notif else 0
        
        initial_count = Notification.objects.filter(
            user=user, channel=Notification.Channel.WEB, is_read=False
        ).count()
        yield f"data: {json.dumps({'count': initial_count, 'has_new': False})}\n\n"
        
        while True:
            time.sleep(5)
            
            new_notifs = Notification.objects.filter(
                user=user, channel=Notification.Channel.WEB, id__gt=last_notif_id
            ).order_by('id')
            
            has_new = new_notifs.exists()
            if has_new:
                last_notif_id = new_notifs.last().id
                
            unread_count = Notification.objects.filter(
                user=user, channel=Notification.Channel.WEB, is_read=False
            ).count()

            data = {
                "count": unread_count,
                "has_new": has_new
            }
            yield f"data: {json.dumps(data)}\n\n"
            
    response = StreamingHttpResponse(event_stream(), content_type='text/event-stream')
    response['Cache-Control'] = 'no-cache'
    response['X-Accel-Buffering'] = 'no'
    return response
