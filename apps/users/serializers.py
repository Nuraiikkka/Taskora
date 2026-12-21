import time
from typing import Any

from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from apps.users.cache import (
    blacklist_token,
    can_resend_otp,
    check_otp,
    create_otp,
    is_token_blacklisted,
)
from apps.users.emails import queue_otp_email, queue_welcome_email
from apps.users.models import Profile, User

LANGUAGES = ["en", "ru", "kk"]


def _ttl(token: Any) -> int:
    return int(token["exp"] - time.time())


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)
    password_confirm = serializers.CharField(write_only=True)
    first_name = serializers.CharField(required=False, allow_blank=True, max_length=100)
    last_name = serializers.CharField(required=False, allow_blank=True, max_length=100)
    language = serializers.ChoiceField(choices=LANGUAGES, default="en")

    def validate_email(self, value: str) -> str:
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError(_("User with this email already exists."))
        return value.lower()

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["password"] != attrs["password_confirm"]:
            raise serializers.ValidationError(
                {"password_confirm": _("Passwords do not match.")}
            )
        validate_password(attrs["password"])
        return attrs

    @transaction.atomic
    def create(self, validated_data: dict[str, Any]) -> User:
        user = User.objects.create_user(
            email=validated_data["email"],
            password=validated_data["password"],
            language=validated_data["language"],
        )
        Profile.objects.create(
            user=user,
            first_name=validated_data.get("first_name", ""),
            last_name=validated_data.get("last_name", ""),
        )
        create_otp(user.id)
        queue_otp_email(user)
        return user

    def to_representation(self, instance: User) -> dict[str, Any]:
        return {"id": instance.id, "email": instance.email}


class VerifyEmailSerializer(serializers.Serializer):
    email = serializers.EmailField()
    code = serializers.CharField(min_length=6, max_length=6)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        invalid = serializers.ValidationError({"code": _("Invalid or expired code.")})
        user = User.objects.filter(email__iexact=attrs["email"]).first()
        if user is None or user.is_email_verified:
            raise invalid
        if not check_otp(user.id, attrs["code"]):
            raise invalid
        attrs["user"] = user
        return attrs

    def save(self, **kwargs: Any) -> User:
        user = self.validated_data["user"]
        user.is_email_verified = True
        user.save(update_fields=["is_email_verified", "updated_at"])
        queue_welcome_email(user)
        return user


class ResendOtpSerializer(serializers.Serializer):
    email = serializers.EmailField()

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        user = User.objects.filter(
            email__iexact=attrs["email"], is_email_verified=False
        ).first()
        if user is not None and not can_resend_otp(user.id):
            raise serializers.ValidationError(
                {"email": _("Please wait before requesting a new code.")}
            )
        attrs["user"] = user
        return attrs

    def save(self, **kwargs: Any) -> None:
        user = self.validated_data["user"]
        if user is not None:
            create_otp(user.id)
            queue_otp_email(user)


class LoginSerializer(TokenObtainPairSerializer):
    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        data = super().validate(attrs)
        if not self.user.is_email_verified:
            raise serializers.ValidationError(
                {"detail": _("Email is not verified.")}, code="email_not_verified"
            )
        data["user"] = {"id": self.user.id, "email": self.user.email}
        return data


class RefreshSerializer(serializers.Serializer):
    refresh = serializers.CharField(write_only=True)
    access = serializers.CharField(read_only=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        try:
            token = RefreshToken(attrs["refresh"])
        except TokenError as exc:
            raise serializers.ValidationError({"refresh": str(exc)}) from exc
        if is_token_blacklisted(token["jti"]):
            raise serializers.ValidationError({"refresh": _("Token is blacklisted.")})
        return {"access": str(token.access_token)}


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField(write_only=True)

    def validate_refresh(self, value: str) -> RefreshToken:
        try:
            return RefreshToken(value)
        except TokenError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def save(self, **kwargs: Any) -> None:
        refresh = self.validated_data["refresh"]
        blacklist_token(refresh["jti"], _ttl(refresh))
        access = self.context["request"].auth
        if access is not None:
            blacklist_token(access["jti"], _ttl(access))


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = Profile
        fields = ["first_name", "last_name", "bio", "timezone"]


class MeSerializer(serializers.ModelSerializer):
    profile = ProfileSerializer(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "language",
            "email_notifications",
            "is_email_verified",
            "profile",
        ]
        read_only_fields = fields


class MeUpdateSerializer(serializers.Serializer):
    first_name = serializers.CharField(required=False, allow_blank=True, max_length=100)
    last_name = serializers.CharField(required=False, allow_blank=True, max_length=100)
    bio = serializers.CharField(required=False, allow_blank=True)
    timezone = serializers.CharField(required=False, max_length=64)
    language = serializers.ChoiceField(choices=LANGUAGES, required=False)
    email_notifications = serializers.BooleanField(required=False)

    @transaction.atomic
    def update(self, instance: User, validated_data: dict[str, Any]) -> User:
        user_fields = [
            field
            for field in ("language", "email_notifications")
            if field in validated_data
        ]
        for field in user_fields:
            setattr(instance, field, validated_data.pop(field))
        if user_fields:
            instance.save(update_fields=[*user_fields, "updated_at"])
        profile, _created = Profile.objects.get_or_create(user=instance)
        for field, value in validated_data.items():
            setattr(profile, field, value)
        profile.save()
        return instance

    def to_representation(self, instance: User) -> dict[str, Any]:
        return MeSerializer(instance).data


class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True)

    def validate_old_password(self, value: str) -> str:
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError(_("Old password is incorrect."))
        return value

    def validate_new_password(self, value: str) -> str:
        validate_password(value, self.context["request"].user)
        return value

    def save(self, **kwargs: Any) -> User:
        user = self.context["request"].user
        user.set_password(self.validated_data["new_password"])
        user.save(update_fields=["password", "updated_at"])
        return user
