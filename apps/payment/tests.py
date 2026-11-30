from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.core.testing import FinanceFixturesMixin
from apps.payment.models.payment import Payment


class PaymentTests(FinanceFixturesMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.fund("5000")
        self.loan = self.make_loan("1000")
        self.loan.interest_balance = Decimal("100")
        self.loan.save(update_fields=["interest_balance"])

    def pay(self, capital="0", interest="0"):
        return Payment.objects.create(
            loan=self.loan,
            admin=self.admin,
            payment_date=date(2026, 2, 15),
            capital_amount=Decimal(capital),
            interest_amount=Decimal(interest),
        )

    def test_payment_reduces_balances_and_adds_to_box(self):
        self.pay("300", "100")
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.capital_balance, Decimal("700"))
        self.assertEqual(self.loan.interest_balance, 0)
        self.assertEqual(self.balance(), Decimal("4400"))

    def test_full_payment_marks_loan_paid(self):
        self.pay("1000", "100")
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.status, "paid")

    def test_overpayment_is_rejected_without_side_effects(self):
        with self.assertRaises(ValidationError):
            self.pay("2000")
        self.assertEqual(Payment.objects.count(), 0)
        self.assertEqual(self.balance(), Decimal("4000"))

    def test_api_create_without_date_range_and_with_bad_amount(self):
        res = self.api.post(
            "/api/payment/",
            {
                "loan_id": str(self.loan.id),
                "capital_amount": "100",
                "interest_amount": "0",
                "payment_date": "2026-02-15",
                "status": "paid",
                "date_range_input_start": "null",
                "date_range_input_end": "null",
            },
        )
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["admin"]["id"], str(self.admin.id))

        res = self.api.post(
            "/api/payment/",
            {
                "loan_id": str(self.loan.id),
                "capital_amount": "99999",
                "payment_date": "2026-02-15",
            },
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("capital_amount", res.data)

    def test_api_cannot_edit_amounts(self):
        payment = self.pay("100")
        res = self.api.patch(
            f"/api/payment/{payment.id}/", {"capital_amount": "500"}, format="json"
        )
        self.assertEqual(res.status_code, 400)
        res = self.api.patch(
            f"/api/payment/{payment.id}/", {"observation": "ok"}, format="json"
        )
        self.assertEqual(res.status_code, 200)

    def test_deleting_payment_reverts_loan_and_box(self):
        payment = self.pay("1000", "100")
        res = self.api.delete(f"/api/payment/{payment.id}/")
        self.assertEqual(res.status_code, 200)

        self.loan.refresh_from_db()
        self.assertEqual(self.loan.capital_balance, Decimal("1000"))
        self.assertEqual(self.loan.interest_balance, Decimal("100"))
        self.assertEqual(self.loan.status, "active")
        self.assertEqual(self.balance(), Decimal("4000"))

        # Deleting twice is a no-op (already inactive -> 404 from the API).
        self.assertEqual(self.api.delete(f"/api/payment/{payment.id}/").status_code, 404)
        self.assertEqual(self.balance(), Decimal("4000"))

    def test_cannot_pay_inactive_loan(self):
        loan2 = self.make_loan("100")
        loan2.deactivate()
        with self.assertRaises(ValidationError):
            Payment.objects.create(
                loan=loan2, admin=self.admin, payment_date=date(2026, 2, 1),
                capital_amount=Decimal("10"),
            )
