import logging
import re
from datetime import timedelta
from decimal import Decimal
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Sum, Q
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from rest_framework import permissions, serializers
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.throttling import ScopedRateThrottle
from accounts.permissions import IsPlatformAdmin, IsStudent
from .models import Plan, Customer, Subscription, Payment, Event, Audit
from . import provider, services

logger = logging.getLogger("billing")
User = get_user_model()


class PlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = ["id", "name", "description", "cycle", "price", "enabled"]


class SubscribeSerializer(serializers.Serializer):
    plan_id = serializers.IntegerField(min_value=1)
    method = serializers.ChoiceField(choices=["PIX", "CREDIT_CARD"])
    cpf = serializers.CharField(max_length=18, required=False, allow_blank=True)

    def validate_cpf(self, value):
        digits = re.sub(r"[.\-/\s]", "", value)
        if digits and (not digits.isascii() or not digits.isdigit() or len(digits) not in (11, 14) or len(set(digits)) == 1):
            raise serializers.ValidationError("Informe CPF ou CNPJ válido.")
        return digits


def payment_data(p):
    return {"id": p.pk, "amount": str(p.amount), "status": p.status, "due_date": p.due_date,
            "invoice_url": p.invoice_url if p.status in services.OPEN_PAYMENT else "", "confirmed_at": p.confirmed_at}


def subscription_data(s, payments=False):
    output = {"id": s.pk, "plan": s.plan_name, "price": str(s.price), "cycle": s.cycle,
              "method": s.method, "status": s.status, "paid_until": s.paid_until,
              "created_at": s.created_at, "can_cancel": bool(s.provider_id and s.status not in ("canceled", "failed", "creating", "review")),
              "can_refresh": s.status not in ("failed", "creating", "canceled"),
              "can_release": bool(s.status == "review" and not s.provider_id and s.created_at <= timezone.now()-timedelta(minutes=15))}
    if payments:
        output["payments"] = [payment_data(p) for p in s.payments.all()[:50]]
    return output


def unavailable():
    return Response({"detail": "Cobranças ainda não configuradas ou provedor temporariamente indisponível."}, status=503)


def review_response():
    return Response({"detail": "A operação precisa de conciliação. Não contrate novamente; atualize a assinatura ou fale com o suporte."}, status=409)


class PlansView(APIView):
    def get(self, request):
        return Response({"plans": PlanSerializer(Plan.objects.filter(enabled=True), many=True).data,
                         "configured": provider.ready(), "required": settings.BILLING_REQUIRED, "environment": settings.ASAAS_ENVIRONMENT})


class MySubscriptionView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        rows = Subscription.objects.filter(customer__user=request.user, customer__environment=settings.ASAAS_ENVIRONMENT).prefetch_related("payments")
        return Response({"subscriptions": [subscription_data(s, True) for s in rows[:20]],
                         "access": services.entitlement(request.user), "required": settings.BILLING_REQUIRED,
                         "customer_registered": Customer.objects.filter(user=request.user, environment=settings.ASAAS_ENVIRONMENT, provider_id__isnull=False).exists()})


