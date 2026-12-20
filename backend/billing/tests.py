from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from accounts.models import User
from notifications.models import Notification
from billing.models import Customer, Plan, Subscription, Payment, Event
from billing import services, provider

TOKEN = "x" * 40

@override_settings(ASAAS_API_KEY="test-key", ASAAS_WEBHOOK_TOKEN=TOKEN, ASAAS_ENVIRONMENT="sandbox", BILLING_REQUIRED=True)
class BillingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = User.objects.create_user(username="student", email="student@example.test")
        cls.other = User.objects.create_user(username="other", email="other@example.test")
        cls.admin = User.objects.create_user(username="admin", role="admin")
        cls.teacher = User.objects.create_user(username="teacher", role="teacher")
        cls.plan = Plan.objects.create(name="Mensal", price=Decimal("59.90"), cycle="MONTHLY", enabled=True)
        cls.customer = Customer.objects.create(user=cls.student, provider_id="cus_test")

    def auth(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def sub(self, **kwargs):
        values = dict(customer=self.customer, plan=self.plan, plan_name=self.plan.name, cycle=self.plan.cycle,
                      price=self.plan.price, method="PIX", provider_id="sub_test", status="pending")
        values.update(kwargs)
        return Subscription.objects.create(**values)

    def payment(self, status="CONFIRMED", **kwargs):
        data = dict(id="pay_test", customer="cus_test", subscription="sub_test", value=59.90,
                    dueDate=timezone.localdate().isoformat(), status=status,
                    invoiceUrl="https://www.asaas.com/i/test")
        data.update(kwargs)
        return data

    def webhook(self, event, data, token=TOKEN):
        return APIClient().post("/api/billing/webhook/asaas/", {"id":event,"event":"PAYMENT_"+data["status"],"payment":data},
                                format="json", HTTP_ASAAS_ACCESS_TOKEN=token)

    def test_student_access_blocked_but_checkout_profile_allowed(self):
        c = self.auth(self.student)
        for url in ["/api/workouts/", "/api/exercises/", "/api/live/classes/", "/api/assistant/workout-plan/"]:
            self.assertEqual(c.get(url).status_code, 403, url)
        self.assertEqual(c.get("/api/billing/me/").status_code, 200)
        self.assertEqual(c.get("/api/me/").data["billingAccess"], False)
        self.assertEqual(c.get("/api/billing/admin/finance/").status_code, 403)
        self.assertEqual(self.auth(self.teacher).get("/api/workouts/").status_code, 200)

    def test_plan_management_and_no_arbitrary_price(self):
        c = self.auth(self.admin)
        self.assertEqual(c.post("/api/billing/admin/plans/", {"name":"Anual","cycle":"YEARLY","price":"1.00"}, format="json").status_code,400)
        r=c.post("/api/billing/admin/plans/", {"name":"Anual","cycle":"YEARLY","price":"490.00","enabled":True}, format="json")
        self.assertEqual(r.status_code,201)
        self.assertEqual(len(self.auth(self.student).get("/api/billing/plans/").data["plans"]),2)

    @patch("billing.provider.call")
    def test_subscribe_uses_server_price_and_prevents_duplicate(self, call):
        call.side_effect=[{"id":"sub_test"}, {"id":"sub_test","customer":"cus_test","status":"ACTIVE"}, {"data":[self.payment("PENDING")],"hasMore":False}]
        c=self.auth(self.student)
        r=c.post("/api/billing/subscribe/", {"plan_id":self.plan.pk,"method":"PIX","price":"0.01"},format="json")
        self.assertEqual(r.status_code,201,r.data)
        self.assertEqual(call.call_args_list[0].args[2]["value"],59.9)
        self.assertEqual(r.data["payments"][0]["invoice_url"],"https://www.asaas.com/i/test")
        self.assertEqual(c.post("/api/billing/subscribe/", {"plan_id":self.plan.pk,"method":"PIX"},format="json").status_code,409)
        self.assertFalse(services.entitlement(self.student))

    @patch("billing.provider.call")
    def test_webhook_auth_idempotence_and_confirmed_access(self, call):
        s=self.sub()
        self.assertEqual(self.webhook("evt1",self.payment(),token="bad").status_code,403)
        call.return_value=self.payment()
        self.assertEqual(self.webhook("evt1",self.payment()).status_code,200)
        self.assertEqual(self.webhook("evt1",self.payment()).status_code,200)
        self.assertEqual(call.call_count,1)
        self.assertEqual(Payment.objects.count(),1)
        self.assertEqual(Notification.objects.filter(user=self.student).count(),1)
        s.refresh_from_db()
        self.assertEqual(s.status,"active")
        self.assertTrue(services.entitlement(self.student))
        self.assertEqual(self.auth(self.student).get("/api/workouts/").status_code,200)
        self.assertFalse(services.entitlement(self.other))

    @patch("billing.provider.call")
    def test_refund_and_out_of_order_event_canonical_state(self, call):
        s=self.sub()
        call.return_value=self.payment()
        self.webhook("evt1",self.payment())
        call.return_value=self.payment("REFUNDED")
        self.assertEqual(self.webhook("evt2",self.payment("REFUNDED")).status_code,200)
        self.assertEqual(self.webhook("evt3",self.payment()).status_code,200)
        s.refresh_from_db()
        self.assertIsNone(s.paid_until)
        self.assertFalse(services.entitlement(self.student))

    @patch("billing.provider.call")
    def test_wrong_amount_never_unlocks(self, call):
        self.sub()
        call.return_value=self.payment(value=1)
        self.assertEqual(self.webhook("evt1",self.payment()).status_code,503)
        self.assertFalse(services.entitlement(self.student))
        self.assertFalse(Event.objects.filter(provider_id="evt1",processed_at__isnull=False).exists())

    @patch("billing.provider.call")
    def test_timeout_blocks_duplicate(self, call):
        call.side_effect=provider.ProviderError()
        c=self.auth(self.student)
        payload={"plan_id":self.plan.pk,"method":"CREDIT_CARD"}
        self.assertEqual(c.post("/api/billing/subscribe/", payload,format="json").status_code,409)
        self.assertEqual(c.post("/api/billing/subscribe/", payload,format="json").status_code,409)
        self.assertEqual(call.call_count,1)
        self.assertEqual(Subscription.objects.get().status,"review")

    @patch("billing.provider.call")
    def test_cancel_retains_paid_period_and_prevents_cross_account(self, call):
        s=self.sub()
        services.sync_payment(s,self.payment())
        c=self.auth(self.other)
        self.assertEqual(c.post(f"/api/billing/subscriptions/{s.pk}/cancel/").status_code,404)
        call.return_value={"deleted":True}
        self.assertEqual(self.auth(self.student).post(f"/api/billing/subscriptions/{s.pk}/cancel/").status_code,200)
        s.refresh_from_db()
        self.assertEqual(s.status,"canceled")
        self.assertTrue(services.entitlement(self.student))

    def test_reminders_no_duplicates_and_overdue_report(self):
        s=self.sub()
        services.sync_payment(s,self.payment("PENDING",dueDate=(timezone.localdate()-timedelta(days=2)).isoformat()))
        services.maintenance(); services.maintenance()
        self.assertEqual(Notification.objects.count(),1)
        r=self.auth(self.admin).get("/api/billing/admin/finance/")
        self.assertEqual(r.data["metrics"]["overdue"],1)
        self.assertEqual(Decimal(r.data["metrics"]["overdue_amount"]),Decimal("59.90"))
        self.assertEqual(self.auth(self.student).get("/api/billing/admin/export/").status_code,403)

    def test_production_does_not_accept_sandbox_entitlement(self):
        s=self.sub()
        services.sync_payment(s,self.payment())
        self.assertTrue(services.entitlement(self.student))
        with override_settings(ASAAS_ENVIRONMENT="production"):
            self.assertFalse(services.entitlement(self.student))
            self.assertEqual(self.auth(self.student).get("/api/billing/me/").data["subscriptions"],[])

    def test_period_end_and_safe_invoice(self):
        self.assertEqual(services.period_end(date(2024,1,31),"MONTHLY"),date(2024,2,29))
        self.assertEqual(services.period_end(date(2024,2,29),"YEARLY"),date(2025,2,28))
        self.assertEqual(provider.invoice_link("https://asaas.com.evil.test/i/test"),"")
        self.assertEqual(provider.invoice_link("javascript:alert(1)"),"")

    @patch("billing.provider.call")
    def test_release_requires_admin_confirmation_and_absence(self, call):
        s=self.sub(status="review",provider_id=None)
        Subscription.objects.filter(pk=s.pk).update(created_at=timezone.now()-timedelta(minutes=20))
        endpoint=f"/api/billing/admin/subscriptions/{s.pk}/release/"
        self.assertEqual(self.auth(self.student).post(endpoint,{"confirm":True},format="json").status_code,403)
        self.assertEqual(self.auth(self.admin).post(endpoint,{},format="json").status_code,400)
        call.return_value={"data":[{"id":"sub_remote"}]}
        self.assertEqual(self.auth(self.admin).post(endpoint,{"confirm":True},format="json").status_code,409)
        call.return_value={"data":[]}
        self.assertEqual(self.auth(self.admin).post(endpoint,{"confirm":True},format="json").status_code,200)
        s.refresh_from_db()
        self.assertEqual(s.status,"failed")

    def test_operations_and_health_permissions(self):
        self.assertEqual(APIClient().get("/api/health/").status_code,200)
        self.assertEqual(self.auth(self.student).get("/api/billing/admin/operations/").status_code,403)
        response=self.auth(self.admin).get("/api/billing/admin/operations/")
        self.assertEqual(response.status_code,200)
        self.assertTrue(response.data["database"])
        self.assertTrue(response.data["cache"])

    def test_partial_refund_not_full_paid_even_if_provider_status_received(self):
        s=self.sub()
        services.sync_payment(s,self.payment("RECEIVED"))
        self.assertTrue(services.entitlement(self.student))
        services.sync_payment(s,self.payment("RECEIVED",refunds=[{"status":"DONE","value":1}]))
        self.assertFalse(services.entitlement(self.student))
        self.assertEqual(Payment.objects.get().status,"PARTIALLY_REFUNDED")
