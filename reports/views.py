import json, re

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.mail import send_mail
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
from django.db import models
from django.db.models import Q
import threading
from django.conf import settings
from django.http import JsonResponse, HttpResponseBadRequest, FileResponse, Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.utils.html import escape

from entities.models import Entity
from .forms import ReportForm
from .models import Report

from .models import ReportComment, ActivityLog
from notifications.models import Notification

# Batas ukuran satu lampiran. Berkas dialirkan lewat proses Django saat diunduh,
# jadi berkas raksasa akan menahan thread gunicorn terlalu lama.
MAX_DOC_UPLOAD_BYTES = 25 * 1024 * 1024


def _doc_link(doc):
    """Tautan dokumen untuk diekspor ke Google Sheets.

    Berkas di bucket tidak punya URL publik dan tidak bisa ditandatangani
    (Workload Identity tidak memegang kunci privat), jadi yang diekspor adalah
    URL view unduh - tetap menuntut login saat dibuka.
    """
    if doc.drive_link:
        return doc.drive_link
    if doc.file:
        base = getattr(settings, "SITE_BASE_URL", "").rstrip("/")
        return f"{base}{reverse('reports:doc_download', args=[doc.pk])}"
    return ""


# ambil daftar kerjaan dari db
def _visible_reports(user):
    qs = Report.objects.select_related("entity", "pic").filter(is_deleted=False)
    if user.role == "staff" and user.entities.exists():
        qs = qs.filter(entity__in=user.entities.all())
    return qs

# tampilin dashboard utama
@login_required
def dashboard(request):
    qs = _visible_reports(request.user)

    entity_code = request.GET.get("entity")
    status = request.GET.get("status")
    search = request.GET.get("q")
    filter_date = request.GET.get("date")
    filter_month = request.GET.get("month")
    filter_year = request.GET.get("year")

    if entity_code and entity_code != "all":
        qs = qs.filter(entity__code=entity_code)
    if status and status != "all":
        qs = qs.filter(status=status)
    if search:
        qs = qs.filter(nama_laporan__icontains=search)
    if filter_date:
        qs = qs.filter(deadline_next=filter_date)
    if filter_month:
        qs = qs.filter(deadline_next__month=int(filter_month))
    if filter_year:
        qs = qs.filter(deadline_next__year=int(filter_year))

    qs = qs.order_by("risk_level", "deadline_next")
    paginator = Paginator(qs, 15) #pagination 15 items per page
    page_number = request.GET.get("page", 1)
    try:
        page_obj = paginator.page(page_number)
    except (PageNotAnInteger, EmptyPage):
        page_obj = paginator.page(1)

    # kalkulasi statistics
    today = timezone.localdate()
    total_reports_count = qs.count()
    done_reports_count = qs.filter(status=Report.Status.DONE).count()
    in_progress_reports_count = qs.filter(status=Report.Status.IN_PROGRESS).count()
    overdue_reports_count = qs.exclude(status=Report.Status.DONE).filter(deadline_next__lt=today).count()
    
    progress_percentage = 0
    if total_reports_count > 0:
        progress_percentage = int((done_reports_count / total_reports_count) * 100)

    context = {
        "page_obj": page_obj,
        "total_count": paginator.count,
        "entities": Entity.objects.filter(is_active=True),
        "search": search or "",
        "current_entity": entity_code or "all",
        "current_status": status or "all",
        "filter_date": filter_date or "",
        "filter_month": filter_month or "",
        "filter_year": filter_year or "",
        "status_choices": Report.Status.choices,
        
        # analytics
        "total_reports_count": total_reports_count,
        "done_reports_count": done_reports_count,
        "in_progress_reports_count": in_progress_reports_count,
        "overdue_reports_count": overdue_reports_count,
        "progress_percentage": progress_percentage,
    }
    return render(request, "reports/dashboard.html", context)

@login_required
def history_deleted(request):
    qs = Report.objects.select_related("entity", "pic").filter(is_deleted=True)
    if request.user.role == "staff" and request.user.entities.exists():
        qs = qs.filter(entity__in=request.user.entities.all())
        
    qs = qs.order_by("-deleted_at")
    paginator = Paginator(qs, 15)
    page_number = request.GET.get("page", 1)
    try:
        page_obj = paginator.page(page_number)
    except (PageNotAnInteger, EmptyPage):
        page_obj = paginator.page(1)
        
    return render(request, "reports/history_deleted.html", {
        "page_obj": page_obj,
    })

# pembuatan tugas baru
@login_required
def report_create(request):
    is_ajax = request.headers.get("x-requested-with") == "XMLHttpRequest"
    if request.method == "POST":
        form = ReportForm(request.POST)
        if form.is_valid():
            report = form.save(commit=False)
            report.created_by = request.user
            report.save()
            threading.Thread(target=_send_new_task_notification, args=(report, request.user)).start()
            threading.Thread(target=_append_row_in_sheets, args=(report.id,)).start()

            messages.success(request, "Pekerjaan berhasil ditambahkan.")
            if is_ajax:
                return JsonResponse({"ok": True})
            return redirect("reports:dashboard")
    else:
        form = ReportForm()
    
    template_name = "reports/report_form_modal.html" if is_ajax else "reports/report_form.html"
    return render(request, template_name, {"form": form, "mode": "create"})

# edit tugas
@login_required
def report_edit(request, pk):
    report = get_object_or_404(_visible_reports(request.user), pk=pk)
    is_ajax = request.headers.get("x-requested-with") == "XMLHttpRequest"
    if request.method == "POST":
        form = ReportForm(request.POST, instance=report)
        if form.is_valid():
            form.save()
            threading.Thread(target=_update_row_in_sheets, args=(report.id,)).start()
            messages.success(request, "Pekerjaan berhasil diperbarui.")
            if is_ajax:
                return JsonResponse({"ok": True})
            return redirect("reports:dashboard")
    else:
        form = ReportForm(instance=report)
        
    template_name = "reports/report_form_modal.html" if is_ajax else "reports/report_form.html"
    return render(request, template_name, {"form": form, "mode": "edit", "report": report})

