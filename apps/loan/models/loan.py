import calendar
from datetime import date
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone

from apps.core.models.base_model import BaseModel
from apps.core.utils.codes import generate_unique_code
from apps.loan.constants.loan_constants import StatusChoices
from apps.users.models.user import User
from apps.wallet.constants.wallet_constants import ConceptChoices, TypeChoices
from apps.wallet.models.wallet import Wallet

ZERO = Decimal("0")


def _client_name(client):
    return f"{client.first_name} {client.last_name}".strip()


class Loan(BaseModel):
    code = models.CharField(max_length=255, unique=True, blank=True)
    client = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        verbose_name="Client",
        related_name="loans",
        limit_choices_to={"rol": "guest"},
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    interest_rate = models.DecimalField(max_digits=5, decimal_places=2)

    capital_balance = models.DecimalField(
        max_digits=12, decimal_places=2, blank=True, null=True
    )
    interest_balance = models.DecimalField(
        max_digits=12, decimal_places=2, blank=True, null=True
    )
    term_months = models.IntegerField()
    start_date = models.DateField()
    status = models.CharField(
        max_length=10, choices=StatusChoices, default=StatusChoices.ACTIVO
    )
    # Date of the last monthly interest charge; makes accrual idempotent.
    last_interest_accrual = models.DateField(blank=True, null=True, editable=False)
    observation = models.TextField(blank=True, null=True)

    class Meta:
        ordering = ["-created_at"]

    # ------------------------------------------------------------------ #
    # Validation / creation
    # ------------------------------------------------------------------ #
    def clean(self):
        errors = {}
        if self.amount is not None and self.amount <= 0:
            errors["amount"] = "El monto debe ser mayor que cero."
        if self.interest_rate is not None and self.interest_rate < 0:
            errors["interest_rate"] = "La tasa de interés no puede ser negativa."
        if self.term_months is not None and self.term_months <= 0:
            errors["term_months"] = "El plazo debe ser de al menos un mes."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            return super().save(*args, **kwargs)

        self.clean()
        with transaction.atomic():
            # Lock the cash box so two concurrent loans can't both pass the
            # balance check and overdraw it.
            Wallet.lock()
            available = Wallet.get_available_balance()
            if available < self.amount:
                raise ValidationError(
                    "No hay suficiente dinero en la caja para conceder este préstamo."
                )

            if not self.code:
                self.code = generate_unique_code(Loan, "loan")
            self.capital_balance = self.amount
            self.interest_balance = ZERO
            super().save(*args, **kwargs)

            Wallet.objects.create(
                type=TypeChoices.OUTPUT,
                concept=ConceptChoices.LOAN,
                amount=self.amount,
                observation=(
                    f"Préstamo otorgado al cliente {_client_name(self.client)}, "
                    f"código {self.code}"
                ),
            )

    # ------------------------------------------------------------------ #
    # Payments
    # ------------------------------------------------------------------ #
    def apply_payment(self, payment):
        """
        Applies a payment. ``self`` must be a row locked with
        select_for_update() inside the caller's transaction.
        """
        if payment.capital_amount > self.capital_balance:
            raise ValidationError(
                {"capital_amount": "El pago de capital supera la deuda pendiente de capital."}
            )
        if payment.interest_amount > self.interest_balance:
            raise ValidationError(
                {"interest_amount": "El pago de intereses supera la deuda pendiente de intereses."}
            )

        self.capital_balance -= payment.capital_amount
        self.interest_balance -= payment.interest_amount

        if self.capital_balance == 0 and self.interest_balance == 0:
            self.status = StatusChoices.PAID

        self.save(update_fields=["capital_balance", "interest_balance", "status", "updated_at"])

    def revert_payment(self, payment):
        """Undoes ``apply_payment`` (``self`` must be locked by the caller)."""
        self.capital_balance += payment.capital_amount
        self.interest_balance += payment.interest_amount
        if self.status == StatusChoices.PAID and (
            self.capital_balance > 0 or self.interest_balance > 0
        ):
            self.status = StatusChoices.ACTIVO
        self.save(update_fields=["capital_balance", "interest_balance", "status", "updated_at"])

    # ------------------------------------------------------------------ #
    # Deactivation
    # ------------------------------------------------------------------ #
    @transaction.atomic
    def deactivate(self):
        """
        Soft-deletes the loan and gives the lent money back to the cash box.
        Only allowed while it has no active payments (delete those first, so
        their own cash movements are reverted too).
        """
        loan = Loan.objects.select_for_update().get(pk=self.pk)
        if not loan.is_active:
            return
        if loan.user_payments.filter(is_active=True).exists():
            raise ValidationError(
                "No se puede eliminar un préstamo con pagos registrados. "
                "Elimine primero sus pagos."
            )

        loan.is_active = False
        loan.save(update_fields=["is_active", "updated_at"])
        Wallet.objects.create(
            type=TypeChoices.INPUT,
            concept=ConceptChoices.LOAN,
            amount=loan.amount,
            observation=(
                f"Reversión del préstamo {loan.code} eliminado "
                f"- Cliente: {_client_name(loan.client)}"
            ),
        )
        self.is_active = False

    # ------------------------------------------------------------------ #
    # Monthly interest
    # ------------------------------------------------------------------ #
    def interest_due_date(self, today: date) -> date:
        """
        Day of ``today``'s month on which interest is charged: the start
        day, or the last day of the month for loans started on the 29th-31st.
        """
        last_day = calendar.monthrange(today.year, today.month)[1]
        return today.replace(day=min(self.start_date.day, last_day))

    def is_interest_due(self, today: date) -> bool:
        due = self.interest_due_date(today)
        if due <= self.start_date or today < due:
            return False
        if self.last_interest_accrual is None:
            # Loans charged before this field existed: keep the old behaviour
            # (only on the exact day) so this month isn't charged twice.
            return today == due
        return self.last_interest_accrual < due

    @property
    def monthly_interest(self):
        return (self.capital_balance * self.interest_rate) / 100

    # ------------------------------------------------------------------ #
    # Calculated fields
    # ------------------------------------------------------------------ #
    def total_debt(self):
        """
        Returns a dictionary with the total debt broken down into principal and interest.
        """
        return {
            "capital_balance": self.capital_balance,
            "interest_balance": self.interest_balance,
            "total": self.capital_balance + self.interest_balance,
        }

    @property
    def total_interest_amount(self):
        """Calculate the total interest payable on the entire loan (simple, not compound)."""
        return (self.amount * self.interest_rate * self.term_months) / 100

    @property
    def total_amount_to_pay(self):
        """Capital + interest."""
        return self.amount + self.total_interest_amount

    @property
    def monthly_payment(self):
        """Fixed monthly payment (principal + simple interest)."""
        return self.total_amount_to_pay / self.term_months

    @property
    def days_elapsed(self):
        """
        Days since the start date, minus 30 for every month that has a paid
        payment. Never negative.
        """
        if not self.start_date:
            return 0
        today = timezone.now().date()
        if today < self.start_date:
            return 0

        paid_months = {
            (d.year, d.month)
            for d in self.user_payments.filter(is_active=True, status="paid").values_list(
                "payment_date", flat=True
            )
        }

        accu = (today - self.start_date).days
        current = self.start_date.replace(day=1)
        end = today.replace(day=1)
        while current <= end:
            if (current.year, current.month) in paid_months:
                accu -= 30
            current += relativedelta(months=1)
        return max(accu, 0)

    @property
    def daily_interest_rate(self):
        """Interés diario aproximado (suponiendo 30 días por mes)."""
        return (self.interest_rate / 100) / 30

    @property
    def accrued_interest(self):
        """Intereses acumulados hasta hoy (basado en días transcurridos)."""
        if not self.start_date:
            return 0
        return self.amount * self.daily_interest_rate * self.days_elapsed

    @property
    def paid_payment_dates(self):
        """Devuelve las fechas de los pagos cuando el préstamo ya está en estado 'paid'."""
        return list(
            self.user_payments.filter(is_active=True, status="paid")
            .order_by("payment_date")
            .values_list("payment_date", flat=True)
        )

    def __str__(self):
        return f"Loan {self.code} - {self.client.email}"
