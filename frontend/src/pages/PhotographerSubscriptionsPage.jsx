import { useCallback, useEffect, useState } from "react";
import { AlertCircle, BadgeCheck, CreditCard, RefreshCw } from "lucide-react";
import DashboardLayout from "../components/DashboardLayout";
import apiClient from "../api/client";

const formatLimit = (value, unit = "") =>
  value == null ? "Unlimited" : `${value.toLocaleString()}${unit ? ` ${unit}` : ""}`;

const formatStorage = (bytes) =>
  bytes == null ? "Unlimited" : `${(bytes / 1024 ** 3).toFixed(2)} GB`;

function loadRazorpayCheckout() {
  if (window.Razorpay) return Promise.resolve(true);
  return new Promise((resolve) => {
    const script = document.createElement("script");
    script.src = "https://checkout.razorpay.com/v1/checkout.js";
    script.onload = () => resolve(true);
    script.onerror = () => resolve(false);
    document.body.appendChild(script);
  });
}

export default function PhotographerSubscriptionsPage() {
  const [billing, setBilling] = useState(null);
  const [studios, setStudios] = useState([]);
  const [studioId, setStudioId] = useState("");
  const [plans, setPlans] = useState([]);
  const [payments, setPayments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const studioParams = studioId ? { params: { studio_id: studioId } } : undefined;
      const [studioResponse, billingResponse, plansResponse, paymentsResponse] = await Promise.all([
        apiClient.get("/api/studios/"),
        apiClient.get("/api/subscriptions/studio/", studioParams),
        apiClient.get("/api/subscriptions/plans/"),
        apiClient.get("/api/subscriptions/studio/payments/", studioParams),
      ]);
      setStudios(studioResponse.data);
      setBilling(billingResponse.data);
      if (!studioId && billingResponse.data.studio?.id) {
        setStudioId(billingResponse.data.studio.id);
      }
      setPlans(plansResponse.data);
      setPayments(paymentsResponse.data);
    } catch (requestError) {
      setError(
        requestError.response?.data?.detail ||
          "Unable to load subscription details. Confirm your studio membership and try again.",
      );
    } finally {
      setLoading(false);
    }
  }, [studioId]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const beginPlanChange = async (plan) => {
    if (!window.confirm(`Change to ${plan.name}? Plan changes take effect immediately without proration or a refund.`)) {
      return;
    }
    setBusy(plan.id);
    setError("");
    setFeedback("");
    try {
      const { data } = await apiClient.post("/api/subscriptions/studio/change-plan/", {
        plan_id: plan.id,
        ...(studioId ? { studio_id: studioId } : {}),
      });
      if (!data.payment_required) {
        setFeedback(`Your studio is now on the ${plan.name} plan.`);
        await refresh();
        return;
      }

      const checkoutLoaded = await loadRazorpayCheckout();
      if (!checkoutLoaded) {
        throw new Error("Razorpay Checkout could not be loaded. No payment was confirmed.");
      }
      const checkout = new window.Razorpay({
        key: data.order.key_id,
        order_id: data.order.id,
        amount: data.order.amount,
        currency: data.order.currency,
        name: "FotoZin",
        description: `${plan.name} subscription for ${billing.studio.name}`,
        handler: async (result) => {
          setBusy(plan.id);
          try {
            await apiClient.post("/api/subscriptions/studio/verify-payment/", {
              payment_id: data.payment.id,
              ...(studioId ? { studio_id: studioId } : {}),
              razorpay_order_id: result.razorpay_order_id,
              razorpay_payment_id: result.razorpay_payment_id,
              razorpay_signature: result.razorpay_signature,
            });
            setFeedback("Payment was verified by FotoZin and the subscription is active.");
            await refresh();
          } catch (verificationError) {
            setError(
              verificationError.response?.data?.detail ||
                "The payment has not been verified yet. Check payment history before retrying.",
            );
          } finally {
            setBusy("");
          }
        },
        modal: {
          ondismiss: () => setBusy(""),
        },
        theme: { color: "#4f46e5" },
      });
      checkout.open();
    } catch (requestError) {
      setError(
        requestError.response?.data?.detail ||
          requestError.message ||
          "Unable to start checkout. No subscription was activated.",
      );
      setBusy("");
    }
  };

  const startTrial = async (plan) => {
    if (!window.confirm(`Start the ${plan.trial_days}-day ${plan.name} trial now?`)) return;
    setBusy(plan.id);
    setError("");
    try {
      await apiClient.post("/api/subscriptions/studio/trial/", {
        plan_id: plan.id,
        ...(studioId ? { studio_id: studioId } : {}),
      });
      setFeedback(`${plan.name} trial started.`);
      await refresh();
    } catch (requestError) {
      setError(requestError.response?.data?.detail || "Unable to start this trial.");
    } finally {
      setBusy("");
    }
  };

  const cancelSubscription = async () => {
    const policy = billing?.cancellation_policy;
    const when = policy === "end_of_term" ? "at the end of the billing term" : "immediately";
    if (!window.confirm(`Cancel this subscription ${when}? Existing events and media will not be deleted.`)) {
      return;
    }
    const reason = window.prompt("Please enter a cancellation reason (at least 5 characters):");
    if (!reason) return;
    setBusy("cancel");
    setError("");
    try {
      await apiClient.post("/api/subscriptions/studio/cancel/", {
        reason,
        ...(studioId ? { studio_id: studioId } : {}),
      });
      setFeedback(
        policy === "end_of_term"
          ? "Auto-renewal is disabled. Your current plan remains available until its expiry date."
          : "Subscription cancelled. Existing events and media remain unchanged.",
      );
      await refresh();
    } catch (requestError) {
      setError(requestError.response?.data?.detail || "Unable to cancel the subscription.");
    } finally {
      setBusy("");
    }
  };

  const subscription = billing?.subscription;
  const usage = billing?.usage;
  const currentPlanId = subscription?.plan?.id;
  const currentSubscriptionActive = ["active", "trialing", "past_due"].includes(
    subscription?.status,
  );
  const usageCards = usage
    ? [
      [
        "Events",
        usage.active_events,
        usage.limits.max_events,
        "events",
        usage.remaining.events,
      ],
      ["Total events created", usage.events_created, "—", "events"],
        [
          "Stored media",
          formatStorage(usage.storage_used_bytes),
          formatStorage(usage.limits.storage_limit_bytes),
          "",
        formatStorage(usage.remaining.storage_bytes),
        ],
      [
        "Photos",
        usage.photos_uploaded,
        usage.limits.max_photos,
        "photos",
        usage.remaining.photos,
      ],
      ["Videos", usage.videos_uploaded, "—", "videos"],
        [
          "AI photos metered",
          usage.ai_photos_processed,
          usage.limits.ai_face_processing_limit ?? "Not configured",
          "images",
          usage.limits.ai_face_processing_limit == null
            ? undefined
            : usage.remaining.ai_photos,
        ],
        ["AI faces processed", usage.ai_faces_processed, "—", "faces"],
        [
          "Active photographers",
          usage.active_photographers,
          usage.limits.max_photographers,
          "photographers",
        usage.remaining.photographers,
        ],
      ]
    : [];

  return (
    <DashboardLayout
      title="Subscription & Usage"
      subtitle={billing?.studio?.name || "Manage your studio plan"}
      navItems={[
        { label: "Studio Profile", icon: CreditCard, to: "/photographer" },
        { label: "Events", icon: CreditCard, to: "/photographer/events" },
        { label: "Subscription", icon: BadgeCheck, active: true, to: "/photographer/subscription" },
      ]}
    >
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-400">
          Usage is measured from active studio records and stored media file sizes.
        </p>
        <div className="flex items-center gap-2">
          {studios.length > 1 && (
            <select
              value={studioId || billing?.studio?.id || ""}
              onChange={(event) => setStudioId(event.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              aria-label="Select studio"
            >
              {studios.map((studio) => <option key={studio.id} value={studio.id}>{studio.name}</option>)}
            </select>
          )}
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
      </div>

      {error && (
        <div role="alert" className="mb-5 flex gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
          <AlertCircle className="h-5 w-5 shrink-0" />
          {error}
        </div>
      )}
      {feedback && (
        <div role="status" className="mb-5 rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-4 text-sm text-emerald-200">
          {feedback}
        </div>
      )}
      {!billing?.can_manage && billing && (
        <p className="mb-5 rounded-lg border border-amber-500/30 bg-amber-500/10 p-4 text-sm text-amber-200">
          You can view this studio’s billing, but only its owner or manager can change plans or cancel.
        </p>
      )}

      {loading && !billing ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-6 text-slate-300">Loading billing details…</div>
      ) : (
        <>
          <section className="grid gap-5 lg:grid-cols-[1fr_2fr]">
            <div className="rounded-xl border border-indigo-500/30 bg-indigo-500/10 p-5">
              <p className="text-sm text-indigo-200">Current plan</p>
              <h2 className="mt-2 text-2xl font-bold text-white">
                {subscription?.plan?.name || "No plan"}
              </h2>
              <p className="mt-2 text-sm capitalize text-slate-300">
                {subscription?.status || "unavailable"} · {subscription?.billing_cycle || "—"}
              </p>
              <p className="mt-1 text-xs text-slate-400">
                {subscription?.end_date
                  ? `Renewal / expiry: ${new Date(subscription.end_date).toLocaleDateString()}`
                  : "No expiry date"}
              </p>
              <p className="mt-1 text-xs text-slate-400">
                Auto-renew: {subscription?.auto_renew ? "On" : "Off"}
                {subscription?.cancellation_date ? " · Cancellation requested" : ""}
              </p>
              {billing?.can_manage && subscription && ["active", "trialing", "past_due"].includes(subscription.status) && !subscription.cancellation_date && (
                <button
                  type="button"
                  onClick={cancelSubscription}
                  disabled={Boolean(busy)}
                  className="mt-5 rounded-lg border border-rose-500/40 px-3 py-2 text-sm text-rose-200 hover:bg-rose-500/10 disabled:opacity-50"
                >
                  {busy === "cancel" ? "Cancelling…" : "Cancel subscription"}
                </button>
              )}
            </div>

            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {usageCards.map(([label, used, limit, unit, remaining]) => (
                <div key={label} className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                  <p className="text-sm text-slate-400">{label}</p>
                  <p className="mt-3 text-xl font-semibold text-white">
                    {typeof used === "number" ? formatLimit(used, unit) : used}
                  </p>
                  <p className="mt-1 text-xs text-slate-500">
                    of {typeof limit === "number" ? formatLimit(limit, unit) : limit}
                  </p>
                  {remaining !== undefined && (
                    <p className="mt-2 text-xs text-indigo-300">
                      {typeof remaining === "number"
                        ? formatLimit(remaining, unit)
                        : remaining}{" "}
                      remaining
                    </p>
                  )}
                </div>
              ))}
            </div>
          </section>

          <section className="mt-8">
            <div className="mb-4">
              <h2 className="text-lg font-semibold text-white">Available plans</h2>
              <p className="mt-1 text-sm text-slate-400">
                Changes take effect immediately. This deployment does not calculate proration or issue refunds.
              </p>
              {!billing?.payment_gateway_configured && (
                <p className="mt-2 text-sm text-amber-300">
                  Paid checkout is unavailable until Razorpay test credentials and webhook secret are configured.
                </p>
              )}
            </div>
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {plans.map((plan) => (
                <article key={plan.id} className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h3 className="text-lg font-semibold text-white">{plan.name}</h3>
                      <p className="mt-1 text-sm text-slate-400">{plan.description}</p>
                    </div>
                    {currentPlanId === plan.id && <span className="rounded-full bg-emerald-500/15 px-2 py-1 text-xs text-emerald-300">Current</span>}
                  </div>
                  <p className="mt-4 text-2xl font-bold text-white">
                    {plan.currency} {Number(plan.price).toLocaleString()}
                    <span className="ml-1 text-sm font-normal text-slate-400">/ {plan.billing_cycle}</span>
                  </p>
                  <ul className="mt-4 space-y-2 text-sm text-slate-300">
                    <li>{formatLimit(plan.max_events, "events")}</li>
                    <li>{formatLimit(plan.storage_limit_gb, "GB")} storage</li>
                    <li>{formatLimit(plan.max_photos, "photos")}</li>
                    <li>
                      {plan.ai_face_processing_limit == null
                        ? "AI photo limit not configured"
                        : formatLimit(
                            plan.ai_face_processing_limit,
                            "AI photos per subscription",
                          )}
                    </li>
                    <li>{formatLimit(plan.max_photographers, "photographers")}</li>
                  </ul>
                  {billing?.can_manage && plan.trial_days > 0 && subscription?.status !== "trialing" && (
                    <button
                      type="button"
                      onClick={() => startTrial(plan)}
                      disabled={Boolean(busy)}
                      className="mt-5 mr-2 rounded-lg border border-indigo-500/50 px-3 py-2 text-sm text-indigo-200 hover:bg-indigo-500/10 disabled:opacity-50"
                    >
                      Start {plan.trial_days}-day trial
                    </button>
                  )}
                  {billing?.can_manage && (
                    (currentPlanId !== plan.id ||
                      Number(plan.price) > 0 ||
                      !currentSubscriptionActive) && (
                    <button
                      type="button"
                      onClick={() => beginPlanChange(plan)}
                      disabled={Boolean(busy)}
                      className="mt-5 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
                    >
                      {busy === plan.id
                        ? "Processing…"
                        : currentPlanId === plan.id
                          ? "Renew plan"
                          : Number(plan.price) > 0
                            ? "Upgrade / downgrade"
                            : "Select plan"}
                    </button>
                  ))}
                </article>
              ))}
            </div>
          </section>

          <section className="mt-8 overflow-hidden rounded-xl border border-slate-800 bg-slate-900/70">
            <div className="border-b border-slate-800 px-5 py-4">
              <h2 className="font-semibold text-white">Payment history</h2>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-left text-sm">
                <thead className="bg-slate-950/60 text-xs uppercase text-slate-400">
                  <tr><th className="px-5 py-3">Date</th><th className="px-5 py-3">Plan</th><th className="px-5 py-3">Amount</th><th className="px-5 py-3">Status</th><th className="px-5 py-3">Payment ID</th></tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {payments.map((payment) => (
                    <tr key={payment.id}>
                      <td className="px-5 py-3 text-slate-300">{new Date(payment.created_at).toLocaleDateString()}</td>
                      <td className="px-5 py-3 text-slate-300">{payment.plan_name || "—"}</td>
                      <td className="px-5 py-3 text-slate-300">{payment.currency} {Number(payment.amount).toLocaleString()}</td>
                      <td className="px-5 py-3 capitalize text-slate-300">{payment.status}</td>
                      <td className="px-5 py-3 font-mono text-xs text-slate-500">{payment.gateway_payment_id || payment.gateway_order_id || "—"}</td>
                    </tr>
                  ))}
                  {!payments.length && <tr><td className="px-5 py-5 text-slate-500" colSpan="5">No payments recorded for this studio.</td></tr>}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </DashboardLayout>
  );
}