# mengubah status tugas
@login_required
@require_POST
def report_change_status(request, pk):
    from .models import Report, ActivityLog
    
    report = get_object_or_404(_visible_reports(request.user), pk=pk)
    new_status = request.POST.get("status")
    
    valid_statuses = dict(Report.Status.choices)
    if new_status not in valid_statuses:
        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "error": "Status tidak valid"}, status=400)
        return HttpResponseBadRequest("Status tidak valid")

    # Direkam sebelum diubah: change_status berhenti diam-diam kalau statusnya
    # sama, jadi tanpa ini Telegram akan mengumumkan perubahan yang tidak terjadi.
    status_lama = report.status
    label_lama = valid_statuses.get(status_lama, status_lama)

    try:
        report.change_status(new_status, user=request.user)

        #catet ke activitylog untuk fitur roomchat
        ActivityLog.objects.create(
            report=report,
            user=request.user,
            action=ActivityLog.ActionType.STATUS_CHANGE,
            description=f"Status diubah ke {valid_statuses[new_status]}"
        )
        
        #tarik data terbaru untuk pastiin data sinkron
        report.refresh_from_db()
        threading.Thread(target=_update_row_in_sheets, args=(report.id, valid_statuses[new_status])).start()

        if status_lama != new_status:
            # Nilai dibaca di sini, selagi masih dalam konteks request, lalu
            # dioper apa adanya - thread di bawah tidak boleh menyentuh relasi
            # yang belum termuat.
            threading.Thread(
                target=_send_status_change_telegram,
                args=(
                    report,
                    request.user.get_full_name() or request.user.username,
                    report.entity.code if report.entity else "-",
                    label_lama,
                    valid_statuses[new_status],
                    report.deadline_next.strftime("%d %B %Y"),
                ),
            ).start()

        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse({
                "ok": True,
                "status": report.status,
                "display_status": getattr(report, 'display_status', report.get_status_display()),
                "label": valid_statuses[new_status],
            })
            
        messages.success(request, f"Status laporan diubah menjadi {valid_statuses[new_status]}.")
        return redirect("reports:dashboard")

    except Exception as e:
        print(f"!!! TERJADI ERROR SAAT SIMPAN: {e} !!!")
        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "error": str(e)}, status=500)
        messages.error(request, f"Gagal mengubah status: {e}")
        return redirect("reports:dashboard")

@login_required
@require_POST
def report_change_risk(request, pk):
    report = get_object_or_404(_visible_reports(request.user), pk=pk)
    
    if getattr(request.user, 'role', '') == "staff":
        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "error": "Staff tidak diizinkan mengubah risiko."}, status=403)
        messages.error(request, "Staff tidak diizinkan mengubah risiko.")
        return redirect("reports:dashboard")
        
    new_risk = int(request.POST.get("risk_level"))
    valid_risks = dict(Report.RiskLevel.choices)
    if new_risk not in valid_risks:
        return HttpResponseBadRequest("Risk tidak valid")
    
    if report.risk_level != new_risk:
        report.risk_level = new_risk
        report.save(update_fields=["risk_level", "updated_at"])
        
        from .models import ActivityLog
        ActivityLog.objects.create(
            report=report,
            user=request.user,
            action=ActivityLog.ActionType.OTHER,
            description=f"{request.user.get_full_name() or request.user.username} mengubah Risk Level ke {valid_risks[new_risk]}"
        )
        
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True, "risk_level": report.risk_level})
    return redirect("reports:dashboard")

# tampilkan halaman kalender
@login_required
def calendar_view(request):
    return render(request, "reports/calendar.html", {
        "entities": Entity.objects.filter(is_active=True),
    })

# tandain tugas dengan indikator warnanya
@login_required
def calendar_feed(request):
    qs = _visible_reports(request.user)
    color_map = {
        "pending": "#EF4444",
        "in_progress": "#F59E0B",
        "revision": "#F97316",
        "done": "#10B981",
        "overdue": "#7F1D1D",
    }
    events = []
    for r in qs:
        color = color_map.get(r.display_status, "#7C3AED")
        entity_code = r.entity.code if r.entity else "-"
        events.append({
            "id": r.id,
            "title": f"{r.nama_laporan} ({entity_code})",
            "start": r.deadline_next.isoformat(),
            "color": color,
            "className": f"status-{r.display_status}",
            "extendedProps": {
                "status": r.display_status,
                "entity": entity_code,
                "pengunggah": r.pengunggah_freeform,
                "pic": r.pic_name_freeform,
                "regulator": r.regulator,
                "days_left": r.days_left,
            },
        })
    return JsonResponse(events, safe=False)

@login_required
def report_detail(request, pk):
    report = get_object_or_404(_visible_reports(request.user), pk=pk)
    
    if request.method == "POST":
        content = request.POST.get("content", "").strip()
        if content:
            #simpan komentar ke database
            ReportComment.objects.create(report=report, user=request.user, content=content)
            
            User = get_user_model()
            # pake set() agar jika orang mengetik @tonimichael 2x, email hanya dikirim 1x
            mentioned_names = set(re.findall(r'@([\w.-]+)', content))
            mentions_sent = 0
            
            #proses tiap username yang dimention
            for name in mentioned_names:
                # Cari user yang cocok dengan username/email lengkap
                target_user = User.objects.filter(
                    Q(username__iexact=name) | 
                    Q(username__istartswith=f"{name}@") |
                    Q(email__iexact=name) |
                    Q(email__istartswith=f"{name}@")
                ).first()
                
                #kirim notifikasi pas user ditemukan
                if target_user and target_user != request.user:
                    # buat notifikasi internal aplikasi
                    Notification.objects.create(
                        report=report,
                        user=target_user,
                        notif_type=Notification.NotifType.MENTION,
                        message=f"{request.user.get_full_name() or request.user.username} menyebut Anda dalam komentar di tugas {report.nama_laporan}"
                    )
                    mentions_sent += 1
                    
                    #kirim notifikasi via email
                    if target_user.email:
                        mentioner_name = request.user.get_full_name() or request.user.username
                        subject = f"[DompetKilat] {mentioner_name} menyebut Anda di komentar"
                        body = (
                            f"Halo {target_user.get_full_name() or target_user.username},\n\n"
                            f"{mentioner_name} menyebut Anda dalam diskusi tugas:\n\n"
                            f"  Tugas   : {report.nama_laporan}\n"
                            f"  Deadline: {report.deadline_next.strftime('%d %b %Y')}\n\n"
                            f"Pesan:\n"
                            f"  \"{content}\"\n\n"
                            f"Silakan buka aplikasi DompetKilat untuk membalas.\n\n"
                            f"--\nDompetKilat Reminder System"
                        )
                        
                        def _send_mention_email(subj, bdy, from_email, to_email):
                            try:
                                send_mail(subj, bdy, from_email, [to_email], fail_silently=True)
                            except Exception:
                                pass
                        
                        #jalankan pengiriman email di thread terpisah
                        threading.Thread(
                            target=_send_mention_email,
                            args=(subject, body, settings.DEFAULT_FROM_EMAIL, target_user.email)
                        ).start()
            
            return JsonResponse({"ok": True, "mentions_sent": mentions_sent})
            
        return JsonResponse({"ok": False, "error": "Komentar kosong."})
    
    # gabungin activity_logs dan comments jadi satu timeline, diurutkan berdasarkan waktu
    from itertools import chain
    logs = [{"type": "log", "obj": log, "ts": log.created_at} for log in report.activity_logs.all()]
    comments = [{"type": "comment", "obj": c, "ts": c.created_at} for c in report.comments.all()]
    timeline_raw = sorted(chain(logs, comments), key=lambda x: x["ts"])
    
    # tambahkan date separator
    from django.utils import timezone as tz
    timeline = []
    last_date = None
    for item in timeline_raw:
        item_date = item["ts"].date()
        if item_date != last_date:
            timeline.append({"type": "date_separator", "date": item_date})
            last_date = item_date
        timeline.append(item)
    
    return render(request, "reports/report_detail_drawer.html", {"report": report, "timeline": timeline})

