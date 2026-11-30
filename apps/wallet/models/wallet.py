from django.db import connection, models

from apps.core.models.base_model import BaseModel
from apps.wallet.constants.wallet_constants import (
    SYSTEM_CONCEPTS,
    ConceptChoices,
    TypeChoices,
)

# Arbitrary constant used as a PostgreSQL advisory lock key for the cash box.
WALLET_LOCK_KEY = 74_656_100


class Wallet(BaseModel):
    type = models.CharField(
        max_length=20, choices=TypeChoices.choices, default=TypeChoices.INPUT
    )
    concept = models.CharField(
        max_length=20, choices=ConceptChoices.choices, default=ConceptChoices.OTHER
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    observation = models.TextField(blank=True, null=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_system_generated(self):
        """Movements created automatically by loans and payments."""
        return self.concept in SYSTEM_CONCEPTS

    @staticmethod
    def lock():
        """
        Serialises every operation that reads the balance and then writes a
        movement (granting a loan, removing an input...). Must be called inside
        a transaction; the lock is released on commit/rollback.
        """
        if connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", [WALLET_LOCK_KEY])

    @classmethod
    def get_available_balance(cls):
        active = cls.objects.filter(is_active=True)
        inputs = (
            active.filter(type=TypeChoices.INPUT).aggregate(total=models.Sum("amount"))[
                "total"
            ]
            or 0
        )
        outputs = (
            active.filter(type=TypeChoices.OUTPUT).aggregate(
                total=models.Sum("amount")
            )["total"]
            or 0
        )
        return inputs - outputs
