from django.test import TestCase, Client, override_settings
from django.urls import reverse
from accounts.models import User
import json
from urllib.parse import parse_qs, urlparse

class AccountsTestCase(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username="testuser",
            email="testuser@dompetkilat.co.id",
            password="testpassword123",
            first_name="Test",
            last_name="User"
        )
        self.user.save()


    def test_user_model_str(self):
        self.assertEqual(str(self.user), "Test User (testuser@dompetkilat.co.id)")
        user_no_name = User(username="noname", email="noname@dompetkilat.co.id")
        self.assertEqual(str(user_no_name), "noname (noname@dompetkilat.co.id)")
    def test_login_view(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Masuk")

    @override_settings(ALLOWED_HOSTS=["reminder.dompetkilat.id"])
    def test_oidc_callback_uses_forwarded_https_scheme(self):
        response = self.client.get(
            reverse("oidc_authentication_init"),
            HTTP_HOST="reminder.dompetkilat.id",
            HTTP_X_FORWARDED_PROTO="https",
        )

        self.assertEqual(response.status_code, 302)
        query = parse_qs(urlparse(response.url).query)
        self.assertEqual(
            query["redirect_uri"],
            ["https://reminder.dompetkilat.id/oidc/callback/"],
        )

    def test_logout_view(self):
        self.client.login(username="testuser@dompetkilat.co.id", password="testpassword123")
        response = self.client.get(reverse("accounts:logout"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("accounts:login"))

    def test_search_users(self):
        self.client.login(username="testuser@dompetkilat.co.id", password="testpassword123")
        other_user = User.objects.create_user(
            username="otheruser",
            email="otheruser@dompetkilat.co.id",
            password="pw",
            first_name="Other",
            last_name="User"
        )

        response = self.client.get(reverse("accounts:search_users"))
        self.assertEqual(response.json()['users'], [])

        response = self.client.get(reverse("accounts:search_users"), {'q': 'other'})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data['users']), 1)
        self.assertEqual(data['users'][0]['username'], 'otheruser')
