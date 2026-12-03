from django.conf import settings
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.users.models.user import User

PASSWORD = "Un-password-de-prueba-9"
COOKIE = settings.REFRESH_COOKIE["key"]


class AuthTestCase(TestCase):
    def setUp(self):
        cache.clear()  # throttling counters
        self.admin = User.objects.create_user(
            username="admin",
            email="admin@example.com",
            password=PASSWORD,
            rol="administrator",
            is_staff=True,
        )
        self.api = APIClient()

    def login(self, client=None, email="admin@example.com", password=PASSWORD, **extra):
        return (client or self.api).post(
            "/api/auth/login/", {"email": email, "password": password}, format="json", **extra
        )


class SessionTests(AuthTestCase):
    def test_login_puts_refresh_only_in_httponly_cookie(self):
        res = self.login()
        self.assertEqual(res.status_code, 200)
        self.assertIn("access", res.data)
        self.assertNotIn("refresh", res.data)
        cookie = res.cookies[COOKIE]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["path"], "/api/auth/")
        self.assertEqual(cookie["samesite"], "Strict")

    def test_refresh_rotates_cookie_and_old_token_is_rejected(self):
        self.login()
        old = self.api.cookies[COOKIE].value

        res = self.api.post("/api/auth/token/refresh")
        self.assertEqual(res.status_code, 200)
        self.assertIn("access", res.data)
        self.assertNotIn("refresh", res.data)
        self.assertNotEqual(self.api.cookies[COOKIE].value, old)

        # Replaying the previous refresh token fails (blacklisted on rotation).
        replay = APIClient()
        replay.cookies[COOKIE] = old
        self.assertEqual(replay.post("/api/auth/token/refresh").status_code, 401)

    def test_refresh_for_deleted_user_is_401_not_500(self):
        self.login()
        self.admin.delete()
        res = self.api.post("/api/auth/token/refresh")
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.cookies[COOKIE].value, "")

    def test_logout_ends_the_session(self):
        access = self.login().data["access"]
        res = self.api.post("/api/auth/logout/")
        self.assertEqual(res.status_code, 205)
        self.assertEqual(res.cookies[COOKIE].value, "")

        self.assertEqual(self.api.post("/api/auth/token/refresh").status_code, 401)
        # check-token never mints tokens, so the old access token cannot be
        # turned into a new one after logout.
        self.api.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        res = self.api.get("/api/auth/check-token/")
        self.assertEqual(res.status_code, 200)
        self.assertNotIn("access", res.data)

    def test_logout_works_with_an_invalid_access_token(self):
        self.login()
        self.api.credentials(HTTP_AUTHORIZATION="Bearer expired.or.invalid")
        self.assertEqual(self.api.post("/api/auth/logout/").status_code, 205)


class ThrottlingTests(AuthTestCase):
    @override_settings(
        REST_FRAMEWORK={
            **settings.REST_FRAMEWORK,
            "DEFAULT_THROTTLE_RATES": {
                **settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"],
                "login": "3/min",
            },
        }
    )
    def test_login_is_rate_limited_per_client_ip(self):
        from rest_framework.throttling import ScopedRateThrottle

        ScopedRateThrottle.THROTTLE_RATES = settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
        try:
            codes = [
                self.login(password="wrong", HTTP_X_FORWARDED_FOR="203.0.113.1").status_code
                for _ in range(4)
            ]
            self.assertEqual(codes, [401, 401, 401, 429])
            # Another client IP has its own budget.
            other = self.login(HTTP_X_FORWARDED_FOR="203.0.113.2")
            self.assertEqual(other.status_code, 200)
        finally:
            from rest_framework.settings import api_settings

            ScopedRateThrottle.THROTTLE_RATES = api_settings.DEFAULT_THROTTLE_RATES


class RegistrationTests(AuthTestCase):
    payload = {
        "email": "nuevo@example.com",
        "username": "nuevo",
        "first_name": "Ana",
        "last_name": "Pérez",
    }

    def test_public_registration_is_disabled_by_default(self):
        res = self.api.post("/api/auth/register", {**self.payload, "password": PASSWORD}, format="json")
        self.assertEqual(res.status_code, 403)
        self.assertFalse(User.objects.filter(email="nuevo@example.com").exists())

    @override_settings(ALLOW_PUBLIC_REGISTRATION=True)
    def test_registration_enforces_password_rules_and_guest_role(self):
        res = self.api.post("/api/auth/register", {**self.payload, "password": "1"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("password", res.data)

        res = self.api.post(
            "/api/auth/register",
            {**self.payload, "password": PASSWORD, "rol": "administrator"},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(User.objects.get(email="nuevo@example.com").rol, "guest")


class DefaultPermissionTests(AuthTestCase):
    def test_api_is_closed_by_default(self):
        guest = User.objects.create_user(
            username="guest", email="guest@example.com", password=PASSWORD, rol="guest"
        )
        self.assertEqual(self.api.get("/api/users/").status_code, 401)
        self.api.force_authenticate(guest)
        for url in ("/api/users/", "/api/loan/", "/api/wallet/", "/api/quick-stats/"):
            self.assertEqual(self.api.get(url).status_code, 403, url)