#hapus baris data di gsheets
def _delete_row_in_sheets(report_id):
    try:
        import os
        from django.conf import settings
        import gspread
        from google.oauth2 import service_account

        CREDENTIALS_PATH = os.path.join(settings.BASE_DIR, "credentials.json")
        sheet_id = getattr(settings, "GOOGLE_SHEET_ID", "")
        if not sheet_id or not os.path.exists(CREDENTIALS_PATH):
            return

        credentials = service_account.Credentials.from_service_account_file(
            CREDENTIALS_PATH,
            scopes=["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
        )
        gc = gspread.authorize(credentials)
        spreadsheet = gc.open_by_key(sheet_id)
        ws = spreadsheet.sheet1
        cell = ws.find(str(report_id), in_column=1)
        if cell:
            ws.delete_rows(cell.row)
    except Exception as e:
        print(f"Error deleting from sheets: {e}")

# tambah baris data di gsheets
def _append_row_in_sheets(report_id):
    try:
        import os
        from django.conf import settings
        import gspread
        from google.oauth2 import service_account
        from .models import Report

        CREDENTIALS_PATH = os.path.join(settings.BASE_DIR, "credentials.json")
        sheet_id = getattr(settings, "GOOGLE_SHEET_ID", "")
        if not sheet_id or not os.path.exists(CREDENTIALS_PATH):
            return

        credentials = service_account.Credentials.from_service_account_file(
            CREDENTIALS_PATH,
            scopes=["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
        )
        gc = gspread.authorize(credentials)
        spreadsheet = gc.open_by_key(sheet_id)
        ws = spreadsheet.sheet1
        
        try:
            r = Report.objects.get(id=report_id)
        except Report.DoesNotExist:
            return
            
        docs_review = []
        docs_final = []
        for d in r.documents.all():
            link = _doc_link(d)
            if not link:
                continue
            if d.doc_type == "final":
                docs_final.append(link)
            else:
                docs_review.append(link)
                
        row_data = [
            str(r.id),
            r.nama_laporan,
            r.regulator or "",
            r.portal_sistem or "",
            r.get_frekuensi_display() if r.frekuensi else "",
            r.entity.code if r.entity else "-",
            r.pengunggah_freeform or "",
            r.pic_name_freeform or "",
            r.deadline_next.strftime("%Y-%m-%d") if r.deadline_next else "",
            r.get_status_display(),
            r.keterangan or "",
            "\n".join(docs_review),
            "\n".join(docs_final),
        ]
        ws.append_row(row_data)
    except Exception as e:
        print(f"Error appending row in sheets: {e}")

# update baris data di gsheets
def _update_row_in_sheets(report_id, force_status_label=None):
    try:
        import os
        from django.conf import settings
        import gspread
        from google.oauth2 import service_account
        from .models import Report

        CREDENTIALS_PATH = os.path.join(settings.BASE_DIR, "credentials.json")
        sheet_id = getattr(settings, "GOOGLE_SHEET_ID", "")
        if not sheet_id or not os.path.exists(CREDENTIALS_PATH):
            return

        credentials = service_account.Credentials.from_service_account_file(
            CREDENTIALS_PATH,
            scopes=["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
        )
        gc = gspread.authorize(credentials)
        spreadsheet = gc.open_by_key(sheet_id)
        ws = spreadsheet.sheet1
        
        cell = ws.find(str(report_id), in_column=1)
        if cell:
            try:
                r = Report.objects.get(id=report_id)
            except Report.DoesNotExist:
                return
                
            docs_review = []
            docs_final = []
            for d in r.documents.all():
                link = _doc_link(d)
                if not link:
                    continue
                if d.doc_type == "final":
                    docs_final.append(link)
                else:
                    docs_review.append(link)
                    
            status_str = force_status_label if force_status_label else r.get_status_display()
                    
            row_data = [
                str(r.id),
                r.nama_laporan,
                r.regulator or "",
                r.portal_sistem or "",
                r.get_frekuensi_display() if r.frekuensi else "",
                r.entity.code if r.entity else "-",
                r.pengunggah_freeform or "",
                r.pic_name_freeform or "",
                r.deadline_next.strftime("%Y-%m-%d") if r.deadline_next else "",
                status_str,
                r.keterangan or "",
                "\n".join(docs_review),
                "\n".join(docs_final),
            ]
            ws.update(f"A{cell.row}", [row_data])
    except Exception as e:
        print(f"Error updating row in sheets: {e}")

# hapus tugas
@login_required
@require_POST
def report_delete(request, pk):
    report = get_object_or_404(_visible_reports(request.user), pk=pk)
    if request.user.role == "staff":
        messages.error(request, "Staff tidak memiliki izin untuk menghapus laporan.")
        return redirect(request.META.get('HTTP_REFERER', "reports:dashboard"))
    
    report_id = report.id
    report.is_deleted = True
    report.deleted_at = timezone.now()
    report.deleted_by = request.user
    report.save()
    threading.Thread(target=_delete_row_in_sheets, args=(report_id,)).start()
    
    messages.success(request, "Pekerjaan berhasil dihapus dari website dan Google Sheets.")
    return redirect(request.META.get('HTTP_REFERER', "reports:dashboard"))

# pulihkan tugas
@login_required
@require_POST
def report_restore(request, pk):
    # Dapatkan laporan yang sudah dihapus
    report = get_object_or_404(Report.objects.filter(is_deleted=True), pk=pk)
    
    if request.user.role != "admin":
        messages.error(request, "Hanya admin yang memiliki izin untuk memulihkan laporan.")
        return redirect(request.META.get('HTTP_REFERER', "reports:history_deleted"))
    
    report_id = report.id
    report.is_deleted = False
    report.deleted_at = None
    report.deleted_by = None
    report.save()
    
    messages.success(request, "Pekerjaan berhasil dipulihkan.")
    return redirect(request.META.get('HTTP_REFERER', "reports:history_deleted"))

# tangani autentikasi ke Google Drive API
def _drive_service(doc_type="review"):
    import os
    from django.conf import settings
    from googleapiclient.discovery import build
    from google.oauth2.credentials import Credentials
 
    TOKEN_PATH = os.path.join(settings.BASE_DIR, "token.json")
    if doc_type == "final":
        folder_id = getattr(settings, "GOOGLE_DRIVE_FOLDER_ID_FINAL", "")
    else:
        folder_id = getattr(settings, "GOOGLE_DRIVE_FOLDER_ID_REVIEW", "")
        
    if not folder_id:
        folder_id = getattr(settings, "GOOGLE_DRIVE_FOLDER_ID", "")
 
    if not folder_id or not os.path.exists(TOKEN_PATH):
        raise Exception(
            "Google Drive Token belum dikonfigurasi. "
            "Jalankan `python generate_token.py` untuk login!"
        )
 
    creds = Credentials.from_authorized_user_file(
        TOKEN_PATH, scopes=["https://www.googleapis.com/auth/drive"]
    )
    return build("drive", "v3", credentials=creds), folder_id
DRIVE_PERMISSION = {"type": "anyone", "role": "reader"}
 
# upload file fisik ke gdrive
def _upload_to_google_drive(file_obj, filename, content_type, doc_type="review"):
    import os
    import tempfile
    from googleapiclient.http import MediaFileUpload
 
    service, folder_id = _drive_service(doc_type)
 
    file_metadata = {"name": filename, "parents": [folder_id]}
 
    # simpen ke temp file dulu karena MediaFileUpload butuh path
    with tempfile.NamedTemporaryFile(delete=False) as temp_file:
        for chunk in file_obj.chunks():
            temp_file.write(chunk)
        temp_file_path = temp_file.name
 
    try:
        media = MediaFileUpload(temp_file_path, mimetype=content_type, resumable=True)
 
        file_info = service.files().create(
            body=file_metadata,
            media_body=media,
            fields="id, webViewLink",
            supportsAllDrives=True,
        ).execute()
 
        service.permissions().create(
            fileId=file_info.get("id"),
            body=DRIVE_PERMISSION,
            supportsAllDrives=True,
        ).execute()
 
        return file_info.get("webViewLink")
    finally:
        os.remove(temp_file_path)
 
 
_DRIVE_ID_PATTERNS = [
    r"/file/d/([a-zA-Z0-9_-]{10,})",
    r"/document/d/([a-zA-Z0-9_-]{10,})",
    r"/spreadsheets/d/([a-zA-Z0-9_-]{10,})",
    r"/presentation/d/([a-zA-Z0-9_-]{10,})",
    r"/folders/([a-zA-Z0-9_-]{10,})",
    r"[?&]id=([a-zA-Z0-9_-]{10,})",
]
 
# extract id
def _extract_drive_file_id(url):
    if not url:
        return None
    if "drive.google.com" not in url and "docs.google.com" not in url:
        return None
    for pat in _DRIVE_ID_PATTERNS:
        m = re.search(pat, url)
        if m:
            return m.group(1)
    return None
 
# munculin link shortcut ke drive center
def _register_drive_link(url, mode="shortcut", doc_type="review"):
    import io
    from googleapiclient.http import MediaIoBaseUpload
    service, folder_id = _drive_service(doc_type)
 
    file_id = _extract_drive_file_id(url)
 
    if file_id:
        try:
            meta = service.files().get(
                fileId=file_id,
                fields="id, name, mimeType, parents, webViewLink",
                supportsAllDrives=True,
            ).execute()
 
            if folder_id in (meta.get("parents") or []):
                return meta.get("webViewLink", url), "sudah_ada"
 
            is_folder = meta["mimeType"] == "application/vnd.google-apps.folder"
 
            if mode == "copy" and not is_folder:
                new_file = service.files().copy(
                    fileId=file_id,
                    body={"name": meta["name"], "parents": [folder_id]},
                    fields="id, webViewLink",
                    supportsAllDrives=True,
                ).execute()
                service.permissions().create(
                    fileId=new_file["id"], body=DRIVE_PERMISSION, supportsAllDrives=True
                ).execute()
                return new_file["webViewLink"], "disalin"
 
            # buat shortcut
            new_shortcut = service.files().create(
                body={
                    "name": meta["name"],
                    "mimeType": "application/vnd.google-apps.shortcut",
                    "parents": [folder_id],
                    "shortcutDetails": {"targetId": file_id},
                },
                fields="id, webViewLink", # <-- Mengambil link shortcut
                supportsAllDrives=True,
            ).execute()
            
            return new_shortcut["webViewLink"], "shortcut"
            
        except Exception:
            pass
 
    file_metadata = {"name": "Tautan_Dokumen.txt", "parents": [folder_id]}
    file_content = f"Buka link dokumen berikut:\n{url}"
    media = MediaIoBaseUpload(io.BytesIO(file_content.encode('utf-8')), mimetype='text/plain', resumable=True)
    
    new_file = service.files().create(
        body=file_metadata, media_body=media, fields="id, webViewLink", supportsAllDrives=True
    ).execute()
    
    service.permissions().create(
        fileId=new_file["id"], body=DRIVE_PERMISSION, supportsAllDrives=True
    ).execute()
    
    return new_file["webViewLink"], "dibuat_teks"

# kelola lampiran dokument atau link
@login_required
def report_docs(request, pk):
    report = get_object_or_404(_visible_reports(request.user), pk=pk)
    is_ajax = request.headers.get("x-requested-with") == "XMLHttpRequest"
 
    if request.method == "POST":
        files = request.FILES.getlist("file")
        drive_link = request.POST.get("drive_link", "").strip()
        desc = request.POST.get("description", "")
        doc_type = request.POST.get("doc_type", "review")

        if files or drive_link:
            from .models import ReportDocument

            uploaded_link = ""
            warning = ""

            if files:
                # Berkas disimpan lewat FileField, yang di produksi mengarah ke
                # Cloud Storage (lihat STORAGES di settings). Sebelumnya berkas
                # diunggah ke Google Drive, tapi credentials.json tidak ada di
                # pod sehingga setiap upload berkas selalu gagal.
                #
                # Seluruh berkas diperiksa lebih dulu sebelum satu pun disimpan:
                # kalau divalidasi sambil jalan, berkas yang lolos duluan sudah
                # terlanjur masuk bucket ketika berkas berikutnya ditolak.
                batas_mb = MAX_DOC_UPLOAD_BYTES // 1048576
                terlalu_besar = [f.name for f in files if f.size > MAX_DOC_UPLOAD_BYTES]
                if terlalu_besar:
                    pesan = (
                        f"Melebihi batas {batas_mb} MB: {', '.join(terlalu_besar)}. "
                        "Unggah ke Drive lalu tempel tautannya."
                    )
                    if is_ajax:
                        return JsonResponse({"ok": False, "error": pesan})
                    messages.error(request, pesan)
                    return redirect("reports:report_docs", pk=report.pk)
            else:
                # Nilai awal dipegang dari masukan pengguna: kalau pendaftaran ke
                # Drive Center gagal, tautannya tetap tersimpan di website sesuai
                # bunyi pesan peringatan di bawah.
                uploaded_link = drive_link
                try:
                    uploaded_link, status = _register_drive_link(
                        drive_link, mode="shortcut", doc_type=doc_type
                    )
                    if status == "bukan_link_drive":
                        warning = (
                            "Link disimpan, tapi bukan link Google Drive "
                            "sehingga tidak bisa dimasukkan ke drive center."
                        )
                    elif status in ("disalin", "shortcut"):
                        pass
                except Exception as e:
                    err_str = str(e).lower()
                    if "404" in err_str or "not found" in err_str:
                        warning = (
                            "Link disimpan di website, namun GAGAL masuk ke Drive Center. "
                            "Pastikan file/folder tersebut sudah di-share ke publik "
                            "('Anyone with the link can view') sebelum paste linknya di sini."
                        )
                    elif "403" in err_str or "forbidden" in err_str or "permission" in err_str:
                        warning = (
                            "Link disimpan di website, namun GAGAL masuk ke Drive Center "
                            "karena tidak ada izin akses ke file tersebut. "
                            "Pastikan file di-share minimal 'Anyone with the link can view'."
                        )
                    else:
                        warning = (
                            f"Link disimpan, tapi gagal dimasukkan ke drive center: {e}. "
                            "Pastikan file di-share minimal 'anyone with the link'."
                        )
 
            # Satu baris per berkas. bulk_create tidak dipakai karena tidak
            # menjalankan penyimpanan FileField, sehingga isinya tak akan
            # pernah sampai ke bucket.
            tersimpan = 0
            try:
                for berkas in files or [None]:
                    ReportDocument.objects.create(
                        report=report,
                        file=berkas,
                        drive_link=uploaded_link,
                        description=desc,
                        uploaded_by=request.user,
                        doc_type=doc_type,
                    )
                    tersimpan += 1
            except Exception as e:
                report.doc_count = report.documents.count()
                report.save(update_fields=["doc_count"])
                pesan = f"Gagal menyimpan berkas ke penyimpanan: {e}"
                if tersimpan:
                    pesan = f"{tersimpan} berkas tersimpan, sisanya gagal: {e}"
                if is_ajax:
                    return JsonResponse({"ok": False, "error": pesan, "doc_count": report.doc_count})
                messages.error(request, pesan)
                return redirect("reports:report_docs", pk=report.pk)
            report.doc_count = report.documents.count()
            report.save(update_fields=["doc_count"])

            if is_ajax:
                return JsonResponse({
                    "ok": True,
                    "doc_count": report.doc_count,
                    "uploaded": tersimpan,
                    "warning": warning,
                })
            if warning:
                messages.warning(request, warning)
            elif len(files) > 1:
                messages.success(request, f"{tersimpan} dokumen berhasil diunggah.")
            else:
                messages.success(request, "Dokumen/Link berhasil diunggah.")
        else:
            if is_ajax:
                return JsonResponse({"ok": False, "error": "Masukkan file atau link."})
            messages.error(request, "Masukkan file atau link untuk diunggah.")
 
        return redirect("reports:report_docs", pk=report.pk)
 
    template_name = (
        "reports/report_docs_modal.html" if is_ajax else "reports/report_docs.html"
    )
    return render(request, template_name, {"report": report})
 
# unduh lampiran yang tersimpan di bucket
@login_required
def doc_download(request, doc_pk):
    """Alirkan berkas lampiran dari penyimpanan.

    Bucket tertutup (public access prevention aktif) dan tidak memakai signed
    URL, karena Workload Identity tidak memegang kunci privat untuk menandatangani.
    Berkas dialirkan lewat view ini supaya aksesnya tetap tunduk pada login dan
    batasan entity yang sama dengan laporannya - dokumen ini bahan audit OJK,
    jadi tautannya tidak boleh bisa dibuka siapa pun yang memegang URL.
    """
    from .models import ReportDocument

    doc = get_object_or_404(ReportDocument, pk=doc_pk)
    # Hak akses dokumen mengikuti hak akses laporan induknya.
    get_object_or_404(_visible_reports(request.user), pk=doc.report_id)

    if not doc.file:
        raise Http404("Dokumen ini berupa tautan, bukan berkas.")

    try:
        berkas = doc.file.open("rb")
    except Exception:
        raise Http404("Berkas tidak ditemukan di penyimpanan.")

    return FileResponse(berkas, as_attachment=True, filename=doc.filename)


# hapus document yang dilampirkan
@login_required
@require_POST
def doc_delete(request, doc_pk):
    from .models import ReportDocument
 
    doc = get_object_or_404(ReportDocument, pk=doc_pk)
    get_object_or_404(_visible_reports(request.user), pk=doc.report_id)
 
    if (request.user.role == "staff"
            and doc.uploaded_by != request.user
            and doc.report.created_by != request.user):
        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "error": "Anda tidak memiliki izin untuk menghapus dokumen ini."})
        messages.error(request, "Anda tidak memiliki izin untuk menghapus dokumen ini.")
        return redirect("reports:report_docs", pk=doc.report.pk)
 
    report = doc.report
    if doc.drive_link:
        file_id = _extract_drive_file_id(doc.drive_link)
        if file_id:
            try:
                # pakai folder yang sesuai tipe dokumen
                doc_type = getattr(doc, 'doc_type', 'review') or 'review'
                service, folder_id = _drive_service(doc_type)

                try:
                    file_meta = service.files().get(
                        fileId=file_id, fields="parents", supportsAllDrives=True
                    ).execute()
                    if folder_id in (file_meta.get("parents") or []):
                        service.files().delete(fileId=file_id, supportsAllDrives=True).execute()
                except Exception:
                    pass 
                
                query = f"'{folder_id}' in parents and shortcutDetails.targetId = '{file_id}'"
                results = service.files().list(
                    q=query, fields="files(id)", supportsAllDrives=True, includeItemsFromAllDrives=True
                ).execute()
                
                for f in results.get('files', []):
                    service.files().delete(fileId=f['id'], supportsAllDrives=True).execute()
                    
            except Exception as e:
                print(f"Mengabaikan gagal hapus Drive: {e}")

    if doc.file:
        # Hapus objeknya juga supaya bucket tidak menyimpan berkas yatim.
        # Bucket memakai versioning, jadi masih bisa dipulihkan bila keliru.
        try:
            doc.file.delete(save=False)
        except Exception as e:
            print(f"Mengabaikan gagal hapus berkas di penyimpanan: {e}")

    doc.delete()
    report.doc_count = report.documents.count()
    report.save(update_fields=["doc_count"])

    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True, "doc_count": report.doc_count})
    messages.success(request, "Dokumen berhasil dihapus.")
    return redirect("reports:report_docs", pk=report.pk)

