from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.db import connection, transaction
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework_simplejwt.tokens import RefreshToken
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .authentication import SoftCookieJWTAuthentication
from .cookies import clear_jwt_cookies, set_jwt_cookies
from .models import UserProfile
from .serializers import (
    RegisterSerializer,
    UserMeUpdateSerializer,
    UserProfileSerializer,
    UserSerializer,
)

from assistant.models import PersonalWorkoutPlan
PLAN_FIELDS = {"goal", "level", "place", "weekly_frequency", "session_minutes", "equipment", "limitations"}

User = get_user_model()


class AuthThrottle(ScopedRateThrottle):
    scope = "auth"


class FormaTokenObtainPairSerializer(TokenObtainPairSerializer):
    """Aceita username ou e-mail no campo username."""

    def validate(self, attrs):
        login = (attrs.get("username") or "").strip()
        if "@" in login:
            user = User.objects.filter(email__iexact=login).first()
            if user:
                attrs["username"] = user.get_username()
        return super().validate(attrs)


@method_decorator(csrf_protect, name="dispatch")
class FormaTokenObtainPairView(TokenObtainPairView):
    """
    Login com cookies HttpOnly.

    Campo opcional `portal`:
    - `student` — só contas role=student
    - `management` — só teacher/admin (área de gestão)

    O portal nunca atribui permissões; só rejeita a sessão se o papel
    real da conta não corresponder à porta de entrada.
    """

    serializer_class = FormaTokenObtainPairSerializer
    throttle_classes = [AuthThrottle]
    permission_classes = [permissions.AllowAny]

    def post(self, request, *args, **kwargs):
        portal = request.data.get("portal", "")
        if portal not in ("", "student", "management"):
            return Response({"detail": "Portal inválido."}, status=400)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = serializer.user
        role = getattr(user, "role", User.Role.STUDENT)
        is_management = (
            role in (User.Role.TEACHER, User.Role.ADMIN) or user.is_superuser
        )

        if portal == "student" and is_management:
            return Response(
                {
                    "detail": (
                        "Esta conta pertence à área de gestão. "
                        "Use o acesso de administração."
                    ),
                    "code": "portal_management_required",
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        if portal == "management" and not is_management:
            return Response(
                {
                    "detail": (
                        "Esta conta é de aluno. Use o acesso do aluno em /login."
                    ),
                    "code": "portal_student_required",
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        access = serializer.validated_data.get("access")
        refresh = serializer.validated_data.get("refresh")
        if role == User.Role.ADMIN or user.is_superuser:
            home = "/admin"
        elif role == User.Role.TEACHER:
            home = "/professor"
        else:
            home = "/"
        # Não devolve tokens no body (evita XSS via JS).
        response = Response({"detail": "ok", "role": role, "home": home})
        if access and refresh:
            set_jwt_cookies(response, access, refresh)
        return response


@method_decorator(csrf_protect, name="dispatch")
class CookieTokenRefreshView(TokenRefreshView):
    throttle_classes = [AuthThrottle]
    permission_classes = [permissions.AllowAny]

    def post(self, request, *args, **kwargs):
        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        if not data.get("refresh"):
            cookie_refresh = request.COOKIES.get(settings.JWT_REFRESH_COOKIE)
            if cookie_refresh:
                data["refresh"] = cookie_refresh
        serializer = self.get_serializer(data=data)
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError as exc:
            raise InvalidToken(exc.args[0]) from exc
        access = serializer.validated_data["access"]
        refresh = serializer.validated_data.get("refresh")
        response = Response({"detail": "ok"})
        set_jwt_cookies(response, access, refresh)
        return response


@method_decorator(csrf_protect, name="dispatch")
class LogoutView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [AuthThrottle]

    def post(self, request):
        raw = request.COOKIES.get(settings.JWT_REFRESH_COOKIE)
        if raw:
            try:
                RefreshToken(raw).blacklist()
            except TokenError:
                pass
        response = Response({"detail": "ok"})
        clear_jwt_cookies(response)
        return response


class CsrfView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        response = Response({"csrfToken": get_token(request._request)})
        response["Cache-Control"] = "no-store"
        return response


class SessionView(APIView):
    """Estado da sessão sem 401 quando não há cookie (evita ruído no boot do frontend)."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = [SoftCookieJWTAuthentication]

    def get(self, request):
        if request.user and request.user.is_authenticated:
            UserProfile.objects.get_or_create(user=request.user)
            return Response(
                {
                    "authenticated": True,
                    "user": UserSerializer(request.user).data,
                }
            )
        return Response({
            "authenticated": False,
            "canRefresh": bool(request.COOKIES.get(settings.JWT_REFRESH_COOKIE)),
        })


@method_decorator(csrf_protect, name="dispatch")
class RegisterView(generics.CreateAPIView):
    authentication_classes = []
    queryset = User.objects.all()
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [AuthThrottle]


class MeView(APIView):
    def get(self, request):
        UserProfile.objects.get_or_create(user=request.user)
        return Response(UserSerializer(request.user).data)

    @transaction.atomic
    def patch(self, request):
        user = request.user
        me_serializer = UserMeUpdateSerializer(
            user, data=request.data, partial=True
        )
        me_serializer.is_valid(raise_exception=True)
        me_serializer.save()

        profile_data = request.data.get("profile")
        if profile_data is not None:
            profile, _ = UserProfile.objects.get_or_create(user=user)
            serializer = UserProfileSerializer(
                profile, data=profile_data, partial=True
            )
            serializer.is_valid(raise_exception=True)
            changed = any(getattr(profile, k) != v for k, v in serializer.validated_data.items() if k in PLAN_FIELDS)
            serializer.save()
            if changed:
                PersonalWorkoutPlan.objects.filter(user=user).delete()
            if request.data.get("onboarded") is True or profile_data:
                user.onboarded = True
                user.save(update_fields=["onboarded"])
        return Response(UserSerializer(user).data)


class ProfileView(APIView):
    def get(self, request):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        return Response(UserProfileSerializer(profile).data)

    def patch(self, request):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        serializer = UserProfileSerializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        changed = any(getattr(profile, k) != v for k, v in serializer.validated_data.items() if k in PLAN_FIELDS)
        serializer.save()
        if changed:
            PersonalWorkoutPlan.objects.filter(user=request.user).delete()
        request.user.onboarded = True
        request.user.save(update_fields=["onboarded"])
        return Response(serializer.data)


class HealthView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
            from django.core.cache import cache
            from uuid import uuid4
            k = "health:" + uuid4().hex
            cache.set(k, "ok", 15)
            if cache.get(k) != "ok":
                raise RuntimeError("Cache indisponível")
            cache.delete(k)
        except Exception:
            return Response({"status": "unavailable"}, status=503)
        return Response({"status": "ok", "service": "aster-coach-api"})


@method_decorator(csrf_protect, name="dispatch")
class PasswordResetRequestView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [AuthThrottle]

    def post(self, request):
        email = (request.data.get("email") or "").strip()
        payload = {
            "detail": (
                "Se existir uma conta com este e-mail, enviaremos instruções "
                "para redefinir a senha."
            )
        }
        if not email:
            return Response(
                {"detail": "Informe um e-mail."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user and user.email:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            frontend = getattr(settings, "FRONTEND_URL", "http://localhost:5173")
            reset_url = f"{frontend}/redefinir-senha?uid={uid}&token={token}"
            subject = "Redefinir senha — Aster Coach"
            body = (
                f"Olá, {user.name or user.username}.\n\n"
                f"Recebemos um pedido para redefinir sua senha.\n"
                f"Abra o link abaixo (válido por tempo limitado):\n\n"
                f"{reset_url}\n\n"
                f"Se você não pediu isso, ignore este e-mail.\n"
            )
            try:
                send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=False)
            except Exception:
                import logging
                logging.getLogger(__name__).warning("Password reset delivery failed")
            if settings.DEBUG:
                payload["devResetUrl"] = reset_url

        return Response(payload)


@method_decorator(csrf_protect, name="dispatch")
class PasswordResetConfirmView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [AuthThrottle]

    def post(self, request):
        uid = request.data.get("uid") or ""
        token = request.data.get("token") or ""
        password = request.data.get("password") or ""
        try:
            user_id = force_str(urlsafe_base64_decode(uid))
            user = User.objects.get(pk=user_id)
        except Exception:
            return Response(
                {"detail": "Link inválido ou expirado."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not default_token_generator.check_token(user, token):
            return Response(
                {"detail": "Link inválido ou expirado."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            validate_password(password, user=user)
        except DjangoValidationError as exc:
            return Response(
                {"detail": list(exc.messages)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        user.set_password(password)
        user.save()
        return Response({"detail": "Senha atualizada. Você já pode entrar."})
