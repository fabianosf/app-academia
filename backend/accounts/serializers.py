from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from django.db import IntegrityError, transaction

from .models import UserProfile

User = get_user_model()


class UserProfileSerializer(serializers.ModelSerializer):
    weekly_frequency = serializers.IntegerField(min_value=1, max_value=7, required=False)
    session_minutes = serializers.IntegerField(min_value=5, max_value=180, required=False)
    equipment = serializers.ListField(child=serializers.CharField(max_length=100), max_length=30, required=False)
    limitations = serializers.CharField(max_length=2000, allow_blank=True, required=False)
    notifications = serializers.SerializerMethodField()

    class Meta:
        model = UserProfile
        fields = [
            "goal",
            "level",
            "place",
            "weekly_frequency",
            "session_minutes",
            "equipment",
            "limitations",
            "notifications",
            "camera_consent",
            "notify_reminders",
            "notify_live",
            "notify_nina",
        ]
        extra_kwargs = {
            "notify_reminders": {"write_only": True, "required": False},
            "notify_live": {"write_only": True, "required": False},
            "notify_nina": {"write_only": True, "required": False},
        }

    def get_notifications(self, obj):
        return {
            "reminders": obj.notify_reminders,
            "live": obj.notify_live,
            "nina": obj.notify_nina,
        }

    def update(self, instance, validated_data):
        notifications = self.initial_data.get("notifications")
        if isinstance(notifications, dict):
            if "reminders" in notifications:
                instance.notify_reminders = serializers.BooleanField().run_validation(notifications["reminders"])
            if "live" in notifications:
                instance.notify_live = serializers.BooleanField().run_validation(notifications["live"])
            if "nina" in notifications:
                instance.notify_nina = serializers.BooleanField().run_validation(notifications["nina"])
        return super().update(instance, validated_data)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["weeklyFrequency"] = data.pop("weekly_frequency")
        data["sessionMinutes"] = data.pop("session_minutes")
        data["cameraConsent"] = data.pop("camera_consent")
        data.pop("notify_reminders", None)
        data.pop("notify_live", None)
        data.pop("notify_nina", None)
        return data


class UserSerializer(serializers.ModelSerializer):
    profile = UserProfileSerializer(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "name",
            "avatar_initials",
            "streak_days",
            "plan",
            "subscription_status",
            "onboarded",
            "theme",
            "profile",
        ]
        read_only_fields = [
            "id",
            "username",
            "plan",
            "subscription_status",
            "streak_days",
            "avatar_initials",
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["avatarInitials"] = data.pop("avatar_initials")
        data["streakDays"] = data.pop("streak_days")
        data["subscriptionStatus"] = data.pop("subscription_status")
        from billing.services import entitlement
        data["billingAccess"] = entitlement(instance)
        data["isStaff"] = bool(instance.is_staff)
        data["role"] = getattr(instance, "role", "student")
        data["isPlatformAdmin"] = bool(
            getattr(instance, "role", None) == "admin" or instance.is_superuser
        )
        data["isTeacher"] = bool(getattr(instance, "role", None) == "teacher")
        return data


class UserMeUpdateSerializer(serializers.ModelSerializer):
    """Campos editáveis pelo próprio utilizador — nunca plan/subscription."""

    class Meta:
        model = User
        fields = ["name", "email", "theme", "onboarded"]

    def validate_email(self, value):
        value = (value or "").strip()
        if not value:
            return value
        qs = User.objects.filter(email__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Este e-mail já está em uso.")
        return value

    def validate_theme(self, value):
        if value not in ("light", "dark"):
            raise serializers.ValidationError("Tema inválido.")
        return value


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=256)
    email = serializers.EmailField(required=True, allow_blank=False)
    username = serializers.CharField(required=False, max_length=150)

    class Meta:
        model = User
        fields = ["username", "email", "password", "name"]

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("Este e-mail já está em uso.")
        return value

    def validate_password(self, value):
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages)) from exc
        return value

    def create(self, validated_data):
        password = validated_data.pop("password")
        import uuid
        validated_data.setdefault("username", f"user_{uuid.uuid4().hex}")
        user = User(**validated_data)
        user.role = User.Role.STUDENT
        user.is_staff = False
        user.is_superuser = False
        user.set_password(password)
        try:
            with transaction.atomic():
                user.save()
                UserProfile.objects.get_or_create(user=user)
        except IntegrityError as exc:
            raise serializers.ValidationError({"email": "Conta já cadastrada."}) from exc
        return user