# sync data laporan gsheets
@login_required
def report_export_sheets(request):
    import os
    from django.conf import settings
    from django.http import JsonResponse

    CREDENTIALS_PATH = os.path.join(settings.BASE_DIR, "credentials.json")
    sheet_id = getattr(settings, "GOOGLE_SHEET_ID", "")

    if not os.path.exists(CREDENTIALS_PATH):
        return JsonResponse({
            "ok": False,
            "error": "credentials.json tidak ditemukan. Silakan setup Google Service Account terlebih dahulu."
        }, status=400)

    if not sheet_id:
        return JsonResponse({
            "ok": False,
            "error": "GOOGLE_SHEET_ID belum disetting di dompetkilat/settings.py."
        }, status=400)

    try:
        import gspread
        from google.oauth2 import service_account
    except ImportError:
        return JsonResponse({
            "ok": False,
            "error": "Library belum ter-install. Jalankan: pip install gspread google-auth"
        }, status=500)

    # Ambil data dengan filter aktif
    qs = _visible_reports(request.user)
    entity_code   = request.GET.get("entity")
    status_filter = request.GET.get("status")
    search        = request.GET.get("q")
    filter_date   = request.GET.get("date")
    filter_month  = request.GET.get("month")
    filter_year   = request.GET.get("year")

    if entity_code and entity_code != "all":
        qs = qs.filter(entity__code=entity_code)
    if status_filter and status_filter != "all":
        qs = qs.filter(status=status_filter)
    if search:
        qs = qs.filter(nama_laporan__icontains=search)
    if filter_date:
        qs = qs.filter(deadline_next=filter_date)
    if filter_month:
        qs = qs.filter(deadline_next__month=int(filter_month))
    if filter_year:
        qs = qs.filter(deadline_next__year=int(filter_year))

    qs = qs.order_by("deadline_next")

    try:
        SCOPES = [
            "https://spreadsheets.google.com/feeds",
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/drive",
        ]
        creds = service_account.Credentials.from_service_account_file(
            CREDENTIALS_PATH, scopes=SCOPES
        )
        gc = gspread.authorize(creds)

        # buka spreadsheet berdasarkan ID yang disetting
        try:
            spreadsheet = gc.open_by_key(sheet_id)
        except gspread.exceptions.APIError as e:
            if e.response.status_code == 403:
                return JsonResponse({
                    "ok": False,
                    "error": "Service Account tidak memiliki akses. Pastikan Anda telah men-share Google Sheet tersebut ke email Service Account (tools@dompetkilat.co.id atau yg ada di credentials.json) sebagai Editor."
                }, status=403)
            raise e

        # ambil worksheet pertama
        ws = spreadsheet.sheet1
        ws.update_title("Laporan")

        # bersihin isi sheet dan format sebelumnya
        ws.clear()
        spreadsheet.batch_update({
            "requests": [
                {
                    "updateCells": {
                        "range": {"sheetId": ws.id},
                        "fields": "userEnteredFormat"
                    }
                }
            ]
        })

        # siapkan data
        headers = [
            "ID", 
            "         Nama Pekerjaan         ", 
            "      Regulator      ", 
            "      Portal/Sistem      ", 
            "     Frekuensi     ",
            "     Divisi     ", 
            "      Pengunggah      ", 
            "          PIC          ", 
            "       Deadline       ", 
            "       Status       ", 
            "          Keterangan          ", 
            "    Dokumen/Link (Review)    ",
            "    Dokumen/Link (Final)    ",
        ]
        rows = [headers]
        for r in qs:
            docs_review = []
            docs_final = []
            for d in r.documents.all():
                link = _doc_link(d)
                if not link:
                    continue
                if d.doc_type == "final":
                    docs_final.append(link)
                else:
                    docs_review.append(link)
            rows.append([
                str(r.id),
                r.nama_laporan,
                r.regulator or "",
                r.portal_sistem or "",
                r.get_frekuensi_display() if r.frekuensi else "",
                r.entity.code if r.entity else "-",
                r.pengunggah_freeform or "",
                r.pic_name_freeform or "",
                r.deadline_next.strftime("%Y-%m-%d") if r.deadline_next else "",
                r.get_status_display(),
                r.keterangan or "",
                "\n".join(docs_review),
                "\n".join(docs_final),
            ])

        # tulis semua data sekaligus
        ws.update("A1", rows)

        # format header (sekarang 13 kolom A sampai M)
        ws.format(f"A1:M1", {
            "backgroundColor": {"red": 0.16, "green": 0.32, "blue": 0.75},
            "textFormat": {
                "bold": True,
                "foregroundColor": {"red": 1, "green": 1, "blue": 1},
                "fontSize": 11,
            },
            "horizontalAlignment": "CENTER",
        })

        # format border all sides
        border_style = {"style": "SOLID", "width": 1, "color": {"red": 0, "green": 0, "blue": 0, "alpha": 1}}
        requests = [
            {
                "updateBorders": {
                    "range": {
                        "sheetId": ws.id,
                        "startRowIndex": 0,
                        "endRowIndex": len(rows),
                        "startColumnIndex": 0,
                        "endColumnIndex": len(headers),
                    },
                    "top": border_style,
                    "bottom": border_style,
                    "left": border_style,
                    "right": border_style,
                    "innerHorizontal": border_style,
                    "innerVertical": border_style,
                }
            },
            {
                "autoResizeDimensions": {
                    "dimensions": {
                        "sheetId": ws.id,
                        "dimension": "COLUMNS",
                        "startIndex": 0,
                        "endIndex": len(headers),
                    }
                }
            },
            {
                "updateDimensionProperties": {
                    "range": {
                        "sheetId": ws.id,
                        "dimension": "COLUMNS",
                        "startIndex": 0,
                        "endIndex": 1
                    },
                    "properties": {
                        "hiddenByUser": True
                    },
                    "fields": "hiddenByUser"
                }
            },
            {
                "repeatCell": {
                    "range": {
                        "sheetId": ws.id,
                        "startRowIndex": 1,
                        "endRowIndex": len(rows),
                        "startColumnIndex": 0,
                        "endColumnIndex": len(headers)
                    },
                    "cell": {
                        "userEnteredFormat": {
                            "wrapStrategy": "WRAP"
                        }
                    },
                    "fields": "userEnteredFormat.wrapStrategy"
                }
            },
            {
                "repeatCell": {
                    "range": {
                        "sheetId": ws.id,
                        "startRowIndex": 0,
                        "endRowIndex": len(rows),
                        "startColumnIndex": 0,
                        "endColumnIndex": len(headers)
                    },
                    "cell": {
                        "userEnteredFormat": {
                            "verticalAlignment": "MIDDLE"
                        }
                    },
                    "fields": "userEnteredFormat.verticalAlignment"
                }
            }
        ]
        spreadsheet.batch_update({"requests": requests})

        sheet_url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"
        return JsonResponse({"ok": True, "url": sheet_url})

    except Exception as e:
        return JsonResponse({"ok": False, "error": str(e)}, status=500)

