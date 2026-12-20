import uuid
from django.conf import settings
from django.db import models
from django.core.validators import MinValueValidator
from decimal import Decimal


class Plan(models.Model):
    class Cycle(models.TextChoices):
        MONTHLY = "MONTHLY", "Mensal"
        YEARLY = "YEARLY", "Anual"
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=500, blank=True)
    cycle = models.CharField(max_length=10, choices=Cycle.choices)
    price = models.DecimalField(max_digits=9, decimal_places=2, validators=[MinValueValidator(Decimal("5.00"))])
    enabled = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["price", "id"]
        constraints = [models.CheckConstraint(condition=models.Q(price__gte=Decimal("5.00")), name="billing_plan_min_price")]


class Customer(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="billing_customers")
    environment = models.CharField(max_length=10, choices=[("sandbox", "Sandbox"), ("production", "Produção")], default="sandbox")
    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    provider_id = models.CharField(max_length=100, unique=True, null=True, blank=True)
    attempted = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "environment"], name="billing_unique_customer_environment")]


class Subscription(models.Model):
    class Status(models.TextChoices):
        CREATING = "creating", "Provisionando"
        REVIEW = "review", "Conciliação necessária"
        PENDING = "pending", "Aguardando pagamento"
        ACTIVE = "active", "Ativa"
        OVERDUE = "overdue", "Em atraso"
        CANCELED = "canceled", "Cancelada"
        FAILED = "failed", "Não criada"

    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="subscriptions")
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT)
    plan_name = models.CharField(max_length=100)
    cycle = models.CharField(max_length=10, choices=Plan.Cycle.choices)
    price = models.DecimalField(max_digits=9, decimal_places=2)
    method = models.CharField(max_length=15, choices=[("PIX", "Pix"), ("CREDIT_CARD", "Cartão")])
    provider_id = models.CharField(max_length=100, unique=True, null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.CREATING)
    paid_until = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    canceled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["customer"], condition=~models.Q(status__in=["canceled", "failed"]), name="billing_one_open_subscription")]


class Payment(models.Model):
    subscription = models.ForeignKey(Subscription, on_delete=models.PROTECT, related_name="payments")
    provider_id = models.CharField(max_length=100, unique=True)
    amount = models.DecimalField(max_digits=9, decimal_places=2)
    due_date = models.DateField()
    status = models.CharField(max_length=40)
    invoice_url = models.URLField(max_length=500, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-due_date", "-id"]
        indexes = [models.Index(fields=["status", "due_date"])]


class Event(models.Model):
    provider_id = models.CharField(max_length=200)
    environment = models.CharField(max_length=10, default="sandbox")
    event_type = models.CharField(max_length=80)
    received_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["provider_id", "environment"], name="billing_unique_event_environment")]


class Audit(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    action = models.CharField(max_length=80)
    reference = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)
