from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from apps.core.media import SignedImageField
from apps.users.models import User
from typing import Any, cast, Dict
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer


class UserRegisterSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "username",
            "first_name",
            "last_name",
            "password",
            "rol",
        ]
        extra_kwargs = {"password": {"write_only": True}}
        # Public registration must never let the client choose its role.
        read_only_fields = ["rol"]

    def validate(self, attrs):
        password = attrs.get("password")
        if password:
            # Same rules as the Django admin (length, common, numeric, similarity).
            candidate = User(**{k: v for k, v in attrs.items() if k != "password"})
            try:
                validate_password(password, user=candidate)
            except Exception as exc:  # django ValidationError
                raise serializers.ValidationError({"password": list(exc.messages)})
        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password", None)
        validated_data["rol"] = "guest"
        instance = self.Meta.model(**validated_data)
        if password is not None:
            instance.set_password(password)
        instance.save()
        return instance


class UserSerializer(serializers.ModelSerializer):
    image = SignedImageField(required=False, allow_null=True)

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "username",
            "first_name",
            "last_name",
            "rol",
            "image",
            "is_active",
        ]


class UserUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["first_name", "last_name"]


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):

    def validate(self, attrs) -> Dict[str, Any]:
        data = cast(Dict[str, Any], super().validate(attrs))
        user = self.user
        data["user"] = UserSerializer(user).data
        return data