def sync_sheets_data(user=None):
    import os
    from datetime import datetime
    from django.conf import settings
    from .models import Report
    from entities.models import Entity
    
    CREDENTIALS_PATH = os.path.join(settings.BASE_DIR, "credentials.json")
    sheet_id = getattr(settings, "GOOGLE_SHEET_ID", "")

    if not os.path.exists(CREDENTIALS_PATH) or not sheet_id:
        return False, 0, 0, "Konfigurasi Google Sheets (credentials.json atau GOOGLE_SHEET_ID) belum lengkap."

    try:
        import gspread
        from google.oauth2 import service_account
        
        SCOPES = [
            "https://spreadsheets.google.com/feeds",
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/drive",
        ]
        creds = service_account.Credentials.from_service_account_file(CREDENTIALS_PATH, scopes=SCOPES)
        gc = gspread.authorize(creds)
        spreadsheet = gc.open_by_key(sheet_id)
        ws = spreadsheet.sheet1
        
        # ambil semua data 
        records = ws.get_all_records()
        
        # helper untuk mapping status
        status_map = {label: val for val, label in Report.Status.choices}
        # helper untuk mapping frekuensi
        freq_map = {label: val for val, label in Report.Frekuensi.choices}

        created_count = 0
        updated_count = 0
        updates_to_sheet = []
        
        for idx, original_row in enumerate(records):
            # bersihin padding spasi dari kunci header
            row = {str(k).strip(): v for k, v in original_row.items()}
            if not row.get("Nama Pekerjaan"):
                continue
                
            report_id = str(row.get("ID", "")).strip()
            nama_laporan = row.get("Nama Pekerjaan", "")
            regulator = row.get("Regulator", "")
            portal = row.get("Portal/Sistem", "")
            
            # map entity
            entity_code = str(row.get("Divisi", "")).strip()
            entity_obj = None
            if entity_code and entity_code != "-":
                entity_obj = Entity.objects.filter(code__iexact=entity_code).first()
                
            # map frekuensi
            freq_label = row.get("Frekuensi", "")
            freq_val = freq_map.get(freq_label, None)
            
            # map status
            status_label = row.get("Status", "")
            status_val = status_map.get(status_label, Report.Status.PENDING)
            
            # map deadline
            deadline_str = row.get("Deadline", "")
            deadline_date = None
            if deadline_str:
                try:
                    deadline_date = datetime.strptime(deadline_str, "%Y-%m-%d").date()
                except ValueError:
                    pass
            if not deadline_date:
                # default deadline ke hari ini jika format salah/kosong
                deadline_date = datetime.today().date()
                
            pengunggah = row.get("Pengunggah", "")
            pic_name = row.get("PIC", "")
            keterangan = row.get("Keterangan", "")

            if report_id.isdigit():
                # update existing
                try:
                    rpt = Report.objects.get(id=int(report_id))
                    rpt.nama_laporan = nama_laporan
                    rpt.regulator = regulator
                    rpt.portal_sistem = portal
                    rpt.entity = entity_obj
                    rpt.frekuensi = freq_val
                    rpt.pengunggah_freeform = pengunggah
                    rpt.pic_name_freeform = pic_name
                    rpt.deadline_next = deadline_date
                    rpt.keterangan = keterangan
                    
                    if rpt.status != status_val:
                        rpt.change_status(status_val, user, note="Diubah via Sync Google Sheets")
                    
                    rpt.save()
                    updated_count += 1
                except Report.DoesNotExist:
                    pass
            else:
                # buat baru
                new_rpt = Report.objects.create(
                    nama_laporan=nama_laporan,
                    regulator=regulator,
                    portal_sistem=portal,
                    entity=entity_obj,
                    frekuensi=freq_val,
                    pengunggah_freeform=pengunggah,
                    pic_name_freeform=pic_name,
                    deadline_next=deadline_date,
                    status=status_val,
                    keterangan=keterangan,
                    created_by=user
                )
                created_count += 1
                
                # simpan ID baru ke gsheets agar tidak duplicate di sync berikutnya
                row_in_sheet = idx + 2
                updates_to_sheet.append({
                    "range": f"A{row_in_sheet}",
                    "values": [[str(new_rpt.id)]]
                })

        # update ID yang baru terbuat ke gsheets
        if updates_to_sheet:
            ws.batch_update(updates_to_sheet)

        return True, updated_count, created_count, ""

    except Exception as e:
        return False, 0, 0, str(e)