class SubscribeView(APIView):
    permission_classes = [IsStudent]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "billing"

    def post(self, request):
        if not provider.ready():
            return unavailable()
        ser = SubscribeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        plan = Plan.objects.filter(pk=data["plan_id"], enabled=True).first()
        if not plan:
            return Response({"detail": "Plano indisponível."}, status=404)
        try:
            with transaction.atomic():
                User.objects.select_for_update().get(pk=request.user.pk)
                customer, _ = Customer.objects.get_or_create(user=request.user, environment=settings.ASAAS_ENVIRONMENT)
                if Subscription.objects.filter(customer=customer).exclude(status__in=["failed", "canceled"]).exists():
                    return Response({"detail": "Já existe uma assinatura em andamento."}, status=409)
                if Subscription.objects.filter(customer=customer, paid_until__gt=timezone.localdate()).exists():
                    return Response({"detail": "Você já possui um período pago. Aguarde o vencimento antes de contratar novamente."}, status=409)
                if not customer.provider_id and not data.get("cpf"):
                    return Response({"detail": "Informe CPF ou CNPJ para identificação do pagador no Asaas."}, status=400)
                sub = Subscription.objects.create(customer=customer, plan=plan, plan_name=plan.name,
                    cycle=plan.cycle, price=plan.price, method=data["method"])
                Audit.objects.create(actor=request.user, action="subscribe", reference=str(sub.reference))
        except IntegrityError:
            return Response({"detail": "Já existe uma contratação em andamento."}, status=409)
        try:
            sub = services.provision(sub.pk, data.get("cpf", ""))
        except provider.ProviderError as exc:
            if exc.status in (400, 422):
                # An explicit validation rejection is not an uncertain transport timeout.
                customer.refresh_from_db()
                if not customer.provider_id:
                    Customer.objects.filter(pk=customer.pk).update(attempted=False)
                Subscription.objects.filter(pk=sub.pk, status="creating").update(status="failed")
                return Response({"detail": "O Asaas rejeitou o cadastro ou o plano. Confira o documento e tente novamente."}, status=400)
            Subscription.objects.filter(pk=sub.pk, status="creating").update(status="review")
            logger.warning("Assinatura necessita conciliação: %s", sub.reference)
            return review_response()
        except (ValueError, KeyError, TypeError):
            Subscription.objects.filter(pk=sub.pk, status="creating").update(status="review")
            logger.warning("Assinatura necessita conciliação: %s", sub.reference)
            return review_response()
        try:
            services.refresh(sub)
        except (provider.ProviderError, ValueError, KeyError, TypeError):
            logger.warning("Primeira cobrança ainda não sincronizada: %s", sub.reference)
        sub.refresh_from_db()
        return Response(subscription_data(sub, True), status=201)


class SubscriptionActionView(APIView):
    permission_classes = [IsStudent]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "billing"

    def post(self, request, pk, action):
        sub = Subscription.objects.filter(pk=pk, customer__user=request.user, customer__environment=settings.ASAAS_ENVIRONMENT).select_related("customer__user").first()
        if not sub:
            return Response({"detail": "Assinatura não encontrada."}, status=404)
        if not provider.ready():
            return unavailable()
        try:
            if action == "refresh":
                if sub.status in ("creating", "failed", "canceled"):
                    return Response({"detail": "Assinatura não pode ser atualizada neste estado."}, status=409)
                services.refresh(sub)
            elif action == "cancel":
                if sub.status == "canceled":
                    return Response(subscription_data(sub, True))
                if not sub.provider_id or sub.status in ("creating", "review", "failed"):
                    return review_response()
                services.cancel(sub)
            else:
                return Response(status=404)
            Audit.objects.create(actor=request.user, action=action, reference=str(sub.reference))
        except (provider.ProviderError, ValueError, KeyError, TypeError):
            return review_response()
        sub.refresh_from_db()
        return Response(subscription_data(sub, True))


