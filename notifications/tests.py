from django.test import TestCase, Client
from django.urls import reverse
from accounts.models import User
from entities.models import Entity
from reports.models import Report
from notifications.models import Notification

class NotificationsTestCase(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username="testuser",
            email="testuser@dompetkilat.co.id",
            password="pw"
        )
        self.user.is_email_verified = True
        self.user.save()
        
        self.entity = Entity.objects.create(name="Finance", code="FIN")
        self.report = Report.objects.create(
            nama_laporan="Laporan A",
            entity=self.entity,
            deadline_next="2025-01-01",
            pic=self.user,
            created_by=self.user
        )
        self.notification = Notification.objects.create(
            report=self.report,
            user=self.user,
            notif_type=Notification.NotifType.D1,
            channel=Notification.Channel.WEB,
            message="Test message"
        )

    def test_notification_str(self):
        self.assertEqual(str(self.notification), "[1d] Laporan A -> testuser (testuser@dompetkilat.co.id)")

    def test_notifications_list_view(self):
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        response = self.client.get(reverse("notifications:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Test message")

    def test_notification_read_view(self):
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        response = self.client.post(reverse("notifications:mark_read", args=[self.notification.id]))
        self.assertEqual(response.status_code, 302)
        
        self.notification.refresh_from_db()
        self.assertTrue(self.notification.is_read)

    def test_notification_read_all_view(self):
        Notification.objects.create(
            report=self.report,
            user=self.user,
            notif_type=Notification.NotifType.D2,
            channel=Notification.Channel.WEB,
            message="Test message 2"
        )
        self.client.login(username="testuser@dompetkilat.co.id", password="pw")
        response = self.client.post(reverse("notifications:mark_all_read"))
        self.assertEqual(response.status_code, 302)
        
        self.assertEqual(Notification.objects.filter(is_read=False).count(), 0)
