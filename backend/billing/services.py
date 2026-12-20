from calendar import monthrange
from datetime import date, datetime, timedelta, time
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import logging
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime, parse_date
from django.conf import settings
from notifications.models import Notification
from .models import Customer, Subscription, Payment, Audit
from . import provider

log = logging.getLogger("billing")
PAID = ("CONFIRMED", "RECEIVED", "RECEIVED_IN_CASH")
OPEN_PAYMENT = ("PENDING", "OVERDUE", "AWAITING_RISK_ANALYSIS")


def period_end(d, cycle):
    month = d.month + (12 if cycle == "YEARLY" else 1)
    year, month = d.year + (month - 1) // 12, (month - 1) % 12 + 1
    return date(year, month, min(d.day, monthrange(year, month)[1]))


def entitlement(user):
    if not settings.BILLING_REQUIRED or user.is_teacher_or_admin:
        return True
    return Subscription.objects.filter(customer__user=user, customer__environment=settings.ASAAS_ENVIRONMENT, paid_until__gt=timezone.localdate()).exists()


def notify(subscription, key, title, body):
    # Deterministic ID makes duplicate webhook and maintenance runs harmless.
    identity = sha256(f"billing:{subscription.reference}:{key}".encode()).hexdigest()[:32]
    Notification.objects.get_or_create(public_id=identity, defaults={
        "user": subscription.customer.user, "title": title, "body": body,
        "time_label": timezone.localdate().strftime("%d/%m/%Y")})


def recompute(sub):
    paid = sub.payments.filter(status__in=PAID)
    sub.paid_until = max((period_end(p.due_date, sub.cycle) for p in paid), default=None)
    if sub.status not in (Subscription.Status.CANCELED, Subscription.Status.FAILED):
        if sub.paid_until and sub.paid_until > timezone.localdate():
            sub.status = Subscription.Status.ACTIVE
        elif sub.payments.filter(status__in=OPEN_PAYMENT, due_date__lt=timezone.localdate()).exists():
            sub.status = Subscription.Status.OVERDUE
        else:
            sub.status = Subscription.Status.PENDING
    sub.save(update_fields=["status", "paid_until", "updated_at"])


@transaction.atomic
def sync_payment(sub, data):
    sub = Subscription.objects.select_for_update().select_related("customer__user").get(pk=sub.pk)
    if data.get("subscription") != sub.provider_id or data.get("customer") != sub.customer.provider_id:
        raise ValueError("Cobrança não corresponde à assinatura.")
    try:
        amount = Decimal(str(data["value"]))
        due = date.fromisoformat(data.get("originalDueDate") or data["dueDate"])
        pid, state = data["id"], data["status"]
        if not isinstance(pid, str) or not 0 < len(pid) <= 100 or not isinstance(state, str) or not 0 < len(state) <= 40 or not amount.is_finite() or amount != sub.price:
            raise ValueError
    except (ValueError, KeyError, TypeError, InvalidOperation):
        raise ValueError("Cobrança divergente do valor contratado.") from None
    # A partially refunded payment can still appear as RECEIVED at the provider.
    refunds = data.get("refunds") or []
    try:
        refunded = sum((Decimal(str(r["value"])) for r in refunds if r.get("status") == "DONE"), Decimal(0))
        if not refunded.is_finite() or refunded < 0:
            raise ValueError
    except (TypeError, KeyError, ValueError, InvalidOperation, AttributeError):
        raise ValueError("Estorno divergente.") from None
    if state in PAID and refunded > 0:
        state = "REFUNDED" if refunded >= amount else "PARTIALLY_REFUNDED"
    # Do not move a payment between subscriptions.
    payment = Payment.objects.filter(provider_id=pid).first()
    if payment and payment.subscription_id != sub.pk:
        raise ValueError("Cobrança já vinculada a outra assinatura.")
    old = payment.status if payment else None
    confirmed = payment.confirmed_at if payment else None
    if state in PAID and not confirmed:
        value = data.get("confirmedDate") or data.get("paymentDate")
        try:
            if value:
                parsed = parse_datetime(value)
                if parsed is None:
                    parsed = datetime.combine(parse_date(value), time.min)
                confirmed = timezone.make_aware(parsed) if timezone.is_naive(parsed) else parsed
        except (ValueError, TypeError):
            pass
        confirmed = confirmed or timezone.now()
    payment, _ = Payment.objects.update_or_create(provider_id=pid, defaults={
        "subscription": sub, "amount": amount, "due_date": due,
        "status": state, "invoice_url": provider.invoice_link(data.get("invoiceUrl")),
        "confirmed_at": confirmed,
    })
    recompute(sub)
    if state in PAID and old not in PAID:
        notify(sub, f"{pid}:paid", "Pagamento confirmado", "Seu pagamento foi confirmado e o período da assinatura foi atualizado.")
    elif state == "OVERDUE":
        notify(sub, f"{pid}:overdue", "Cobrança em atraso", "Regularize sua assinatura na Área de assinaturas.")
    elif state.startswith(("REFUND", "CHARGEBACK", "PARTIALLY_REFUNDED")):
        notify(sub, f"{pid}:reversal", "Pagamento atualizado", "A cobrança sofreu estorno ou contestação. Confira a sua assinatura.")
    return payment