class WebhookView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = []

    def post(self, request):
        secret = settings.ASAAS_WEBHOOK_TOKEN
        if len(secret) < 32 or not constant_time_compare(request.headers.get("asaas-access-token", ""), secret):
            return Response(status=403)
        if not isinstance(request.data, dict):
            return Response(status=400)
        eid, kind = request.data.get("id"), request.data.get("event")
        if not isinstance(eid, str) or not 0 < len(eid) <= 200 or not isinstance(kind, str) or not 0 < len(kind) <= 80:
            return Response(status=400)
        if Event.objects.filter(provider_id=eid, environment=settings.ASAAS_ENVIRONMENT, processed_at__isnull=False).exists():
            return Response({"ok": True})
        try:
            with transaction.atomic():
                event, _ = Event.objects.get_or_create(provider_id=eid, environment=settings.ASAAS_ENVIRONMENT, defaults={"event_type": kind})
                event = Event.objects.select_for_update().get(pk=event.pk)
                if event.processed_at:
                    return Response({"ok": True})
                if kind.startswith("PAYMENT_"):
                    raw = request.data.get("payment")
                    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str):
                        return Response(status=400)
                    p_id = raw["id"]
                    if not re.fullmatch(r"pay_[A-Za-z0-9_-]+", p_id):
                        return Response(status=400)
                    sub = Subscription.objects.filter(provider_id=raw.get("subscription"), customer__environment=settings.ASAAS_ENVIRONMENT).exclude(provider_id=None).select_related("customer__user").first()
                    if not sub and raw.get("subscription"):
                        # Subscription creation may race a delivery: retry for our customers.
                        if Customer.objects.filter(provider_id=raw.get("customer"), environment=settings.ASAAS_ENVIRONMENT).exclude(provider_id=None).exists():
                            return Response(status=503)
                    if sub:
                        try:
                            current = provider.call("GET", f"/payments/{p_id}")
                        except provider.ProviderError as exc:
                            if kind != "PAYMENT_DELETED" or exc.status != 404:
                                raise
                            current = dict(raw, status="DELETED")
                        services.sync_payment(sub, dict(current, status="DELETED") if current.get("deleted") else current)
                elif kind.startswith("SUBSCRIPTION_"):
                    raw = request.data.get("subscription")
                    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str):
                        return Response(status=400)
                    sub = Subscription.objects.filter(provider_id=raw["id"], customer__environment=settings.ASAAS_ENVIRONMENT).first()
                    if not sub and Customer.objects.filter(provider_id=raw.get("customer"), environment=settings.ASAAS_ENVIRONMENT).exclude(provider_id=None).exists():
                        return Response(status=503)
                    if sub and kind in ("SUBSCRIPTION_DELETED", "SUBSCRIPTION_INACTIVATED"):
                        # Verify current state rather than treating a delayed event as canonical.
                        try:
                            current = provider.call("GET", f"/subscriptions/{sub.provider_id}")
                        except provider.ProviderError as exc:
                            if kind != "SUBSCRIPTION_DELETED" or exc.status != 404:
                                raise
                            current = {"deleted": True}
                        if current.get("deleted") or current.get("status") == "INACTIVE":
                            services.mark_canceled(sub)
                event.processed_at = timezone.now()
                event.save(update_fields=["processed_at"])
        except (provider.ProviderError, ValueError, KeyError, TypeError, IntegrityError):
            logger.warning("Webhook Asaas não conciliado; nova entrega necessária. Evento %s", eid)
            return Response(status=503)
        return Response({"ok": True})


