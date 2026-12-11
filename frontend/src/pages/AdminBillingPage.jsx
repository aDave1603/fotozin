import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertCircle,
  Building2,
  Clock3,
  CreditCard,
  Layers,
  RefreshCw,
  Users,
} from "lucide-react";
import DashboardLayout from "../components/DashboardLayout";
import apiClient from "../api/client";

const EMPTY_PLAN = {
  name: "",
  slug: "",
  description: "",
  price: "0",
  currency: "INR",
  billing_cycle: "monthly",
  max_events: "",
  storage_limit_gb: "",
  max_photos: "",
  ai_face_processing_limit: "0",
  max_photographers: "",
  trial_days: "0",
  features: "{}",
  is_active: true,
};

const numericPlanFields = [
  "max_events",
  "storage_limit_gb",
  "max_photos",
  "ai_face_processing_limit",
  "max_photographers",
  "trial_days",
];

const toPlanPayload = (form) => {
  const parsedFeatures = JSON.parse(form.features || "{}");
  return {
    ...form,
    price: Number(form.price),
    ...Object.fromEntries(
      numericPlanFields.map((key) => [
        key,
        key === "ai_face_processing_limit"
          ? Number(form[key] || 0)
          : form[key] === ""
            ? null
            : Number(form[key]),
      ]),
    ),
    features: parsedFeatures,
  };
};

