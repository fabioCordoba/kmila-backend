from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler


def custom_exception_handler(exc, context):
    """
    Turns Django model ValidationErrors (raised from Model.clean/save) into
    HTTP 400 instead of letting them bubble up as HTTP 500.

    The body uses the same {field: [messages]} shape DRF uses for serializer
    errors, which is what the Angular client iterates over.
    """
    if isinstance(exc, DjangoValidationError):
        if hasattr(exc, "error_dict"):
            data = {field: [str(m) for m in msgs] for field, msgs in exc.message_dict.items()}
        else:
            data = {"non_field_errors": [str(m) for m in exc.messages]}
        return Response(data, status=status.HTTP_400_BAD_REQUEST)

    return exception_handler(exc, context)
