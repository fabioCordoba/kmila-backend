from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.core.testing import FinanceFixturesMixin
from apps.loan.models.loan import Loan
from apps.loan.tasks.loan_tasks import accrue_interest_for_loan
from apps.payment.models.payment import Payment


class LoanCreationTests(FinanceFixturesMixin, TestCase):
    def test_creating_loan_moves_money_out_of_the_box(self):
        self.fund("5000")
        loan = self.make_loan("1000")

        self.assertTrue(loan.code.startswith("L-"))
        self.assertEqual(loan.capital_balance, Decimal("1000"))
        self.assertEqual(loan.interest_balance, 0)
        self.assertEqual(self.balance(), Decimal("4000"))

    def test_cannot_lend_more_than_available(self):
        self.fund("500")
        with self.assertRaises(ValidationError):
            self.make_loan("1000")
        self.assertEqual(Loan.objects.count(), 0)
        self.assertEqual(self.balance(), Decimal("500"))

    def test_api_returns_400_when_box_is_short(self):
        self.fund("100")
        res = self.api.post(
            "/api/loan/",
            {
                "user_id": str(self.client_user.id),
                "amount": "1000",
                "interest_rate": "10",
                "term_months": 12,
                "start_date": "2026-01-15",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("non_field_errors", res.data)

    def test_api_rejects_unknown_client(self):
        self.fund("5000")
        res = self.api.post(
            "/api/loan/",
            {
                "user_id": "00000000-0000-0000-0000-000000000000",
                "amount": "100",
                "interest_rate": "10",
                "term_months": 12,
                "start_date": "2026-01-15",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("user_id", res.data)

    def test_api_cannot_change_amount_or_balances(self):
        self.fund("5000")
        loan = self.make_loan("1000")
        res = self.api.patch(
            f"/api/loan/{loan.id}/", {"amount": "3000"}, format="json"
        )
        self.assertEqual(res.status_code, 400)

        res = self.api.patch(
            f"/api/loan/{loan.id}/",
            {
                "capital_balance": "0",
                "status": "paid",
                "term_months": 6,
                "observation": "Cliente pidió plazo menor",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        loan.refresh_from_db()
        self.assertEqual(loan.capital_balance, Decimal("1000"))
        self.assertEqual(loan.status, "active")
        self.assertEqual(loan.term_months, 6)
        self.assertEqual(loan.observation, "Cliente pidió plazo menor")


class LoanDeletionTests(FinanceFixturesMixin, TestCase):
    def test_deleting_loan_returns_money_to_box(self):
        self.fund("5000")
        loan = self.make_loan("1000")

        res = self.api.delete(f"/api/loan/{loan.id}/")
        self.assertEqual(res.status_code, 200)
        loan.refresh_from_db()
        self.assertFalse(loan.is_active)
        self.assertEqual(self.balance(), Decimal("5000"))

    def test_cannot_delete_loan_with_payments(self):
        self.fund("5000")
        loan = self.make_loan("1000")
        Payment.objects.create(
            loan=loan, admin=self.admin, payment_date=date(2026, 2, 15),
            capital_amount=Decimal("100"),
        )
        res = self.api.delete(f"/api/loan/{loan.id}/")
        self.assertEqual(res.status_code, 400)
        loan.refresh_from_db()
        self.assertTrue(loan.is_active)


class InterestAccrualTests(FinanceFixturesMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.fund("5000")

    def test_charges_once_per_month(self):
        loan = self.make_loan("1000", "10", start=date(2026, 1, 15))
        loan.last_interest_accrual = date(2026, 1, 15)
        loan.save(update_fields=["last_interest_accrual"])

        self.assertEqual(accrue_interest_for_loan(loan.id, date(2026, 2, 15)), Decimal("100"))
        # Second run the same day (or later that month) does nothing.
        self.assertIsNone(accrue_interest_for_loan(loan.id, date(2026, 2, 15)))
        self.assertIsNone(accrue_interest_for_loan(loan.id, date(2026, 2, 20)))

        loan.refresh_from_db()
        self.assertEqual(loan.interest_balance, Decimal("100"))

    def test_missed_day_is_caught_up_within_the_month(self):
        loan = self.make_loan("1000", "10", start=date(2026, 1, 15))
        loan.last_interest_accrual = date(2026, 1, 15)
        loan.save(update_fields=["last_interest_accrual"])

        self.assertIsNone(accrue_interest_for_loan(loan.id, date(2026, 2, 14)))
        self.assertEqual(accrue_interest_for_loan(loan.id, date(2026, 2, 17)), Decimal("100"))

    def test_end_of_month_loans_are_charged_in_short_months(self):
        loan = self.make_loan("1000", "10", start=date(2026, 1, 31))
        loan.last_interest_accrual = date(2026, 1, 31)
        loan.save(update_fields=["last_interest_accrual"])

        self.assertEqual(accrue_interest_for_loan(loan.id, date(2026, 2, 28)), Decimal("100"))
        loan.refresh_from_db()
        self.assertEqual(loan.last_interest_accrual, date(2026, 2, 28))

    def test_not_charged_on_start_date(self):
        loan = self.make_loan("1000", "10", start=date(2026, 3, 10))
        self.assertIsNone(accrue_interest_for_loan(loan.id, date(2026, 3, 10)))

    def test_legacy_loans_only_charged_on_exact_day(self):
        loan = self.make_loan("1000", "10", start=date(2026, 1, 15))  # no last accrual
        self.assertIsNone(accrue_interest_for_loan(loan.id, date(2026, 2, 16)))
        self.assertEqual(accrue_interest_for_loan(loan.id, date(2026, 3, 15)), Decimal("100"))

    def test_paid_and_inactive_loans_are_skipped(self):
        loan = self.make_loan("1000", "10", start=date(2026, 1, 15))
        loan.deactivate()
        self.assertIsNone(accrue_interest_for_loan(loan.id, date(2026, 2, 15)))
