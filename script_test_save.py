import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "dompetkilat.settings")
django.setup()

from reports.models import Report
from accounts.models import User
from entities.models import Entity
from reports.forms import ReportForm

user = User.objects.first()
entity = Entity.objects.first()

print(f"Report count before: {Report.objects.count()}")

form_data = {
    "nama_laporan": "Test Report",
    "entity": entity.id,
    "regulator": "Test",
    "portal_sistem": "Test",
    "frekuensi": "bulanan",
    "deadline_next": "2026-07-20",
}
form = ReportForm(data=form_data)
if form.is_valid():
    report = form.save(commit=False)
    report.created_by = user
    report.save()
    print("Saved via form!")
else:
    print(form.errors)

print(f"Report count after: {Report.objects.count()}")
