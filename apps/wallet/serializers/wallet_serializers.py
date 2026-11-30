from django.db import transaction
from rest_framework import serializers

from apps.wallet.constants.wallet_constants import SYSTEM_CONCEPTS, TypeChoices
from apps.wallet.models.wallet import Wallet


class WalletSerializer(serializers.ModelSerializer):
    class Meta:
        model = Wallet
        fields = [
            "id",
            "type",
            "concept",
            "amount",
            "observation",
            "created_at",
            "updated_at",
        ]

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError("El monto debe ser mayor que cero.")
        return value

    def validate_concept(self, value):
        unchanged = self.instance is not None and self.instance.concept == value
        if value in SYSTEM_CONCEPTS and not unchanged:
            raise serializers.ValidationError(
                "Este concepto lo generan automáticamente los préstamos y pagos."
            )
        return value

    def validate(self, attrs):
        if self.instance is not None and self.instance.is_system_generated:
            changed = {
                field
                for field, value in attrs.items()
                if field != "observation" and getattr(self.instance, field) != value
            }
            if changed:
                raise serializers.ValidationError(
                    "Este movimiento pertenece a un préstamo o pago: "
                    "solo se puede editar la observación."
                )
        return attrs

    @staticmethod
    def _check_balance(balance_change):
        """Raises if applying ``balance_change`` would leave the box negative."""
        if balance_change < 0 and Wallet.get_available_balance() + balance_change < 0:
            raise serializers.ValidationError(
                {"amount": ["No hay suficiente dinero en la caja para este movimiento."]}
            )

    @staticmethod
    def _signed(wallet_type, amount):
        return amount if wallet_type == TypeChoices.INPUT else -amount

    def create(self, validated_data):
        with transaction.atomic():
            Wallet.lock()
            self._check_balance(
                self._signed(
                    validated_data.get("type", TypeChoices.INPUT),
                    validated_data["amount"],
                )
            )
            return super().create(validated_data)

    def update(self, instance, validated_data):
        with transaction.atomic():
            Wallet.lock()
            old = self._signed(instance.type, instance.amount)
            new = self._signed(
                validated_data.get("type", instance.type),
                validated_data.get("amount", instance.amount),
            )
            self._check_balance(new - old)
            return super().update(instance, validated_data)