def provision(sub_id, cpf):
    # Only the first request claims a creating subscription; no automatic POST retry.
    sub = Subscription.objects.select_related("customer__user").get(pk=sub_id)
    customer = sub.customer
    reference = str(customer.reference)
    if not customer.provider_id:
        found = provider.call("GET", "/customers", externalReference=reference).get("data", [])
        if len(found) > 1:
            raise ValueError("Clientes duplicados no provedor.")
        if not found:
            if customer.attempted:
                raise ValueError("Cadastro anterior precisa de conciliação.")
            customer.attempted = True
            customer.save(update_fields=["attempted"])
            found = [provider.call("POST", "/customers", {"name": customer.user.name or customer.user.username,
                      "email": customer.user.email, "cpfCnpj": cpf, "externalReference": reference})]
        customer.provider_id = found[0]["id"]
        customer.save(update_fields=["provider_id"])
    data = provider.call("POST", "/subscriptions", {
        "customer": customer.provider_id, "billingType": sub.method,
        "value": float(sub.price), "nextDueDate": timezone.localdate().isoformat(),
        "cycle": sub.cycle, "description": sub.plan_name, "externalReference": str(sub.reference)
    })
    sub.provider_id = data["id"]
    sub.status = Subscription.Status.PENDING
    sub.save(update_fields=["provider_id", "status", "updated_at"])
    return sub


def refresh(sub):
    if not sub.provider_id:
        if not sub.customer.provider_id:
            customers = provider.call("GET", "/customers", externalReference=str(sub.customer.reference)).get("data", [])
            if len(customers) != 1:
                raise ValueError("Cliente ainda não conciliado.")
            sub.customer.provider_id = customers[0]["id"]
            sub.customer.save(update_fields=["provider_id"])
        found = provider.call("GET", "/subscriptions", externalReference=str(sub.reference),
                              customer=sub.customer.provider_id).get("data", [])
        if len(found) != 1:
            raise ValueError("Assinatura não localizada de forma inequívoca.")
        sub.provider_id = found[0]["id"]
        sub.status = Subscription.Status.PENDING
        sub.save(update_fields=["provider_id", "status", "updated_at"])
    data = provider.call("GET", f"/subscriptions/{sub.provider_id}")
    if data.get("customer") != sub.customer.provider_id:
        raise ValueError("Cliente divergente.")
    if data.get("deleted") or data.get("status") in ("INACTIVE", "EXPIRED"):
        mark_canceled(sub)
    offset = 0
    while True:
        page = provider.call("GET", f"/subscriptions/{sub.provider_id}/payments", limit=100, offset=offset)
        rows = page.get("data", [])
        for row in rows:
            sync_payment(sub, row)
        if not page.get("hasMore") or not rows:
            break
        offset += len(rows)
    sub.refresh_from_db()
    return sub


@transaction.atomic
def mark_canceled(sub):
    sub = Subscription.objects.select_for_update().get(pk=sub.pk)
    sub.status = Subscription.Status.CANCELED
    sub.canceled_at = timezone.now()
    sub.save(update_fields=["status", "canceled_at", "updated_at"])
    sub.payments.filter(status__in=OPEN_PAYMENT).update(status="DELETED", invoice_url="")
    notify(sub, "canceled", "Assinatura cancelada", "A renovação foi encerrada; o período pago permanece disponível.")


def cancel(sub):
    try:
        provider.call("DELETE", f"/subscriptions/{sub.provider_id}")
    except provider.ProviderError as exc:
        if exc.status != 404:
            raise
    mark_canceled(sub)


def maintenance():
    today = timezone.localdate()
    Subscription.objects.filter(customer__environment=settings.ASAAS_ENVIRONMENT, status="creating", updated_at__lt=timezone.now()-timedelta(minutes=10)).update(status="review")
    for sub in Subscription.objects.filter(customer__environment=settings.ASAAS_ENVIRONMENT).exclude(status__in=["creating", "review", "failed", "canceled"]).iterator():
        with transaction.atomic():
            locked = Subscription.objects.select_for_update().select_related("customer__user").get(pk=sub.pk)
            if locked.status in ("canceled", "review", "creating", "failed"):
                continue
            recompute(locked)
            for p in locked.payments.filter(status__in=OPEN_PAYMENT, due_date__lte=today + timedelta(days=3)):
                if p.due_date < today:
                    notify(locked, f"{p.provider_id}:overdue", "Cobrança em atraso", "Acesse suas assinaturas para regularizar.")
                else:
                    notify(locked, f"{p.provider_id}:reminder", "Vencimento próximo", f"Sua cobrança vence em {p.due_date:%d/%m/%Y}.")
