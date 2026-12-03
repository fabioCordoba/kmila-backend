import shutil
import tempfile
from datetime import date
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient

from apps.core.testing import FinanceFixturesMixin

MEDIA_ROOT = tempfile.mkdtemp(prefix="kmila-media-tests-")


def png(name="comprobante.png"):
    buf = BytesIO()
    Image.new("RGB", (2, 2), "red").save(buf, format="PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class ProtectedMediaTests(FinanceFixturesMixin, TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def upload_receipt(self):
        self.fund("1000")
        loan = self.make_loan("100")
        res = self.api.post(
            "/api/payment/",
            {
                "loan_id": str(loan.id),
                "capital_amount": "10",
                "payment_date": date(2026, 2, 1).isoformat(),
                "support": png(),
            },
            format="multipart",
        )
        self.assertEqual(res.status_code, 201, res.data)
        return res.data["support"]

    def test_receipts_get_random_names_and_signed_urls(self):
        url = self.upload_receipt()
        self.assertIn("/api/media/", url)
        self.assertNotIn("comprobante", url)

        anonymous = APIClient()
        res = anonymous.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Content-Type"], "image/png")
        self.assertEqual(res["X-Content-Type-Options"], "nosniff")

    def test_tampered_or_expired_urls_are_rejected(self):
        url = self.upload_receipt()
        anonymous = APIClient()
        self.assertEqual(anonymous.get(url.replace("/api/media/", "/api/media/x")).status_code, 404)
        with override_settings(MEDIA_URL_MAX_AGE=-1):
            self.assertEqual(anonymous.get(url).status_code, 404)

    def test_media_is_not_served_from_public_path(self):
        self.upload_receipt()
        self.assertEqual(APIClient().get("/media/support/").status_code, 404)
