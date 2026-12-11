import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Building2,
  Clock3,
  CreditCard,
  Layers,
  RefreshCw,
  Search,
  Users,
} from "lucide-react";
import { useLocation } from "react-router-dom";
import apiClient from "../api/client";
import DashboardLayout from "../components/DashboardLayout";
import {
  BarChart,
  DistributionChart,
  MetricCard,
  formatBytes,
} from "../components/AnalyticsCharts";

function getErrorMessage(error) {
  return error.response?.data?.detail || "Analytics could not be loaded.";
}

export default function AdminDashboard() {
  const location = useLocation();
  const [activeSection, setActiveSection] = useState("overview");
  const [overview, setOverview] = useState(null);
  const [analytics, setAnalytics] = useState(null);
  const [studios, setStudios] = useState(null);
  const [photographers, setPhotographers] = useState(null);
  const [activity, setActivity] = useState(null);
  const [range, setRange] = useState("365d");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [planFilter, setPlanFilter] = useState("");
  const [photographerSearch, setPhotographerSearch] = useState("");
  const [photographerStatus, setPhotographerStatus] = useState("");
  const [photographerPage, setPhotographerPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = { range };
      const studioParams = {
        search,
        status: statusFilter,
        plan: planFilter,
      };
      const photographerParams = {
        search: photographerSearch,
        status: photographerStatus,
        page: photographerPage,
      };
      const [
        overviewResponse,
        analyticsResponse,
        studiosResponse,
        photographersResponse,
        activityResponse,
      ] = await Promise.all([
        apiClient.get("/api/analytics/admin/overview/"),
        apiClient.get("/api/analytics/admin/registration-revenue/", { params }),
        apiClient.get("/api/analytics/admin/studios/", { params: studioParams }),
        apiClient.get("/api/analytics/admin/photographers/", {
          params: photographerParams,
        }),
        apiClient.get("/api/analytics/activity/?page=1"),
      ]);
      setOverview(overviewResponse.data);
      setAnalytics(analyticsResponse.data);
      setStudios(studiosResponse.data);
      setPhotographers(photographersResponse.data);
      setActivity(activityResponse.data);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setLoading(false);
    }
  }, [
    range,
    search,
    statusFilter,
    planFilter,
    photographerSearch,
    photographerStatus,
    photographerPage,
  ]);

  useEffect(() => {
    const timer = window.setTimeout(
      load,
      search || photographerSearch ? 300 : 0
    );
    return () => window.clearTimeout(timer);
  }, [load, search, photographerSearch]);

  useEffect(() => {
    const section = location.hash.slice(1);
    if (
      ["overview", "studios", "photographers", "storage-events", "activity"].includes(
        section
      )
    ) {
      setActiveSection(section);
    }
  }, [location.hash]);

  async function toggleStudio(studio) {
    if (!window.confirm(`${studio.is_active ? "Deactivate" : "Activate"} ${studio.name}?`)) return;
    try {
      await apiClient.patch(`/api/analytics/admin/studios/${studio.id}/`, {
        is_active: !studio.is_active,
      });
      await load();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    }
  }

  const platform = overview?.platform;
  const subscriptions = overview?.subscriptions;
  const payments = overview?.payments;

  return (
    <DashboardLayout
      title={{
        overview: "Admin Overview",
        studios: "Studio Management",
        photographers: "Photographers",
        "storage-events": "Storage & Events",
        activity: "Recent Platform Activity",
      }[activeSection]}
      subtitle="Platform-wide analytics and studio management"
      navItems={[
        {
          label: "Overview",
          icon: Activity,
          active: activeSection === "overview",
          onClick: () => setActiveSection("overview"),
        },
        {
          label: "Studios",
          icon: Building2,
          active: activeSection === "studios",
          onClick: () => setActiveSection("studios"),
        },
        {
          label: "Photographers",
          icon: Users,
          active: activeSection === "photographers",
          onClick: () => setActiveSection("photographers"),
        },
        { label: "Plans & Billing", icon: CreditCard, to: "/admin/subscriptions" },
        {
          label: "Storage & Events",
          icon: Layers,
          active: activeSection === "storage-events",
          onClick: () => setActiveSection("storage-events"),
        },
        {
          label: "Activity",
          icon: Clock3,
          active: activeSection === "activity",
          onClick: () => setActiveSection("activity"),
        },
      ]}
    >
      {["overview", "photographers", "storage-events"].includes(activeSection) && (
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-sm text-slate-300">Real platform aggregates</p>
          <p className="mt-1 text-xs text-slate-500">Charts update by the selected date range.</p>
        </div>
        <div className="flex items-center gap-2">
          <select value={range} onChange={(event) => setRange(event.target.value)} className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white">
            <option value="7d">Last 7 days</option>
            <option value="30d">Last 30 days</option>
            <option value="90d">Last 3 months</option>
            <option value="180d">Last 6 months</option>
            <option value="365d">Last 12 months</option>
          </select>
          <button type="button" onClick={load} disabled={loading} className="inline-flex items-center gap-2 rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 disabled:opacity-50">
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
        </div>
      )}

      {error && <div role="alert" className="mb-5 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">{error}</div>}

      {loading && !overview ? (
        <div className="grid gap-4 md:grid-cols-4">{[1, 2, 3, 4].map((item) => <div key={item} className="h-28 animate-pulse rounded-2xl bg-slate-900" />)}</div>
      ) : (
        <>
          {activeSection === "overview" && (
            <>
            <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard label="Total studios" value={platform?.total_studios ?? 0} detail={`${platform?.active_studios ?? 0} active`} accent="emerald" />
              <MetricCard label="Photographers" value={platform?.total_photographers ?? 0} detail={`${platform?.active_photographers ?? 0} active`} accent="indigo" />
              <MetricCard label="Events" value={platform?.total_events ?? 0} detail={`${platform?.published_events ?? 0} published`} accent="amber" />
              <MetricCard label="Media" value={(platform?.total_photos ?? 0) + (platform?.total_videos ?? 0)} detail={`${platform?.total_photos ?? 0} photos · ${platform?.total_videos ?? 0} videos`} accent="rose" />
            </section>

            <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard label="Active subscriptions" value={subscriptions?.active ?? 0} detail={`${subscriptions?.trial ?? 0} trials`} accent="emerald" />
              <MetricCard label="Past due" value={subscriptions?.past_due ?? 0} detail={`${subscriptions?.expired ?? 0} expired`} accent="amber" />
              <MetricCard label="Collected revenue" value={`INR ${Number(payments?.collected_revenue || 0).toLocaleString()}`} detail={`${payments?.successful ?? 0} successful payments`} accent="emerald" />
              <MetricCard label="Storage used" value={formatBytes(platform?.total_storage_bytes)} detail={`${payments?.failed ?? 0} failed · ${payments?.refunded ?? 0} refunded`} accent="indigo" />
            </section>

          <section className="mt-6 grid gap-5 lg:grid-cols-2">
            <BarChart title="Monthly studio registrations" rows={analytics?.studio_registrations} />
            <BarChart title="Monthly events created" rows={analytics?.event_creations} />
            <BarChart title="Monthly verified revenue" rows={analytics?.monthly_revenue} valueKey="amount" valueFormatter={(value) => `INR ${Number(value).toLocaleString()}`} />
            <DistributionChart title="Subscription plan distribution" rows={subscriptions?.plan_distribution || []} labelKey="name" />
            <DistributionChart title="Subscription status distribution" rows={subscriptions?.status_distribution || []} labelKey="status" />
          </section>
            </>
          )}

          {activeSection === "studios" && (
          <section className="rounded-2xl border border-slate-800 bg-slate-900/70">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 px-5 py-4">
              <h2 className="font-semibold text-white">Studio management</h2>
              <div className="flex flex-wrap gap-2">
                <label className="relative">
                  <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
                  <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search studios" className="rounded-lg border border-slate-700 bg-slate-950 py-2 pl-9 pr-3 text-sm text-white" />
                </label>
                <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)} className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white">
                  <option value="">All statuses</option>
                  <option value="active">Active</option>
                  <option value="inactive">Inactive</option>
                </select>
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[900px] text-left text-sm">
                <thead className="bg-slate-950/60 text-xs uppercase text-slate-400">
                  <tr><th className="px-5 py-3">Studio</th><th className="px-5 py-3">Owner</th><th className="px-5 py-3">Team</th><th className="px-5 py-3">Events</th><th className="px-5 py-3">Storage</th><th className="px-5 py-3">Plan</th><th className="px-5 py-3">Status</th><th className="px-5 py-3">Action</th></tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {studios?.results?.map((studio) => (
                    <tr key={studio.id}>
                      <td className="px-5 py-3"><p className="font-medium text-white">{studio.name}</p><p className="text-xs text-slate-500">{new Date(studio.created_at).toLocaleDateString()}</p></td>
                      <td className="px-5 py-3 text-slate-300">{studio.owner}</td>
                      <td className="px-5 py-3 text-slate-300">{studio.photographer_count}</td>
                      <td className="px-5 py-3 text-slate-300">{studio.event_count}</td>
                      <td className="px-5 py-3 text-slate-300">{formatBytes(studio.storage_bytes)}</td>
                      <td className="px-5 py-3 text-slate-300">{studio.subscription_plan || "None"}</td>
                      <td className="px-5 py-3"><span className={studio.is_active ? "text-emerald-300" : "text-rose-300"}>{studio.is_active ? "Active" : "Inactive"}</span></td>
                      <td className="px-5 py-3"><button type="button" onClick={() => toggleStudio(studio)} className={studio.is_active ? "text-rose-300" : "text-emerald-300"}>{studio.is_active ? "Deactivate" : "Activate"}</button></td>
                    </tr>
                  ))}
                  {!studios?.results?.length && <tr><td colSpan="8" className="px-5 py-8 text-center text-slate-500">No studios match these filters.</td></tr>}
                </tbody>
              </table>
            </div>
          </section>
          )}

          {activeSection === "photographers" && (
            <section className="overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/70">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 px-5 py-4">
                <div>
                  <h2 className="font-semibold text-white">Photographers</h2>
                  <p className="mt-1 text-sm text-slate-400">
                    {photographers?.count ?? 0} photographer accounts
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <label className="relative">
                    <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
                    <input
                      value={photographerSearch}
                      onChange={(event) => {
                        setPhotographerSearch(event.target.value);
                        setPhotographerPage(1);
                      }}
                      placeholder="Search photographers or studios"
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 py-2 pl-9 pr-3 text-sm text-white sm:w-72"
                    />
                  </label>
                  <select
                    value={photographerStatus}
                    onChange={(event) => {
                      setPhotographerStatus(event.target.value);
                      setPhotographerPage(1);
                    }}
                    className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  >
                    <option value="">All statuses</option>
                    <option value="active">Active</option>
                    <option value="inactive">Inactive</option>
                  </select>
                </div>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[1100px] text-left text-sm">
                  <thead className="bg-slate-950/60 text-xs uppercase text-slate-400">
                    <tr>
                      <th className="px-5 py-3">Photographer</th>
                      <th className="px-5 py-3">Email</th>
                      <th className="px-5 py-3">Phone</th>
                      <th className="px-5 py-3">Studio memberships</th>
                      <th className="px-5 py-3">Account</th>
                      <th className="px-5 py-3">Verification</th>
                      <th className="px-5 py-3">Joined</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800">
                    {photographers?.results?.map((photographer) => (
                      <tr key={photographer.id} className="align-top">
                        <td className="px-5 py-3">
                          <p className="font-medium text-white">
                            {photographer.full_name || "Unnamed photographer"}
                          </p>
                          <p className="text-xs text-slate-500">
                            @{photographer.username}
                          </p>
                        </td>
                        <td className="px-5 py-3 text-slate-300">
                          {photographer.email}
                        </td>
                        <td className="px-5 py-3 text-slate-300">
                          {photographer.phone || "—"}
                        </td>
                        <td className="px-5 py-3">
                          {photographer.studios.length ? (
                            <div className="space-y-2">
                              {photographer.studios.map((studio) => (
                                <div key={studio.membership_id}>
                                  <p className="font-medium text-slate-200">
                                    {studio.name}
                                  </p>
                                  <p className="text-xs text-slate-500">
                                    {studio.role} ·{" "}
                                    {studio.membership_active
                                      ? "active member"
                                      : "inactive membership"}{" "}
                                    ·{" "}
                                    {studio.is_active
                                      ? "active studio"
                                      : "inactive studio"}
                                    {" · Joined "}
                                    {new Date(studio.joined_at).toLocaleDateString()}
                                  </p>
                                  {(studio.email ||
                                    studio.phone ||
                                    studio.city ||
                                    studio.country) && (
                                    <p className="mt-1 text-xs text-slate-400">
                                      {[studio.email, studio.phone]
                                        .filter(Boolean)
                                        .join(" · ")}
                                      {[studio.city, studio.country]
                                        .filter(Boolean)
                                        .length > 0 && (
                                        <>
                                          {" · "}
                                          {[studio.city, studio.country]
                                            .filter(Boolean)
                                            .join(", ")}
                                        </>
                                      )}
                                    </p>
                                  )}
                                </div>
                              ))}
                            </div>
                          ) : (
                            <span className="text-slate-500">
                              No studio memberships
                            </span>
                          )}
                        </td>
                        <td className="px-5 py-3">
                          <span
                            className={
                              photographer.is_active
                                ? "text-emerald-300"
                                : "text-rose-300"
                            }
                          >
                            {photographer.is_active ? "Active" : "Inactive"}
                          </span>
                        </td>
                        <td className="px-5 py-3 text-slate-300">
                          {photographer.is_verified ? "Verified" : "Unverified"}
                        </td>
                        <td className="px-5 py-3 text-slate-300">
                          {new Date(photographer.date_joined).toLocaleDateString()}
                        </td>
                      </tr>
                    ))}
                    {!photographers?.results?.length && (
                      <tr>
                        <td
                          colSpan="7"
                          className="px-5 py-8 text-center text-slate-500"
                        >
                          No photographers match these filters.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
              {photographers?.pages > 1 && (
                <div className="flex items-center justify-between border-t border-slate-800 px-5 py-3 text-sm text-slate-400">
                  <span>
                    Page {photographers.page} of {photographers.pages}
                  </span>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() =>
                        setPhotographerPage((page) => Math.max(1, page - 1))
                      }
                      disabled={photographers.page <= 1}
                      className="rounded-lg border border-slate-700 px-3 py-1.5 text-white disabled:opacity-40"
                    >
                      Previous
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setPhotographerPage((page) =>
                          Math.min(photographers.pages, page + 1)
                        )
                      }
                      disabled={photographers.page >= photographers.pages}
                      className="rounded-lg border border-slate-700 px-3 py-1.5 text-white disabled:opacity-40"
                    >
                      Next
                    </button>
                  </div>
                </div>
              )}
            </section>
          )}

          {activeSection === "storage-events" && (
            <section className="space-y-5">
              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                <MetricCard label="Events" value={platform?.total_events ?? 0} detail={`${platform?.published_events ?? 0} published`} accent="amber" />
                <MetricCard label="Media" value={(platform?.total_photos ?? 0) + (platform?.total_videos ?? 0)} detail={`${platform?.total_photos ?? 0} photos · ${platform?.total_videos ?? 0} videos`} accent="rose" />
                <MetricCard label="Storage used" value={formatBytes(platform?.total_storage_bytes)} detail={`${payments?.failed ?? 0} failed · ${payments?.refunded ?? 0} refunded`} accent="indigo" />
              </div>
              <BarChart title="Monthly events created" rows={analytics?.event_creations} />
            </section>
          )}

          {activeSection === "activity" && (
          <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
            <h2 className="font-semibold text-white">Recent platform activity</h2>
            <div className="mt-4 divide-y divide-slate-800">
              {activity?.results?.slice(0, 8).map((item) => (
                <div key={item.id} className="flex gap-3 py-3">
                  <div className="mt-1 h-2 w-2 rounded-full bg-indigo-400" />
                  <div><p className="text-sm text-slate-200">{item.description}</p><p className="mt-1 text-xs text-slate-500">{item.studio} · {new Date(item.created_at).toLocaleString()}</p></div>
                </div>
              ))}
              {!activity?.results?.length && <p className="py-6 text-sm text-slate-500">No activity recorded yet.</p>}
            </div>
          </section>
          )}
        </>
      )}
    </DashboardLayout>
  );
}
