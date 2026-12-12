"""Automated tests for SHOPY's Phase 1 authentication and site shell."""

from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

User = get_user_model()


class AuthenticationFlowTests(TestCase):
    password = "Sh0pyPass!2026"

    def setUp(self):
        self.user = User.objects.create_user(
            username="shopper",
            email="shopper@example.com",
            password=self.password,
        )

    # Registration ---------------------------------------------------------

    def test_register_page_renders_with_csrf_token(self):
        response = self.client.get(reverse("accounts:register"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "csrfmiddlewaretoken")
        self.assertContains(response, "Create your account")

    def test_register_creates_user_and_redirects_to_login(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "username": "newshopper",
                "email": "New.Shopper@Example.com",
                "password1": "Br1ghtFuture!24",
                "password2": "Br1ghtFuture!24",
            },
        )

        self.assertRedirects(response, reverse("accounts:login"))
        user = User.objects.get(username="newshopper")
        self.assertEqual(user.email, "new.shopper@example.com")
        self.assertTrue(user.check_password("Br1ghtFuture!24"))

    def test_register_rejects_duplicate_email(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "username": "anothershopper",
                "email": "SHOPPER@example.com",
                "password1": "Br1ghtFuture!24",
                "password2": "Br1ghtFuture!24",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "email",
            "An account with this email already exists.",
        )
        self.assertFalse(User.objects.filter(username="anothershopper").exists())

    def test_register_rejects_mismatched_passwords(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "username": "mismatch",
                "email": "mismatch@example.com",
                "password1": "Br1ghtFuture!24",
                "password2": "DifferentPass!24",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "password2",
            "The two password fields didn’t match.",
        )
        self.assertFalse(User.objects.filter(username="mismatch").exists())

    def test_register_post_without_csrf_token_is_rejected(self):
        csrf_client = Client(enforce_csrf_checks=True)
        response = csrf_client.post(
            reverse("accounts:register"),
            {
                "username": "no-csrf",
                "email": "no-csrf@example.com",
                "password1": "Br1ghtFuture!24",
                "password2": "Br1ghtFuture!24",
            },
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.filter(username="no-csrf").exists())

    # Login ----------------------------------------------------------------

    def test_login_page_renders(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sign in")

    def test_login_with_valid_credentials_redirects_home(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "shopper", "password": self.password},
        )

        self.assertRedirects(response, reverse("home"))
        self.assertEqual(
            int(self.client.session["_auth_user_id"]),
            self.user.pk,
        )

    def test_login_honours_safe_next_url(self):
        response = self.client.post(
            reverse("accounts:login"),
            {
                "username": "shopper",
                "password": self.password,
                "next": reverse("accounts:dashboard"),
            },
        )

        self.assertRedirects(response, reverse("accounts:dashboard"))

    def test_login_with_invalid_credentials_shows_error(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "shopper", "password": "wrong-password"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please enter a correct username and password")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_post_without_csrf_token_is_rejected(self):
        csrf_client = Client(enforce_csrf_checks=True)
        response = csrf_client.post(
            reverse("accounts:login"),
            {"username": "shopper", "password": self.password},
        )

        self.assertEqual(response.status_code, 403)
        self.assertNotIn("_auth_user_id", csrf_client.session)

    # Logout ---------------------------------------------------------------

    def test_logout_requires_post(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("accounts:logout"))

        self.assertEqual(response.status_code, 405)
        self.assertIn("_auth_user_id", self.client.session)

    def test_logout_with_post_signs_user_out(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("accounts:logout"))

        self.assertRedirects(response, reverse("home"))
        self.assertNotIn("_auth_user_id", self.client.session)

    # Protected page -------------------------------------------------------

    def test_dashboard_redirects_anonymous_users_to_login(self):
        dashboard_url = reverse("accounts:dashboard")
        response = self.client.get(dashboard_url)

        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?{urlencode({'next': dashboard_url})}",
            fetch_redirect_response=False,
        )

    def test_dashboard_is_available_to_signed_in_users(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("accounts:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "shopper")


class SiteShellTests(TestCase):
    def test_homepage_responds_successfully(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Your World.")
        self.assertContains(response, "Your Shopping.")

    def test_admin_login_page_responds_successfully(self):
        response = self.client.get(reverse("admin:login"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SHOPY Administration")
