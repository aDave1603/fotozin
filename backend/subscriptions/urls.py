from django.urls import path

from subscriptions.views import (
    RazorpayWebhookView,
    StudioBillingView,
    StudioCancelSubscriptionView,
    StudioPaymentListView,
    StudioPlanChangeView,
    StudioTrialView,
    SubscriptionPlanDetailView,
    SubscriptionPlanListCreateView,
    SuperAdminBillingOverviewView,
    SuperAdminExtendSubscriptionView,
    SuperAdminPaymentListView,
    SuperAdminSubscriptionListView,
    VerifyStudioPaymentView,
)

app_name = "subscriptions"

urlpatterns = [
    path("plans/", SubscriptionPlanListCreateView.as_view(), name="plan-list"),
    path("plans/<uuid:plan_id>/", SubscriptionPlanDetailView.as_view(), name="plan-detail"),
    path("studio/", StudioBillingView.as_view(), name="studio-billing"),
    path("studio/change-plan/", StudioPlanChangeView.as_view(), name="studio-plan-change"),
    path("studio/trial/", StudioTrialView.as_view(), name="studio-trial"),
    path("studio/cancel/", StudioCancelSubscriptionView.as_view(), name="studio-cancel"),
    path("studio/payments/", StudioPaymentListView.as_view(), name="studio-payments"),
    path("studio/verify-payment/", VerifyStudioPaymentView.as_view(), name="verify-payment"),
    path("admin/overview/", SuperAdminBillingOverviewView.as_view(), name="admin-overview"),
    path("admin/subscriptions/", SuperAdminSubscriptionListView.as_view(), name="admin-subscriptions"),
    path("admin/payments/", SuperAdminPaymentListView.as_view(), name="admin-payments"),
    path(
        "admin/subscriptions/<uuid:subscription_id>/extend/",
        SuperAdminExtendSubscriptionView.as_view(),
        name="admin-extend-subscription",
    ),
    path("razorpay/webhook/", RazorpayWebhookView.as_view(), name="razorpay-webhook"),
]
