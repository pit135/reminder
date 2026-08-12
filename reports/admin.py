from django.contrib import admin
from .models import Report, ReportStatusHistory

class HistoryInline(admin.TabularInline):
    model = ReportStatusHistory
    extra = 0
    readonly_fields = ("old_status", "new_status", "changed_by", "changed_at", "note")
    can_delete = False

@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("nama_laporan", "entity", "regulator", "frekuensi", "deadline_next", "status")
    list_filter = ("entity", "status", "frekuensi", "regulator")
    search_fields = ("nama_laporan", "dasar_hukum", "portal_sistem")
    inlines = [HistoryInline]

admin.site.register(ReportStatusHistory)
