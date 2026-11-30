from django.db import models


class TypeChoices(models.TextChoices):
    INPUT = "input", "Input"
    OUTPUT = "output", "Output"


class ConceptChoices(models.TextChoices):
    INITIAL_CAPITAL = "input", "Input"
    LOAN = "loan", "Loan granted"
    CAPITAL_PAYMENT = "capital_payment", "Capital payment"
    INTEREST_PAYMENT = "interest_payment", "Interest payment"
    EXPENSE = "expense", "Expense"
    OTHER = "other", "Other"


# Concepts written automatically by Loan/Payment. They can't be created, edited
# or deleted through the wallet API, only through the loan/payment that owns
# them. A reversal is recorded with the same concept and the opposite type
# (e.g. an OUTPUT with concept CAPITAL_PAYMENT undoes a capital payment).
SYSTEM_CONCEPTS = (
    ConceptChoices.LOAN,
    ConceptChoices.CAPITAL_PAYMENT,
    ConceptChoices.INTEREST_PAYMENT,
)