class AdminPlansView(APIView):
    permission_classes = [IsPlatformAdmin]
    def get(self, request, pk=None):
        return Response(PlanSerializer(Plan.objects.all(), many=True).data)

    def post(self, request, pk=None):
        if pk is not None:
            return Response(status=405)
        s = PlanSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        plan = s.save()
        Audit.objects.create(actor=request.user, action="plan_created", reference=str(plan.pk))
        return Response(s.data, status=201)

    def patch(self, request, pk=None):
        if pk is None:
            return Response(status=405)
        plan = Plan.objects.filter(pk=pk).first()
        if not plan:
            return Response(status=404)
        s = PlanSerializer(plan, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        Audit.objects.create(actor=request.user, action="plan_updated", reference=str(plan.pk))
        return Response(s.data)


class AdminFinanceView(APIView):
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        today = timezone.localdate()
        subs = Subscription.objects.filter(customer__environment=settings.ASAAS_ENVIRONMENT).select_related("customer__user")
        payment_qs = Payment.objects.filter(subscription__customer__environment=settings.ASAAS_ENVIRONMENT)
        confirmed = payment_qs.filter(status__in=services.PAID)
        late = payment_qs.filter(status__in=services.OPEN_PAYMENT, due_date__lt=today)
        month_start = today.replace(day=1)
        counts = {"students": User.objects.filter(role="student", is_active=True).count(),
                  "teachers": User.objects.filter(role="teacher", is_active=True).count(),
                  "active": subs.filter(paid_until__gt=today).count(),
                  "overdue": late.values("subscription_id").distinct().count(),
                  "pending": subs.filter(status="pending").count(),
                  "review": subs.filter(status__in=["creating", "review"]).count(),
                  "confirmed_month": str(confirmed.filter(confirmed_at__date__gte=month_start).aggregate(value=Sum("amount"))["value"] or Decimal(0)),
                  "overdue_amount": str(late.aggregate(value=Sum("amount"))["value"] or Decimal(0))}
        query = request.query_params.get("q", "").strip()[:100]
        state = request.query_params.get("status", "")
        if query:
            subs = subs.filter(Q(customer__user__name__icontains=query) | Q(customer__user__email__icontains=query))
        if state in Subscription.Status.values:
            subs = subs.filter(status=state)
        try:
            page = max(1, min(int(request.query_params.get("page", "1")), 100000))
        except ValueError:
            return Response(status=400)
        total = subs.count()
        rows = []
        for sub in subs.prefetch_related("payments")[(page - 1)*25:page*25]:
            rows.append(dict(subscription_data(sub, True), student=sub.customer.user.name or sub.customer.user.username,
                             email=sub.customer.user.email))
        last = Event.objects.filter(environment=settings.ASAAS_ENVIRONMENT, processed_at__isnull=False).order_by("-processed_at").first()
        return Response({"metrics": counts, "results": rows, "total": total, "page": page,
                         "integration": {"configured": provider.ready(), "environment": settings.ASAAS_ENVIRONMENT,
                             "required": settings.BILLING_REQUIRED, "last_webhook": last.processed_at if last else None}})


class AdminReconcileView(APIView):
    permission_classes = [IsPlatformAdmin]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "billing"

    def post(self, request, pk):
        sub = Subscription.objects.filter(pk=pk, customer__environment=settings.ASAAS_ENVIRONMENT).select_related("customer__user").first()
        if not sub:
            return Response(status=404)
        if sub.status in ("creating", "failed", "canceled"):
            return review_response()
        try:
            services.refresh(sub)
        except (provider.ProviderError, ValueError, KeyError, TypeError):
            return review_response()
        Audit.objects.create(actor=request.user, action="admin_reconcile", reference=str(sub.reference))
        return Response(subscription_data(sub, True))


class AdminReleaseView(APIView):
    """Resolve an uncertain creation only after confirming no remote recurrence exists."""
    permission_classes = [IsPlatformAdmin]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "billing"

    def post(self, request, pk):
        if request.data.get("confirm") is not True:
            return Response({"detail": "Confirme a verificação manual no painel Asaas."}, status=400)
        with transaction.atomic():
            sub = Subscription.objects.select_for_update().filter(pk=pk, customer__environment=settings.ASAAS_ENVIRONMENT).first()
            if not sub:
                return Response(status=404)
            if sub.status != "review" or sub.provider_id or sub.created_at > timezone.now() - timedelta(minutes=15):
                return Response({"detail": "Aguarde 15 minutos e use Conciliar. Só tentativas sem ID remoto podem ser liberadas."}, status=409)
            customer = Customer.objects.select_for_update().get(pk=sub.customer_id)
            try:
                found = provider.call("GET", "/subscriptions", externalReference=str(sub.reference), includeDeleted="true").get("data", [])
                if found:
                    return Response({"detail": "Assinatura encontrada no Asaas. Use Conciliar; não libere outra contratação."}, status=409)
                if not customer.provider_id:
                    customers = provider.call("GET", "/customers", externalReference=str(customer.reference)).get("data", [])
                    if len(customers) > 1:
                        return review_response()
                    if customers:
                        customer.provider_id = customers[0]["id"]
                    customer.attempted = bool(customers)
                    customer.save(update_fields=["provider_id", "attempted"])
            except (provider.ProviderError, KeyError, TypeError):
                return unavailable()
            sub.status = Subscription.Status.FAILED
            sub.save(update_fields=["status", "updated_at"])
            Audit.objects.create(actor=request.user, action="admin_release_verified_absent", reference=str(sub.reference))
            services.notify(sub, "released", "Nova contratação disponível", "A tentativa anterior foi conciliada; você pode contratar novamente.")
        return Response(subscription_data(sub, True))


class AdminCancelView(APIView):
    permission_classes = [IsPlatformAdmin]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "billing"

    def post(self, request, pk):
        sub = Subscription.objects.filter(pk=pk, customer__environment=settings.ASAAS_ENVIRONMENT).first()
        if not sub:
            return Response(status=404)
        if sub.status == "canceled":
            return Response(subscription_data(sub, True))
        if not sub.provider_id or sub.status in ("creating", "review", "failed"):
            return review_response()
        try:
            services.cancel(sub)
        except provider.ProviderError:
            return review_response()
        Audit.objects.create(actor=request.user, action="admin_cancel", reference=str(sub.reference))
        sub.refresh_from_db()
        return Response(subscription_data(sub, True))


class AdminAccountView(APIView):
    permission_classes = [IsPlatformAdmin]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "billing"

    def get(self, request):
        if not provider.ready():
            return unavailable()
        try:
            data = provider.call("GET", "/myAccount/accountNumber")
        except provider.ProviderError:
            return unavailable()
        number = str(data.get("account") or data.get("accountNumber") or "")
        return Response({"connected": True, "agency": str(data.get("agency", "")), "account_last4": number[-4:]})

class AdminExportView(APIView):
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        import csv
        from django.http import StreamingHttpResponse
        class Echo:
            def write(self, value):
                return value
        def safe(v):
            # Prevent Excel formula injection from user-entered strings.
            text = str(v or "")
            return "'" + text if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else text
        writer = csv.writer(Echo(), delimiter=";")
        def rows():
            yield "\ufeff"
            yield writer.writerow(["Aluno", "Email", "Plano", "Periodicidade", "Valor BRL", "Status", "Pago até"])
            for s in Subscription.objects.filter(customer__environment=settings.ASAAS_ENVIRONMENT).select_related("customer__user").iterator():
                yield writer.writerow([safe(s.customer.user.name or s.customer.user.username), safe(s.customer.user.email),
                    safe(s.plan_name), s.cycle, str(s.price).replace(".", ","), s.status, s.paid_until or ""])
        Audit.objects.create(actor=request.user, action="finance_export", reference="subscriptions")
        response = StreamingHttpResponse(rows(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="assinaturas.csv"'
        response["Cache-Control"] = "no-store"
        return response


class AdminOperationsView(APIView):
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        from django.db import connection
        from django.core.cache import cache
        from datetime import datetime
        import uuid
        db_ok = cache_ok = False
        heartbeat = errors = last_error = None
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                db_ok = cursor.fetchone()[0] == 1
        except Exception:
            logger.exception("Verificação de banco indisponível")
        try:
            key = "health:" + uuid.uuid4().hex
            cache.set(key, "ok", 15)
            cache_ok = cache.get(key) == "ok"
            cache.delete(key)
            heartbeat = cache.get("billing:maintenance_heartbeat")
            hour = int(timezone.now().timestamp()) // 3600
            errors = sum(cache.get(f"ops:5xx:{h}", 0) for h in range(hour-23, hour+1))
            last_error = cache.get("ops:last_5xx")
        except Exception:
            logger.exception("Verificação de cache indisponível")
        return Response({"database": db_ok, "cache": cache_ok, "maintenance_heartbeat": heartbeat, "http_5xx_24h": errors, "last_error": last_error})
