from datetime import date
from decimal import Decimal

from django.test import TestCase

from apps.core.testing import FinanceFixturesMixin
from apps.payment.models.payment import Payment
from apps.wallet.models.wallet import Wallet


class WalletApiTests(FinanceFixturesMixin, TestCase):
    def test_deleted_movements_do_not_count(self):
        self.fund("1000")
        extra = self.fund("500")
        res = self.api.delete(f"/api/wallet/{extra.id}/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.balance(), Decimal("1000"))

    def test_cannot_delete_input_already_lent(self):
        capital = self.fund("1000")
        self.make_loan("800")
        res = self.api.delete(f"/api/wallet/{capital.id}/")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(self.balance(), Decimal("200"))

    def test_system_movements_are_protected(self):
        self.fund("1000")
        self.make_loan("800")
        loan_movement = Wallet.objects.get(concept="loan")

        self.assertEqual(self.api.delete(f"/api/wallet/{loan_movement.id}/").status_code, 400)
        res = self.api.patch(
            f"/api/wallet/{loan_movement.id}/", {"amount": "1"}, format="json"
        )
        self.assertEqual(res.status_code, 400)
        res = self.api.patch(
            f"/api/wallet/{loan_movement.id}/", {"observation": "nota"}, format="json"
        )
        self.assertEqual(res.status_code, 200)

        res = self.api.post(
            "/api/wallet/",
            {"type": "input", "concept": "capital_payment", "amount": "100"},
            format="json",
        )
        self.assertEqual(res.status_code, 400)

    def test_expense_cannot_overdraw(self):
        self.fund("100")
        res = self.api.post(
            "/api/wallet/",
            {"type": "output", "concept": "expense", "amount": "150"},
            format="json",
        )
        self.assertEqual(res.status_code, 400)
        res = self.api.post(
            "/api/wallet/",
            {"type": "output", "concept": "expense", "amount": "50"},
            format="json",
        )
        self.assertEqual(res.status_code, 201)
        self.assertEqual(self.balance(), Decimal("50"))


class QuickStatsTests(FinanceFixturesMixin, TestCase):
    def test_stats_net_out_reversals(self):
        self.fund("5000")
        loan = self.make_loan("1000")
        loan.interest_balance = Decimal("100")
        loan.save(update_fields=["interest_balance"])
        kept = Payment.objects.create(
            loan=loan, admin=self.admin, payment_date=date(2026, 2, 1),
            capital_amount=Decimal("200"), interest_amount=Decimal("50"),
        )
        reverted = Payment.objects.create(
            loan=loan, admin=self.admin, payment_date=date(2026, 2, 2),
            capital_amount=Decimal("100"),
        )
        reverted.deactivate()

        data = self.api.get("/api/quick-stats/").data
        self.assertEqual(data["available_capital"], Decimal("4250"))
        self.assertEqual(data["recovered_capital"], Decimal("200"))
        self.assertEqual(data["interest_earned"], Decimal("50"))
        self.assertEqual(data["invested_loans"], Decimal("800"))
        self.assertTrue(kept.is_active)