export default function AdminBillingPage() {
  const [overview, setOverview] = useState(null);
  const [plans, setPlans] = useState([]);
  const [subscriptions, setSubscriptions] = useState([]);
  const [payments, setPayments] = useState([]);
  const [planForm, setPlanForm] = useState(EMPTY_PLAN);
  const [editingPlan, setEditingPlan] = useState("");
  const [filterStatus, setFilterStatus] = useState("");
  const [filterPlan, setFilterPlan] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const query = new URLSearchParams();
      if (filterStatus) query.set("status", filterStatus);
      if (filterPlan) query.set("plan", filterPlan);
      const [overviewResponse, planResponse, subscriptionResponse, paymentResponse] =
        await Promise.all([
          apiClient.get("/api/subscriptions/admin/overview/"),
          apiClient.get("/api/subscriptions/plans/"),
          apiClient.get(`/api/subscriptions/admin/subscriptions/?${query.toString()}`),
          apiClient.get("/api/subscriptions/admin/payments/"),
        ]);
      setOverview(overviewResponse.data);
      setPlans(planResponse.data);
      setSubscriptions(subscriptionResponse.data);
      setPayments(paymentResponse.data);
    } catch (requestError) {
      setError(
        requestError.response?.data?.detail ||
          "Unable to load billing administration. Super Admin access is required.",
      );
    } finally {
      setLoading(false);
    }
  }, [filterStatus, filterPlan]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const editPlan = (plan) => {
    setEditingPlan(plan.id);
    setPlanForm({
      ...EMPTY_PLAN,
      ...plan,
      price: String(plan.price),
      max_events: plan.max_events ?? "",
      storage_limit_gb: plan.storage_limit_gb ?? "",
      max_photos: plan.max_photos ?? "",
      ai_face_processing_limit: String(plan.ai_face_processing_limit ?? 0),
      max_photographers: plan.max_photographers ?? "",
      trial_days: String(plan.trial_days),
      features: JSON.stringify(plan.features || {}, null, 2),
    });
  };

  const savePlan = async (event) => {
    event.preventDefault();
    setSaving(true);
    setError("");
    setFeedback("");
    try {
      const payload = toPlanPayload(planForm);
      if (editingPlan) {
        await apiClient.patch(`/api/subscriptions/plans/${editingPlan}/`, payload);
        setFeedback("Plan updated.");
      } else {
        await apiClient.post("/api/subscriptions/plans/", payload);
        setFeedback("Plan created.");
      }
      setEditingPlan("");
      setPlanForm(EMPTY_PLAN);
      await refresh();
    } catch (requestError) {
      setError(
        requestError.response?.data?.detail ||
          requestError.message ||
          "Plan could not be saved. Check fields and valid JSON features.",
      );
    } finally {
      setSaving(false);
    }
  };

  const deactivatePlan = async (plan) => {
    if (!window.confirm(`Deactivate ${plan.name}? Existing subscription history will be retained.`)) return;
    setError("");
    try {
      await apiClient.delete(`/api/subscriptions/plans/${plan.id}/`);
      setFeedback(`${plan.name} was deactivated.`);
      await refresh();
    } catch (requestError) {
      setError(requestError.response?.data?.detail || "Unable to deactivate this plan.");
    }
  };

  const extendSubscription = async (subscription) => {
    const rawDays = window.prompt(`How many days should be added to ${subscription.studio_name}?`);
    if (!rawDays) return;
    const reason = window.prompt("Enter the audit reason for this manual extension:");
    if (!reason) return;
    setError("");
    try {
      await apiClient.post(
        `/api/subscriptions/admin/subscriptions/${subscription.id}/extend/`,
        { days: Number(rawDays), reason },
      );
      setFeedback(`Subscription for ${subscription.studio_name} extended.`);
      await refresh();
    } catch (requestError) {
      setError(requestError.response?.data?.detail || "Unable to extend the subscription.");
    }
  };

  const statCards = overview
    ? [
        ["Studios", overview.total_studios],
        ["Active", overview.active_subscriptions],
        ["Trials", overview.trial_subscriptions],
        ["Expired", overview.expired_subscriptions],
        ["Cancelled", overview.cancelled_subscriptions],
        ["Past due", overview.past_due_subscriptions],
        [
          "Successful payments",
          `${overview.successful_payments.count} · INR ${Number(overview.successful_payments.total || 0).toLocaleString()}`,
        ],
        ["Failed payments", overview.failed_payments],
      ]
    : [];

  return (
    <DashboardLayout
      title="Plans & Billing"
      subtitle="Super Admin subscription control plane"
      navItems={[
        { label: "Overview", icon: Activity, to: "/admin#overview" },
        { label: "Studios", icon: Building2, to: "/admin#studios" },
        { label: "Photographers", icon: Users, to: "/admin#photographers" },
        { label: "Plans & Billing", icon: CreditCard, active: true, to: "/admin/subscriptions" },
        { label: "Storage & Events", icon: Layers, to: "/admin#storage-events" },
        { label: "Activity", icon: Clock3, to: "/admin#activity" },
      ]}
    >
      <div className="mb-5 flex items-center justify-between gap-3">
        <p className="text-sm text-slate-400">Payment state is gateway-verified and cannot be manually edited.</p>
        <button
          type="button"
          onClick={refresh}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-800 disabled:opacity-50"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>
      {error && (
        <div role="alert" className="mb-5 flex gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
          <AlertCircle className="h-5 w-5 shrink-0" />
          {error}
        </div>
      )}
      {feedback && <div role="status" className="mb-5 rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-4 text-sm text-emerald-200">{feedback}</div>}

      <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {statCards.map(([label, value]) => (
          <div key={label} className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <p className="text-sm text-slate-400">{label}</p>
            <p className="mt-2 text-xl font-bold text-white">{value ?? "—"}</p>
          </div>
        ))}
      </section>

      <section className="mt-8 grid gap-6 xl:grid-cols-[minmax(0,1.3fr)_minmax(360px,0.7fr)]">
        <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/70">
          <div className="border-b border-slate-800 px-5 py-4">
            <h2 className="font-semibold text-white">Subscription plans</h2>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead className="bg-slate-950/60 text-xs uppercase text-slate-400">
                <tr><th className="px-4 py-3">Plan</th><th className="px-4 py-3">Price</th><th className="px-4 py-3">Limits</th><th className="px-4 py-3">Studios</th><th className="px-4 py-3">Status</th><th className="px-4 py-3">Actions</th></tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {plans.map((plan) => (
                  <tr key={plan.id}>
                    <td className="px-4 py-3"><p className="font-medium text-white">{plan.name}</p><p className="text-xs text-slate-500">{plan.slug} · {plan.billing_cycle}</p></td>
                    <td className="px-4 py-3 text-slate-300">{plan.currency} {Number(plan.price).toLocaleString()}</td>
                    <td className="px-4 py-3 text-xs text-slate-400">
                      {plan.max_events ?? "∞"} events · {plan.storage_limit_gb ?? "∞"} GB ·{" "}
                      {plan.max_photos ?? "∞"} photos · {plan.max_photographers ?? "∞"} photographers ·{" "}
                      {plan.ai_face_processing_limit ?? "Not configured"} AI photos / {plan.billing_cycle}
                    </td>
                    <td className="px-4 py-3 text-slate-300">{plan.subscribed_studios ?? 0}</td>
                    <td className="px-4 py-3"><span className={plan.is_active ? "text-emerald-300" : "text-slate-500"}>{plan.is_active ? "Active" : "Inactive"}</span></td>
                    <td className="px-4 py-3">
                      <button type="button" onClick={() => editPlan(plan)} className="mr-3 text-indigo-300 hover:text-indigo-200">Edit</button>
                      {plan.is_active && <button type="button" onClick={() => deactivatePlan(plan)} className="text-rose-300 hover:text-rose-200">Deactivate</button>}
                    </td>
                  </tr>
                ))}
                {!plans.length && <tr><td className="px-4 py-5 text-slate-500" colSpan="6">No subscription plans configured.</td></tr>}
              </tbody>
            </table>
          </div>
        </div>

        <form onSubmit={savePlan} className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between">
            <h2 className="font-semibold text-white">{editingPlan ? "Edit plan" : "Create plan"}</h2>
            {editingPlan && <button type="button" onClick={() => { setEditingPlan(""); setPlanForm(EMPTY_PLAN); }} className="text-xs text-slate-400 hover:text-white">Cancel edit</button>}
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="text-xs text-slate-400">Name<input required value={planForm.name} onChange={(e) => setPlanForm({ ...planForm, name: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" /></label>
            <label className="text-xs text-slate-400">Slug<input required value={planForm.slug} onChange={(e) => setPlanForm({ ...planForm, slug: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" /></label>
            <label className="text-xs text-slate-400">Price (INR)<input required type="number" min="0" step="0.01" value={planForm.price} onChange={(e) => setPlanForm({ ...planForm, price: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" /></label>
            <label className="text-xs text-slate-400">Billing cycle<select value={planForm.billing_cycle} onChange={(e) => setPlanForm({ ...planForm, billing_cycle: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"><option value="monthly">Monthly</option><option value="yearly">Yearly</option></select></label>
            {numericPlanFields.map((field) => (
              <label key={field} className="text-xs text-slate-400">
                {field === "ai_face_processing_limit"
                  ? "AI photo-processing limit (photos per subscription)"
                  : field.replaceAll("_", " ")}
                <input
                  type="number"
                  min="0"
                  required={field === "ai_face_processing_limit"}
                  value={planForm[field]}
                  onChange={(e) =>
                    setPlanForm({ ...planForm, [field]: e.target.value })
                  }
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  placeholder={
                    field === "ai_face_processing_limit"
                      ? "0 disables processing"
                      : "Unlimited"
                  }
                />
                {field === "ai_face_processing_limit" && (
                  <span className="mt-1 block text-[11px] text-slate-500">
                    A finite limit is required; 0 disables face processing.
                  </span>
                )}
              </label>
            ))}
          </div>
          <label className="block text-xs text-slate-400">Description<textarea rows="2" value={planForm.description} onChange={(e) => setPlanForm({ ...planForm, description: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" /></label>
          <label className="block text-xs text-slate-400">Features (JSON)<textarea rows="3" value={planForm.features} onChange={(e) => setPlanForm({ ...planForm, features: e.target.value })} className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-white" /></label>
          <label className="flex items-center gap-2 text-sm text-slate-300"><input type="checkbox" checked={planForm.is_active} onChange={(e) => setPlanForm({ ...planForm, is_active: e.target.checked })} /> Active plan</label>
          <button type="submit" disabled={saving} className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-50">{saving ? "Saving…" : editingPlan ? "Save changes" : "Create plan"}</button>
        </form>
      </section>

      <section className="mt-8 overflow-hidden rounded-xl border border-slate-800 bg-slate-900/70">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 px-5 py-4">
          <h2 className="font-semibold text-white">Studio subscriptions & usage</h2>
          <div className="flex gap-2">
            <select value={filterPlan} onChange={(e) => setFilterPlan(e.target.value)} className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white">
              <option value="">All plans</option>
              {plans.map((plan) => <option key={plan.id} value={plan.id}>{plan.name}</option>)}
            </select>
            <select value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)} className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white">
              <option value="">All statuses</option>
              {["trialing", "active", "past_due", "cancelled", "expired"].map((item) => <option key={item} value={item}>{item}</option>)}
            </select>
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[920px] text-left text-sm">
            <thead className="bg-slate-950/60 text-xs uppercase text-slate-400">
              <tr><th className="px-4 py-3">Studio</th><th className="px-4 py-3">Plan</th><th className="px-4 py-3">Status</th><th className="px-4 py-3">End date</th><th className="px-4 py-3">Events</th><th className="px-4 py-3">Storage</th><th className="px-4 py-3">Photos / AI</th><th className="px-4 py-3">Action</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {subscriptions.map((subscription) => (
                <tr key={subscription.id}>
                  <td className="px-4 py-3 text-white">{subscription.studio_name}</td>
                  <td className="px-4 py-3 text-slate-300">{subscription.plan.name}</td>
                  <td className="px-4 py-3 capitalize text-slate-300">{subscription.status}</td>
                  <td className="px-4 py-3 text-slate-400">{subscription.end_date ? new Date(subscription.end_date).toLocaleDateString() : "—"}</td>
                  <td className="px-4 py-3 text-slate-300">{subscription.usage.events_created} / {subscription.usage.limits.max_events ?? "∞"}</td>
                  <td className="px-4 py-3 text-slate-300">{(subscription.usage.storage_used_bytes / 1024 ** 3).toFixed(2)} / {subscription.usage.limits.storage_limit_bytes == null ? "∞" : `${(subscription.usage.limits.storage_limit_bytes / 1024 ** 3).toFixed(2)} GB`}</td>
                  <td className="px-4 py-3 text-slate-300">
                    <p>
                      {subscription.usage.ai_photos_processed} /{" "}
                      {subscription.usage.limits.ai_face_processing_limit ?? "Not configured"}{" "}
                      AI photos metered
                    </p>
                    <p className="text-xs text-slate-500">
                      {subscription.usage.photos_uploaded} photos uploaded
                    </p>
                  </td>
                  <td className="px-4 py-3"><button type="button" onClick={() => extendSubscription(subscription)} className="text-indigo-300 hover:text-indigo-200">Extend</button></td>
                </tr>
              ))}
              {!subscriptions.length && <tr><td className="px-4 py-5 text-slate-500" colSpan="8">No subscriptions match these filters.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>

      <section className="mt-8 overflow-hidden rounded-xl border border-slate-800 bg-slate-900/70">
        <div className="border-b border-slate-800 px-5 py-4"><h2 className="font-semibold text-white">Payment history</h2></div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[760px] text-left text-sm">
            <thead className="bg-slate-950/60 text-xs uppercase text-slate-400"><tr><th className="px-4 py-3">Studio</th><th className="px-4 py-3">Plan</th><th className="px-4 py-3">Amount</th><th className="px-4 py-3">Status</th><th className="px-4 py-3">Gateway IDs</th><th className="px-4 py-3">Date</th></tr></thead>
            <tbody className="divide-y divide-slate-800">
              {payments.map((payment) => (
                <tr key={payment.id}>
                  <td className="px-4 py-3 text-white">{payment.studio_name}</td>
                  <td className="px-4 py-3 text-slate-300">{payment.plan_name || "—"}</td>
                  <td className="px-4 py-3 text-slate-300">{payment.currency} {Number(payment.amount).toLocaleString()}</td>
                  <td className="px-4 py-3 capitalize text-slate-300">{payment.status}</td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-500">{payment.gateway_order_id || "—"}<br />{payment.gateway_payment_id || ""}</td>
                  <td className="px-4 py-3 text-slate-400">{new Date(payment.created_at).toLocaleDateString()}</td>
                </tr>
              ))}
              {!payments.length && <tr><td className="px-4 py-5 text-slate-500" colSpan="6">No payment attempts recorded.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>
    </DashboardLayout>
  );
}
