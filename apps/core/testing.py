"""Shared fixtures for the loan/payment/wallet tests."""

from datetime import date
from decimal import Decimal

from django.core.cache import cache
from rest_framework.test import APIClient

from apps.users.models.user import User
from apps.wallet.constants.wallet_constants import ConceptChoices, TypeChoices
from apps.wallet.models.wallet import Wallet


class FinanceFixturesMixin:
    def setUp(self):
        super().setUp()
        cache.clear()  # throttling counters
        self.admin = User.objects.create_user(
            username="admin",
            email="admin@example.com",
            password="x",
            rol="administrator",
            is_staff=True,
        )
        self.client_user = User.objects.create_user(
            username="client",
            email="client@example.com",
            password="x",
            rol="guest",
            first_name="Ana",
            last_name="Pérez",
        )
        self.api = APIClient()
        self.api.force_authenticate(self.admin)

    def fund(self, amount):
        return Wallet.objects.create(
            type=TypeChoices.INPUT,
            concept=ConceptChoices.INITIAL_CAPITAL,
            amount=Decimal(amount),
        )

    def make_loan(self, amount="1000", rate="10", start=date(2026, 1, 15)):
        from apps.loan.models.loan import Loan

        return Loan.objects.create(
            client=self.client_user,
            amount=Decimal(amount),
            interest_rate=Decimal(rate),
            term_months=12,
            start_date=start,
        )

    def balance(self):
        return Wallet.get_available_balance()
