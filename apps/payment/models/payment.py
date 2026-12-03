from django.contrib.postgres.fields import DateRangeField
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import CASCADE

from apps.core.models.base_model import BaseModel
from apps.core.utils.codes import generate_unique_code
from apps.loan.constants.loan_constants import StatusChoices as LoanStatus
from apps.loan.models.loan import Loan
from apps.payment.constants.payment_constants import StatusChoices
from apps.users.models.user import User
from apps.wallet.constants.wallet_constants import ConceptChoices, TypeChoices
from apps.wallet.models.wallet import Wallet
from apps.core.uploads import RandomUploadTo


class Payment(BaseModel):
    code = models.CharField(max_length=255, unique=True, blank=True)
    loan = models.ForeignKey(
        Loan,
        on_delete=CASCADE,
        verbose_name="Loan",
        related_name="user_payments",
        limit_choices_to={"status__in": ["active", "overdue"]},
    )
    admin = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        verbose_name="Admin",
        related_name="payments",
        limit_choices_to={"rol": "administrator"},
    )
    payment_date = models.DateField()
    capital_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    interest_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    observation = models.TextField(blank=True, null=True)
    support = models.ImageField(
        upload_to=RandomUploadTo("support"),
        null=True,
        blank=True,
    )
    status = models.CharField(
        max_length=10, choices=StatusChoices, default=StatusChoices.PAID
    )
    date_range = DateRangeField(blank=True, null=True)

    class Meta:
        ordering = ["-created_at"]

    def clean(self):
        # Amount checks only apply on creation: amounts are immutable afterwards.
        if self._state.adding:
            if self.capital_amount < 0 or self.interest_amount < 0:
                raise ValidationError("Los valores no pueden ser negativos.")
            if self.capital_amount == 0 and self.interest_amount == 0:
                raise ValidationError(
                    "El pago debe tener un valor de capital o de intereses."
                )

    def save(self, *args, **kwargs):
        if not self._state.adding:
            return super().save(*args, **kwargs)

        self.clean()
        with transaction.atomic():
            # Lock the loan row so concurrent payments can't both pass the
            # balance check (and so the balances we validate are current).
            loan = Loan.objects.select_for_update().get(pk=self.loan_id)
            if not loan.is_active or loan.status == LoanStatus.PAID:
                raise ValidationError(
                    "Solo se pueden registrar pagos a préstamos activos."
                )

            if not self.code:
                self.code = generate_unique_code(Payment, "payment")
            super().save(*args, **kwargs)

            loan.apply_payment(self)  # validates amounts against balances
            self.loan = loan

            client_name = f"{loan.client.first_name} {loan.client.last_name}"
            if self.capital_amount > 0:
                Wallet.objects.create(
                    type=TypeChoices.INPUT,
                    concept=ConceptChoices.CAPITAL_PAYMENT,
                    amount=self.capital_amount,
                    observation=f"Pago a capital del préstamo {loan.code} - Cliente: {client_name}",
                )
            if self.interest_amount > 0:
                Wallet.objects.create(
                    type=TypeChoices.INPUT,
                    concept=ConceptChoices.INTEREST_PAYMENT,
                    amount=self.interest_amount,
                    observation=f"Pago a intereses del préstamo {loan.code} - Cliente: {client_name}",
                )

    @transaction.atomic
    def deactivate(self):
        """
        Soft-deletes the payment: gives the amounts back to the loan's balances
        and records the opposite cash movements (the money leaves the box).
        """
        payment = Payment.objects.select_for_update().get(pk=self.pk)
        if not payment.is_active:
            return
        loan = Loan.objects.select_for_update().get(pk=payment.loan_id)

        # Giving the money back must not overdraw the cash box.
        Wallet.lock()
        total = payment.capital_amount + payment.interest_amount
        if Wallet.get_available_balance() < total:
            raise ValidationError(
                "No hay suficiente dinero en la caja para revertir este pago."
            )

        payment.is_active = False
        payment.save(update_fields=["is_active", "updated_at"])
        loan.revert_payment(payment)

        client_name = f"{loan.client.first_name} {loan.client.last_name}"
        if payment.capital_amount > 0:
            Wallet.objects.create(
                type=TypeChoices.OUTPUT,
                concept=ConceptChoices.CAPITAL_PAYMENT,
                amount=payment.capital_amount,
                observation=f"Reversión del pago {payment.code} a capital del préstamo {loan.code} - Cliente: {client_name}",
            )
        if payment.interest_amount > 0:
            Wallet.objects.create(
                type=TypeChoices.OUTPUT,
                concept=ConceptChoices.INTEREST_PAYMENT,
                amount=payment.interest_amount,
                observation=f"Reversión del pago {payment.code} a intereses del préstamo {loan.code} - Cliente: {client_name}",
            )
        self.is_active = False
