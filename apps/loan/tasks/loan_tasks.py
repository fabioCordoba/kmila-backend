import logging

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from apps.loan.constants.loan_constants import StatusChoices
from apps.loan.models.loan import Loan

logger = logging.getLogger(__name__)


def accrue_interest_for_loan(loan_id, today):
    """
    Charges one month of interest to a loan if it is due today (or was due
    earlier this month and was missed). Safe to run several times a day:
    ``last_interest_accrual`` prevents double charging.

    Returns the charged amount, or None if nothing was charged.
    """
    with transaction.atomic():
        loan = Loan.objects.select_for_update().get(pk=loan_id)
        if (
            not loan.is_active
            or loan.status == StatusChoices.PAID
            or not loan.is_interest_due(today)
        ):
            return None

        monthly_interest = loan.monthly_interest
        loan.interest_balance += monthly_interest
        loan.last_interest_accrual = loan.interest_due_date(today)
        loan.save(
            update_fields=["interest_balance", "last_interest_accrual", "updated_at"]
        )

    logger.info(
        "Intereses cargados a %s - prestamo codigo: %s - monto: %s",
        loan.client.first_name,
        loan.code,
        monthly_interest,
    )
    return monthly_interest


@shared_task
def accrue_interest():
    today = timezone.localdate()
    loan_ids = Loan.objects.filter(
        is_active=True,
        status__in=[StatusChoices.ACTIVO, StatusChoices.OVERDUE],
        start_date__lt=today,
    ).values_list("id", flat=True)

    charged = 0
    for loan_id in loan_ids:
        try:
            if accrue_interest_for_loan(loan_id, today) is not None:
                charged += 1
        except Exception:  # one bad loan must not stop the rest
            logger.exception("Error cargando intereses al préstamo %s", loan_id)

    return charged
