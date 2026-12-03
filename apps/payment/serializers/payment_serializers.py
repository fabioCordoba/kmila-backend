from psycopg2.extras import DateRange
from rest_framework import serializers

from apps.core.media import SignedImageField

from apps.loan.models.loan import Loan
from apps.loan.serializers.loan_serializers import LoanSerializer
from apps.payment.models.payment import Payment
from apps.users.serializers.user_serializers import UserSerializer


class OptionalDateField(serializers.DateField):
    """DateField that treats "", "null" and "undefined" (sent by FormData) as empty."""

    EMPTY_VALUES = ("", "null", "undefined")

    def to_internal_value(self, value):
        if value is None or (isinstance(value, str) and value.strip() in self.EMPTY_VALUES):
            return None
        return super().to_internal_value(value)

    def validate_empty_values(self, data):
        if isinstance(data, str) and data.strip() in self.EMPTY_VALUES:
            return (True, None)
        return super().validate_empty_values(data)


class PaymentSerializer(serializers.ModelSerializer):
    loan = LoanSerializer(read_only=True)
    admin = UserSerializer(read_only=True)

    # Write-only IDs. The admin is always the authenticated user; admin_id is
    # accepted for backwards compatibility but ignored.
    admin_id = serializers.UUIDField(write_only=True, required=False)
    loan_id = serializers.UUIDField(write_only=True)

    support = SignedImageField(required=False, allow_null=True)
    date_range = serializers.SerializerMethodField()
    date_range_input_start = OptionalDateField(
        write_only=True, required=False, allow_null=True
    )
    date_range_input_end = OptionalDateField(
        write_only=True, required=False, allow_null=True
    )

    # Fields that define the money movement; immutable once created.
    IMMUTABLE_ON_UPDATE = ("capital_amount", "interest_amount")

    class Meta:
        model = Payment
        fields = [
            "id",
            "code",
            "admin_id",
            "loan_id",
            "payment_date",
            "capital_amount",
            "interest_amount",
            "observation",
            "support",
            "date_range",
            "date_range_input_start",  # escritura
            "date_range_input_end",
            "status",
            "admin",
            "loan",
        ]
        read_only_fields = ["code"]

    def validate_loan_id(self, value):
        if self.instance is not None:
            if value != self.instance.loan_id:
                raise serializers.ValidationError(
                    "No se puede cambiar el préstamo de un pago existente."
                )
            return value
        if not Loan.objects.filter(id=value, is_active=True).exists():
            raise serializers.ValidationError("El préstamo no existe o no está activo.")
        return value

    def validate(self, attrs):
        if self.instance is not None:
            for field in self.IMMUTABLE_ON_UPDATE:
                if field in attrs and attrs[field] != getattr(self.instance, field):
                    raise serializers.ValidationError(
                        {
                            field: [
                                "No se puede modificar en un pago existente; "
                                "elimínelo y regístrelo de nuevo."
                            ]
                        }
                    )

        start = attrs.get("date_range_input_start")
        end = attrs.get("date_range_input_end")
        if start and end and start >= end:
            raise serializers.ValidationError(
                {"date_range_input_end": ["La fecha final debe ser posterior a la inicial."]}
            )
        return attrs

    def create(self, validated_data):
        validated_data.pop("admin_id", None)
        loan_id = validated_data.pop("loan_id")
        start = validated_data.pop("date_range_input_start", None)
        end = validated_data.pop("date_range_input_end", None)

        if start and end:
            validated_data["date_range"] = DateRange(start, end, bounds="[)")

        return Payment.objects.create(
            admin=self.context["request"].user,
            loan=Loan.objects.get(id=loan_id),
            **validated_data,
        )

    def update(self, instance, validated_data):
        validated_data.pop("admin_id", None)
        validated_data.pop("loan_id", None)
        start = validated_data.pop("date_range_input_start", None)
        end = validated_data.pop("date_range_input_end", None)

        current_start = instance.date_range.lower if instance.date_range else None
        current_end = instance.date_range.upper if instance.date_range else None

        new_start = start or current_start
        new_end = end or current_end

        if new_start or new_end:
            instance.date_range = DateRange(new_start, new_end, bounds="[)")

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        instance.save()
        return instance

    def get_date_range(self, obj):
        if obj.date_range:
            return {"start": obj.date_range.lower, "end": obj.date_range.upper}
        return None
