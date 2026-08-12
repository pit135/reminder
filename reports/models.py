import os

from dateutil.relativedelta import relativedelta
from django.conf import settings
from django.db import models
from django.utils import timezone

class Report(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Belum Dikerjakan"
        IN_PROGRESS = "in_progress", "Diproses"
        REVISION = "revision", "Revisi"
        DONE = "done", "Selesai"

    class RiskLevel(models.IntegerChoices):
        HIGH = 1, "High Risk (Merah)"
        MEDIUM = 2, "Medium Risk (Kuning)"
        LOW = 3, "Low Risk (Hijau)"

    class Frekuensi(models.TextChoices):
        HARIAN = "harian", "Harian"
        MINGGUAN = "mingguan", "Mingguan"
        BULANAN = "bulanan", "Bulanan"
        TRIWULANAN = "triwulanan", "Triwulanan"
        TAHUNAN = "tahunan", "Tahunan"
        SEKALI = "sekali", "Sekali (non-recurring)"

    nama_laporan = models.CharField(max_length=255)
    entity = models.ForeignKey("entities.Entity", on_delete=models.PROTECT, related_name="reports", null=True, blank=True)
    regulator = models.CharField(max_length=100, blank=True, help_text="e.g. OJK, Internal, BI, dst")
    portal_sistem = models.CharField(max_length=150, blank=True, help_text="e.g. SIGAP, APOLO, GoAML")
    frekuensi = models.CharField(max_length=20, choices=Frekuensi.choices, null=True, blank=True)
    deadline_next = models.DateField()
    pic = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="assigned_reports"
    )
    pengunggah_freeform = models.CharField(
        max_length=255, blank=True,
        help_text="Nama pengunggah (free-text)"
    )
    pic_name_freeform = models.CharField(
        max_length=255, blank=True,
        help_text="Fallback free-text PIC name(s) if not tied to a system account, e.g. 'Thoni, Ivana, Jo'"
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    keterangan = models.TextField(blank=True)
    doc_count = models.PositiveIntegerField(default=0)
    risk_level = models.IntegerField(choices=RiskLevel.choices, default=RiskLevel.LOW)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
        related_name="reports_created"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="reports_deleted"
    )

    class Meta:
        ordering = ["deadline_next"]

    def __str__(self):
        if self.entity:
            return f"{self.nama_laporan} ({self.entity.code})"
        return self.nama_laporan

    @property
    def days_left(self):
        return (self.deadline_next - timezone.localdate()).days

    @property
    def is_overdue(self):
        return self.status != self.Status.DONE and self.days_left < 0

    @property
    def days_overdue(self):
        return abs(self.days_left) if self.is_overdue else 0

    @property
    def display_status(self):
        """Status label including overdue override, for UI badges."""
        if self.is_overdue:
            return "overdue"
        return self.status

    def change_status(self, new_status, user, note=""):
        if new_status == self.status:
            return
        old_status = self.status
        self.status = new_status
        self.save(update_fields=["status", "updated_at"])
        ReportStatusHistory.objects.create(
            report=self, old_status=old_status, new_status=new_status,
            changed_by=user, note=note,
        )

    def _spawn_next_occurrence(self):
        delta_map = {
            self.Frekuensi.HARIAN: relativedelta(days=1),
            self.Frekuensi.MINGGUAN: relativedelta(weeks=1),
            self.Frekuensi.BULANAN: relativedelta(months=1),
            self.Frekuensi.TRIWULANAN: relativedelta(months=3),
            self.Frekuensi.TAHUNAN: relativedelta(years=1),
        }
        delta = delta_map.get(self.frekuensi)
        if not delta:
            return
        Report.objects.create(
            nama_laporan=self.nama_laporan,
            entity=self.entity,
            regulator=self.regulator,
            portal_sistem=self.portal_sistem,
            frekuensi=self.frekuensi,
            deadline_next=self.deadline_next + delta,
            pic=self.pic,
            pengunggah_freeform=self.pengunggah_freeform,
            pic_name_freeform=self.pic_name_freeform,
            status=self.Status.PENDING,
            keterangan=self.keterangan,
            created_by=self.created_by,
        )

class ReportStatusHistory(models.Model):
    report = models.ForeignKey(Report, on_delete=models.CASCADE, related_name="history")
    old_status = models.CharField(max_length=20)
    new_status = models.CharField(max_length=20)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True
    )
    changed_at = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-changed_at"]
        verbose_name_plural = "Report status histories"

    def __str__(self):
        return f"{self.report_id}: {self.old_status} -> {self.new_status}"

class ReportDocument(models.Model):
    class DocType(models.TextChoices):
        REVIEW = "review", "Review"
        FINAL = "final", "Final"
        
    report = models.ForeignKey(Report, on_delete=models.CASCADE, related_name="documents")
    doc_type = models.CharField(max_length=10, choices=DocType.choices, default=DocType.REVIEW)
    file = models.FileField(upload_to="report_docs/%Y/%m/", null=True, blank=True)
    drive_link = models.URLField(blank=True, help_text="Tautan eksternal / Google Drive sebagai pengganti file")
    description = models.CharField(max_length=255, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True
    )

    @property
    def filename(self):
        """Nama berkas tanpa awalan folder penyimpanan, untuk ditampilkan."""
        if not self.file:
            return ""
        return os.path.basename(self.file.name)

    def __str__(self):
        return self.description or self.filename or self.drive_link or f"Doc #{self.pk}"

class ReportComment(models.Model):
    report = models.ForeignKey(Report, on_delete=models.CASCADE, related_name="comments")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    content = models.TextField(help_text="Isi komentar, mendukung @mention")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Comment by {self.user} on {self.report_id}"

class ActivityLog(models.Model):
    class ActionType(models.TextChoices):
        STATUS_CHANGE = "status_change", "Ubah Status"
        DOC_UPLOAD = "doc_upload", "Unggah Dokumen"
        COMMENT = "comment", "Komentar Baru"
        OTHER = "other", "Lainnya"

    report = models.ForeignKey(Report, on_delete=models.CASCADE, related_name="activity_logs")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    action = models.CharField(max_length=20, choices=ActionType.choices)
    description = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.report_id}: {self.action} by {self.user}"