# tarik data dari gsheets 
@login_required
def report_import_sheets(request):
    from django.http import JsonResponse
    ok, updated, created, error = sync_sheets_data(user=request.user)
    if ok:
        return JsonResponse({
            "ok": True, 
            "message": f"Sync berhasil! {updated} diperbarui, {created} ditambahkan."
        })
    else:
        return JsonResponse({"ok": False, "error": error}, status=500)

# notifikasi tugas baru
def _send_new_task_notification(report, creator):
    User = get_user_model()
    recipient_emails = list(User.objects.exclude(email="").values_list('email', flat=True))
    
    if not recipient_emails:
        return
        
    creator_name = creator.get_full_name() or creator.username
    subject = f"[Dompet Kilat] Tugas Baru: {report.nama_laporan}"
    entity_name = report.entity.code if report.entity else '-'
    deadline_str = report.deadline_next.strftime('%d %B %Y') if report.deadline_next else '-'
    
    plain_message = (
        f"Halo,\n\n"
        f"Sebuah tugas/laporan regulasi baru telah ditambahkan oleh {creator_name}.\n\n"
        f"Detail Laporan:\n"
        f"- Nama Laporan: {report.nama_laporan}\n"
        f"- Entitas: {entity_name}\n"
        f"- Deadline: {deadline_str}\n\n"
        f"Silakan login ke sistem Dompet Kilat untuk melihat detailnya."
    )
    
    html_message = f"""
    <div style="font-family: sans-serif; padding: 20px;">
        <h2 style="color: #dc2626;">Tugas Baru Ditambahkan</h2>
        <p>Halo,</p>
        <p>Sebuah tugas/laporan regulasi baru telah ditambahkan oleh <strong>{creator_name}</strong>.</p>
        <table style="border-collapse: collapse; margin: 15px 0;">
            <tr><td style="padding: 8px; font-weight: bold;">Nama Laporan</td><td style="padding: 8px;">{report.nama_laporan}</td></tr>
            <tr><td style="padding: 8px; font-weight: bold;">Entitas</td><td style="padding: 8px;">{entity_name}</td></tr>
            <tr><td style="padding: 8px; font-weight: bold;">Deadline</td><td style="padding: 8px;">{deadline_str}</td></tr>
        </table>
        <p>Silakan login ke sistem <strong>Dompet Kilat</strong> untuk melihat detailnya.</p>
        <p style="margin-top: 20px; font-size: 12px; color: #666;">Email ini dikirim secara otomatis oleh sistem Dompet Kilat.</p>
    </div>
    """
    
    for email in recipient_emails:
        try:
            send_mail(
                subject=subject,
                message=plain_message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[email],
                fail_silently=False,
                html_message=html_message,
            )
        except Exception as e:
            print(f"Error sending notification to {email}: {e}")

    _send_new_task_telegram(report, creator_name, entity_name, deadline_str)


