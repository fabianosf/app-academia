from django.urls import path
from . import views

urlpatterns = [
    path("plans/", views.PlansView.as_view()),
    path("me/", views.MySubscriptionView.as_view()),
    path("subscribe/", views.SubscribeView.as_view()),
    path("subscriptions/<int:pk>/<str:action>/", views.SubscriptionActionView.as_view()),
    path("webhook/asaas/", views.WebhookView.as_view()),
    path("admin/plans/", views.AdminPlansView.as_view()),
    path("admin/plans/<int:pk>/", views.AdminPlansView.as_view()),
    path("admin/finance/", views.AdminFinanceView.as_view()),
    path("admin/subscriptions/<int:pk>/release/", views.AdminReleaseView.as_view()),
    path("admin/subscriptions/<int:pk>/cancel/", views.AdminCancelView.as_view()),
    path("admin/subscriptions/<int:pk>/reconcile/", views.AdminReconcileView.as_view()),
    path("admin/export/", views.AdminExportView.as_view()),
    path("admin/operations/", views.AdminOperationsView.as_view()),
    path("admin/account/", views.AdminAccountView.as_view()),
]
