from rest_framework import serializers

from apps.loan.models.loan import Loan
from apps.payment.serializers.payment_basic_serializers import PaymentBasicSerializer
from apps.users.models.user import User
from apps.users.serializers.user_serializers import UserSerializer


class LoanSerializer(serializers.ModelSerializer):
    class Meta:
        model = Loan
        fields = [
            "id",
            "code",
            "amount",
            "interest_rate",
            "capital_balance",
            "interest_balance",
            "term_months",
            "start_date",
            "status",
            "observation",
        ]


class LoanClientSerializer(serializers.ModelSerializer):
    user_id = serializers.UUIDField(write_only=True)
    client = UserSerializer(read_only=True)
    user_payments = serializers.SerializerMethodField()
    total_interest_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True
    )
    total_amount_to_pay = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True
    )
    accrued_interest = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True
    )
    days_elapsed = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True
    )

    # Fields that, once the loan exists, can only change through payments,
    # interest accrual or by deleting and recreating the loan.
    IMMUTABLE_ON_UPDATE = ("amount",)

    class Meta:
        model = Loan
        fields = [
            "id",
            "code",
            "amount",
            "interest_rate",
            "capital_balance",
            "interest_balance",
            "term_months",
            "start_date",
            "updated_at",
            "total_interest_amount",
            "total_amount_to_pay",
            "accrued_interest",
            "days_elapsed",
            "status",
            "observation",
            "client",
            "user_payments",
            "user_id",
        ]
        # Balances and status are managed by the server only.
        read_only_fields = ["code", "capital_balance", "interest_balance", "status"]

    def get_user_payments(self, obj):
        payments = obj.user_payments.filter(is_active=True)
        return PaymentBasicSerializer(payments, many=True, context=self.context).data

    def validate_user_id(self, value):
        if self.instance is not None:
            if value != self.instance.client_id:
                raise serializers.ValidationError(
                    "No se puede cambiar el cliente de un préstamo existente."
                )
            return value
        if not User.objects.filter(id=value, rol="guest", is_active=True).exists():
            raise serializers.ValidationError("El cliente no existe o no está activo.")
        return value

    def validate(self, attrs):
        if self.instance is not None:
            for field in self.IMMUTABLE_ON_UPDATE:
                if field in attrs and attrs[field] != getattr(self.instance, field):
                    raise serializers.ValidationError(
                        {
                            field: [
                                "No se puede modificar en un préstamo existente; "
                                "elimínelo y créelo de nuevo."
                            ]
                        }
                    )
        return attrs

    def create(self, validated_data):
        user_id = validated_data.pop("user_id")
        user = User.objects.get(id=user_id)
        return Loan.objects.create(client=user, **validated_data)

    def update(self, instance, validated_data):
        validated_data.pop("user_id", None)
        return super().update(instance, validated_data)
