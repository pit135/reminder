import datetime
from unittest.mock import patch, MagicMock
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from django.core.files.uploadedfile import SimpleUploadedFile

from accounts.models import User
from entities.models import Entity
from reports.models import Report, ReportDocument, ReportComment, ActivityLog

class ReportsTestCase(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username="testuser",
            email="testuser@dompetkilat.co.id",
            password="pw",
            role=User.Role.STAFF
        )
        self.user.is_email_verified = True
        self.user.save()
        
        self.admin_user = User.objects.create_user(
            username="adminuser",
            email="admin@dompetkilat.co.id",
            password="pw",
            role=User.Role.ADMIN
        )
        self.admin_user.is_email_verified = True
        self.admin_user.save()
        
        self.entity = Entity.objects.create(name="Finance", code="FIN")
        self.user.entities.add(self.entity)
        
        self.report = Report.objects.create(
            nama_laporan="Test Report",
            entity=self.entity,
            deadline_next=datetime.date.today(),
            pic=self.user,
            created_by=self.user
        )

    def test_report_str(self):
        self.assertEqual(str(self.report), "Test Report (FIN)")

    def test_report_days_left(self):
        self.assertEqual(self.report.days_left, 0)
        self.report.deadline_next = datetime.date.today() + datetime.timedelta(days=2)
        self.assertEqual(self.report.days_left, 2)

    def test_report_is_overdue(self):
        self.assertFalse(self.report.is_overdue)
        self.report.deadline_next = datetime.date.today() - datetime.timedelta(days=2)
        self.assertTrue(self.report.is_overdue)
        self.assertEqual(self.report.days_overdue, 2)
        
        self.report.status = Report.Status.DONE
        self.assertFalse(self.report.is_overdue)

    def test_dashboard_view(self):
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        response = self.client.get(reverse("reports:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Test Report")

    def test_dashboard_filters(self):
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        response = self.client.get(reverse("reports:dashboard"), {"entity": "FIN", "q": "Test", "status": "pending"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Test Report")

    @patch('reports.views._send_new_task_notification')
    @patch('reports.views._append_row_in_sheets')
    def test_report_create(self, mock_append, mock_send):
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        response = self.client.post(reverse("reports:report_create"), {
            "nama_laporan": "New Report",
            "entity": self.entity.id,
            "deadline_next": "2026-12-31",
            "pic": self.user.id,
            "risk_level": 3
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Report.objects.filter(nama_laporan="New Report").exists())

    @patch('reports.views._update_row_in_sheets')
    def test_report_edit(self, mock_update):
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        response = self.client.post(reverse("reports:report_edit", args=[self.report.id]), {
            "nama_laporan": "Updated Report",
            "entity": self.entity.id,
            "deadline_next": "2026-12-31",
            "pic": self.user.id,
            "risk_level": 3
        })
        self.assertEqual(response.status_code, 302)
        self.report.refresh_from_db()
        self.assertEqual(self.report.nama_laporan, "Updated Report")

    @patch('reports.views._delete_row_in_sheets')
    def test_report_delete_by_admin(self, mock_delete):
        self.client.login(username="admin@dompetkilat.co.id", password="pw")
        response = self.client.post(reverse("reports:report_delete", args=[self.report.id]))
        self.assertEqual(response.status_code, 302)
        self.report.refresh_from_db()
        self.assertTrue(self.report.is_deleted)

    def test_report_delete_by_staff_fails(self):
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        response = self.client.post(reverse("reports:report_delete", args=[self.report.id]))
        self.assertEqual(response.status_code, 302)
        self.report.refresh_from_db()
        self.assertFalse(self.report.is_deleted)

    def test_report_docs_upload_and_delete(self):
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        
        response = self.client.post(reverse("reports:report_docs", args=[self.report.id]), {
            "drive_link": "https://google.com"
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(ReportDocument.objects.count(), 1)
        doc = ReportDocument.objects.first()
        
        response = self.client.post(reverse("reports:doc_delete", args=[doc.id]))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(ReportDocument.objects.count(), 0)

    def test_report_export_sheets(self):
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        response = self.client.get(reverse("reports:report_export_sheets"))
        self.assertIn(response.status_code, [200, 400, 500])
        self.assertIn("application/json", response.get("Content-Type", ""))

    @patch('reports.views._update_row_in_sheets')
    def test_report_change_status(self, mock_update):
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        response = self.client.post(reverse("reports:report_change_status", args=[self.report.id]), {
            "status": "in_progress",
            "note": "Starting work"
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 200)
        self.report.refresh_from_db()
        self.assertEqual(self.report.status, "in_progress")
        
    def test_report_detail(self):
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        response = self.client.get(reverse("reports:report_detail", args=[self.report.id]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Test Report")
        
    def test_report_comment_add(self):
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        response = self.client.post(reverse("reports:report_detail", args=[self.report.id]), {
            "content": "This is a comment"
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(ReportComment.objects.count(), 1)

    def test_history_deleted(self):
        self.report.is_deleted = True
        self.report.deleted_at = timezone.now()
        self.report.save()
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        response = self.client.get(reverse("reports:history_deleted"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Test Report")

class ReportsExtraViewsTestCase(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username="testuser",
            email="testuser@dompetkilat.co.id",
            password="pw",
            role=User.Role.STAFF
        )
        self.user.is_email_verified = True
        self.user.save()
        
        self.admin_user = User.objects.create_user(
            username="adminuser",
            email="admin@dompetkilat.co.id",
            password="pw",
            role=User.Role.ADMIN
        )
        self.admin_user.is_email_verified = True
        self.admin_user.save()
        
        self.entity = Entity.objects.create(name="Finance", code="FIN")
        self.user.entities.add(self.entity)
        
        self.report = Report.objects.create(
            nama_laporan="Test Report",
            entity=self.entity,
            deadline_next=datetime.date.today(),
            pic=self.user,
            created_by=self.user
        )

    def test_report_change_risk_staff(self):
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        response = self.client.post(reverse("reports:report_change_risk", args=[self.report.id]), {"risk_level": 1})
        self.assertEqual(response.status_code, 302)
        self.report.refresh_from_db()
        self.assertEqual(self.report.risk_level, Report.RiskLevel.LOW)

    @patch('reports.views._update_row_in_sheets')
    def test_report_change_risk_admin(self, mock_update):
        self.client.login(username="admin@dompetkilat.co.id", password="pw")
        response = self.client.post(reverse("reports:report_change_risk", args=[self.report.id]), {"risk_level": 1})
        self.assertEqual(response.status_code, 302)
        self.report.refresh_from_db()
        self.assertEqual(self.report.risk_level, 1)

    def test_calendar_view(self):
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        response = self.client.get(reverse("reports:calendar"))
        self.assertEqual(response.status_code, 200)

    def test_calendar_feed(self):
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        response = self.client.get(reverse("reports:calendar_feed"))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(len(data) > 0)
        self.assertEqual(data[0]['title'], "Test Report (FIN)")

    def test_report_restore_staff_fails(self):
        self.report.is_deleted = True
        self.report.save()
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        response = self.client.post(reverse("reports:report_restore", args=[self.report.id]))
        self.assertEqual(response.status_code, 302)
        self.report.refresh_from_db()
        self.assertTrue(self.report.is_deleted)

    def test_report_restore_admin(self):
        self.report.is_deleted = True
        self.report.save()
        self.client.login(username="admin@dompetkilat.co.id", password="pw")
        response = self.client.post(reverse("reports:report_restore", args=[self.report.id]))
        self.assertEqual(response.status_code, 302)
        self.report.refresh_from_db()
        self.assertFalse(self.report.is_deleted)

    def test_search_mention_users(self):
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        response = self.client.get(reverse("reports:search_mention_users"), {"q": "admin"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data['users']), 1)
        self.assertEqual(data['users'][0]['handle'], 'adminuser')

    @patch('reports.views.sync_sheets_data')
    def test_report_import_sheets(self, mock_sync):
        mock_sync.return_value = (True, 0, 0, "")
        self.client.login(username="admin@dompetkilat.co.id", password="pw")
        response = self.client.post(reverse("reports:report_import_sheets"))
        self.assertEqual(response.status_code, 200)
        mock_sync.assert_called_once()
        
    @patch('google.oauth2.credentials.Credentials.from_authorized_user_file')
    @patch('googleapiclient.discovery.build')
    def test_google_drive_services(self, mock_build, mock_creds):
        from reports.views import _drive_service, _extract_drive_file_id, _register_drive_link, _upload_to_google_drive
        from django.core.files.uploadedfile import SimpleUploadedFile
        import io
        
        _drive_service("review")
        _drive_service("final")

        file_id = _extract_drive_file_id("https://drive.google.com/file/d/1234567890abcdef/view?usp=sharing")
        self.assertEqual(file_id, "1234567890abcdef")
        self.assertIsNone(_extract_drive_file_id("invalid_url"))
        
        mock_service = MagicMock()
        mock_build.return_value = mock_service
        mock_service.files().create().execute.return_value = {"id": "mock_id", "webViewLink": "http://mock-link"}
        _register_drive_link("https://drive.google.com/file/d/1234567890abcdef/view", "shortcut")

        file_obj = SimpleUploadedFile("test.txt", b"file content")
        _upload_to_google_drive(file_obj, "test.txt", "text/plain")

    @patch('os.path.exists')
    @patch('gspread.authorize')
    @patch('google.oauth2.service_account.Credentials.from_service_account_file')
    def test_report_export_sheets_full(self, mock_creds, mock_authorize, mock_exists):
        mock_exists.return_value = True
        mock_ws = MagicMock()
        mock_authorize.return_value.open_by_key.return_value.sheet1 = mock_ws
        
        self.client.login(username="admin@dompetkilat.co.id", password="pw")
        response = self.client.get(reverse("reports:report_export_sheets"))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(mock_ws.update.called)

    @patch('gspread.authorize')
    @patch('google.oauth2.service_account.Credentials.from_service_account_file')
    def test_google_sheets_services(self, mock_creds, mock_authorize):
        from reports.views import _append_row_in_sheets, _update_row_in_sheets, _delete_row_in_sheets, sync_sheets_data
        
        mock_service = MagicMock()
        mock_authorize.return_value = mock_service

        
        _append_row_in_sheets(self.report.id)
        _update_row_in_sheets(self.report.id)
        _delete_row_in_sheets(self.report.id)
 
        mock_ws = MagicMock()
        mock_service.open_by_key.return_value.sheet1 = mock_ws
        mock_ws.get_all_records.return_value = [
            {
                "ID": str(self.report.id),
                "Nama Pekerjaan": "Test Report Updated",
                "PIC": "adminuser",
                "Status": "Selesai"
            }
        ]
        sync_sheets_data(user=self.admin_user)
        self.report.refresh_from_db()
        self.assertEqual(self.report.status, "done")