def _send_new_task_telegram(report, creator_name, entity_name, deadline_str):
    """Umumkan tugas baru ke topic divisi yang bersangkutan di grup Telegram.

    Dipisah dari pengiriman email supaya kegagalan Telegram tidak pernah
    menggagalkan pembuatan tugas - modul telegram sudah menelan errornya
    sendiri, dan import di dalam fungsi menjaga views tetap bisa dimuat
    walaupun modulnya belum ada.
    """
    try:
        from notifications import telegram
    except ImportError:
        return

    if not telegram.is_configured():
        return

    pic = None
    if getattr(report, "pic", None):
        pic = report.pic.get_full_name() or report.pic.username

    teks = (
        "🆕 <b>Tugas Baru Ditambahkan</b>\n\n"
        f"• <b>{escape(report.nama_laporan)}</b> ({escape(entity_name)})\n"
        f"  Deadline: {deadline_str}\n"
        + (f"  PIC: {escape(pic)}\n" if pic else "")
        + f"  Dibuat oleh: {escape(creator_name)}\n"
        "\nhttps://reminder.dompetkilat.id/"
    )

    code = report.entity.code if report.entity else None
    telegram.send_message(teks, thread_id=telegram.topic_for_entity(code))


def _send_status_change_telegram(report, changer_name, entity_name, old_label, new_label, deadline_str):
    """Umumkan perubahan status ke topic divisi yang sama dengan tugas barunya.

    Nilai-nilainya diterima sudah jadi, bukan dibaca ulang dari report di dalam
    fungsi ini, karena pemanggilnya berjalan di thread terpisah - relasi yang
    belum termuat akan memicu query di luar konteks request.
    """
    try:
        from notifications import telegram
    except ImportError:
        return

    if not telegram.is_configured():
        return

    pic = None
    if getattr(report, "pic", None):
        pic = report.pic.get_full_name() or report.pic.username

    teks = (
        "🔄 <b>Status Pekerjaan Diperbarui</b>\n\n"
        f"• <b>{escape(report.nama_laporan)}</b> ({escape(entity_name)})\n"
        f"  {escape(old_label)} → <b>{escape(new_label)}</b>\n"
        f"  Deadline: {deadline_str}\n"
        + (f"  PIC: {escape(pic)}\n" if pic else "")
        + f"  Diubah oleh: {escape(changer_name)}\n"
        "\nhttps://reminder.dompetkilat.id/"
    )

    code = report.entity.code if report.entity else None
    telegram.send_message(teks, thread_id=telegram.topic_for_entity(code))

@login_required
def search_mention_users(request):
    q = request.GET.get('q', '').strip()
    User = get_user_model()
    
    #ambil user yang cocok dengan query
    users = User.objects.all()
    if q:
        users = users.filter(
            Q(username__icontains=q) |
            Q(first_name__icontains=q) |
            Q(last_name__icontains=q) |
            Q(email__icontains=q)
        )
    
    data = []
    #ambil maksimal 8 user teratas
    for u in users[:8]:
        handle = u.username.split('@')[0] if '@' in u.username else u.username
        full_name = u.get_full_name() or handle
        
        data.append({
            'handle': handle,
            'full_name': full_name,
            'email': u.email or u.username
        })
        
    return JsonResponse({'users': data})