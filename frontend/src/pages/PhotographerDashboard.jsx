import { useEffect, useState } from "react";
import {
  Building2,
  Calendar,
  CreditCard,
  HardDrive,
  LoaderCircle,
  QrCode,
  Save,
  Users,
} from "lucide-react";
import { Link } from "react-router-dom";
import DashboardLayout from "../components/DashboardLayout";
import apiClient from "../api/client";
import { MetricCard, formatBytes } from "../components/AnalyticsCharts";
import { useAuth } from "../context/AuthContext";

export default function PhotographerDashboard() {
  const { user, updateStudio } = useAuth();
  const studio = user?.studio;

  const [form, setForm] = useState({
    studio_name: studio?.studio_name || "",
    tagline: studio?.tagline || "",
    website: studio?.website || "",
    city: studio?.city || "",
    country: studio?.country || "",
    bio: studio?.bio || "",
  });
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [studios, setStudios] = useState([]);
  const [selectedStudio, setSelectedStudio] = useState(studio?.id || "");
  const [overview, setOverview] = useState(null);
  const [activity, setActivity] = useState(null);
  const [analyticsLoading, setAnalyticsLoading] = useState(true);
  const [analyticsError, setAnalyticsError] = useState("");

  useEffect(() => {
    apiClient
      .get("/api/studios/")
      .then(({ data }) => {
        setStudios(data.filter((item) => item.is_active));
        setSelectedStudio((current) =>
          data.some((item) => item.id === current)
            ? current
            : data.find((item) => item.is_active)?.id || "",
        );
      })
      .catch(() => setAnalyticsError("Accessible studio analytics could not be loaded."));
  }, []);

  useEffect(() => {
    if (!selectedStudio) {
      setAnalyticsLoading(false);
      return;
    }
    setAnalyticsLoading(true);
    setAnalyticsError("");
    Promise.all([
      apiClient.get("/api/analytics/studio/overview/", {
        params: { studio_id: selectedStudio },
      }),
      apiClient.get("/api/analytics/activity/", {
        params: { studio_id: selectedStudio, page: 1 },
      }),
    ])
      .then(([overviewResponse, activityResponse]) => {
        setOverview(overviewResponse.data);
        setActivity(activityResponse.data);
      })
      .catch((requestError) => {
        setAnalyticsError(
          requestError.response?.data?.detail ||
            "Studio analytics could not be loaded.",
        );
      })
      .finally(() => setAnalyticsLoading(false));
  }, [selectedStudio]);

  const handleChange = (e) => {
    setForm((prev) => ({ ...prev, [e.target.name]: e.target.value }));
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    setFeedback("");
    try {
      await updateStudio(form);
      setFeedback("Studio profile updated securely.");
    } catch {
      setFeedback("Failed to update studio profile.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <DashboardLayout
      title={studio?.studio_name || "Studio Workspace"}
      subtitle={`Tenant Slug: ${studio?.slug || "—"} • Isolated Studio Environment`}
      navItems={[
        { label: "Studio Profile", icon: Building2, active: true, to: "/photographer" },
        { label: "Events", icon: Calendar, to: "/photographer/events" },
        { label: "Subscription", icon: CreditCard, to: "/photographer/subscription" },
      ]}
    >
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-sm text-slate-400">Selected studio</p>
          <select
            value={selectedStudio}
            onChange={(event) => setSelectedStudio(event.target.value)}
            className="mt-2 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          >
            {studios.map((item) => (
              <option key={item.id} value={item.id}>{item.name}</option>
            ))}
          </select>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link to="/photographer/events/new" className="rounded-lg bg-indigo-600 px-3 py-2 text-sm font-semibold text-white">Create event</Link>
          <Link to="/photographer/events" className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200">Open events</Link>
          <Link to="/photographer/subscription" className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200">Subscription</Link>
        </div>
      </div>

      {analyticsError && <div role="alert" className="mb-5 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">{analyticsError}</div>}
      {analyticsLoading ? (
        <div className="mb-6 flex items-center gap-2 rounded-2xl border border-slate-800 bg-slate-900/70 p-5 text-sm text-slate-400">
          <LoaderCircle className="h-4 w-4 animate-spin" />
          Loading studio analytics
        </div>
      ) : overview ? (
        <>
          <div className="mb-5 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard label="Events" value={overview.events.total} detail={`${overview.events.published} published · ${overview.events.archived} archived`} accent="indigo" />
            <MetricCard label="Media" value={overview.media.photos + overview.media.videos} detail={`${overview.media.photos} photos · ${overview.media.videos} videos`} accent="emerald" />
            <MetricCard label="Storage used" value={formatBytes(overview.media.storage_bytes)} detail={`${formatBytes(overview.subscription.usage?.remaining?.storage_bytes)} remaining`} accent="amber" />
            <MetricCard label="People" value={overview.ai.person_groups} detail={`${overview.ai.detected_faces} faces · ${overview.ai.unassigned_faces} unassigned`} accent="rose" />
          </div>
          <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard label="Published galleries" value={overview.galleries.published} detail={`${overview.galleries.visits} visits`} accent="emerald" />
            <MetricCard label="Unique sessions" value={overview.galleries.unique_sessions} accent="indigo" />
            <MetricCard label="AI jobs" value={overview.ai.jobs_pending} detail={`${overview.ai.jobs_failed} failed`} accent="amber" />
            <MetricCard label="Downloads" value={overview.galleries.photo_downloads + overview.galleries.video_downloads} detail={`${overview.galleries.photo_downloads} photos · ${overview.galleries.video_downloads} videos`} accent="rose" />
          </div>
        </>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between text-slate-400">
            <span className="text-sm font-medium">Storage Allocation</span>
            <HardDrive className="h-4 w-4 text-indigo-400" />
          </div>
          <p className="mt-3 text-2xl font-bold text-white">
            {studio?.storage_used_mb ?? 0} MB / {studio?.storage_quota_mb ?? 1024} MB
          </p>
          <p className="mt-1 text-xs text-slate-400">
            Isolated tenant media root ready for event uploads
          </p>
        </div>

        <Link
          to="/photographer/events"
          className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 transition hover:border-indigo-500/50"
        >
          <div className="flex items-center justify-between text-slate-400">
            <span className="text-sm font-medium">Events & QR Codes</span>
            <QrCode className="h-4 w-4 text-indigo-400" />
          </div>
          <p className="mt-3 text-lg font-bold text-white">Manage events</p>
          <p className="mt-1 text-xs text-slate-400">
            Create events and configure their gallery access
          </p>
        </Link>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between text-slate-400">
            <span className="text-sm font-medium">Tenant Isolation</span>
            <Building2 className="h-4 w-4 text-emerald-400" />
          </div>
          <p className="mt-3 text-lg font-semibold text-emerald-400">Verified Active</p>
          <p className="mt-1 truncate text-xs text-slate-400">Studio ID: {studio?.id}</p>
        </div>
      </div>

      {activity?.results?.length > 0 && (
        <section className="mb-6 rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
          <h2 className="font-semibold text-white">Recent activity</h2>
          <div className="mt-3 divide-y divide-slate-800">
            {activity.results.slice(0, 6).map((item) => (
              <div key={item.id} className="py-3">
                <p className="text-sm text-slate-200">{item.description}</p>
                <p className="mt-1 text-xs text-slate-500">
                  {new Date(item.created_at).toLocaleString()}
                </p>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="mt-8 rounded-xl border border-slate-800 bg-slate-900/70 p-6">
        <h2 className="text-base font-semibold text-white">Studio Profile Settings</h2>
        <p className="mt-1 text-xs text-slate-400">
          Updates are strictly scoped to your authenticated studio via JWT claims.
        </p>

        {feedback && (
          <div className="mt-4 rounded-lg border border-indigo-500/30 bg-indigo-500/10 px-4 py-2.5 text-sm text-indigo-300">
            {feedback}
          </div>
        )}

        <form onSubmit={handleSave} className="mt-5 grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">Studio Name</label>
            <input
              name="studio_name"
              required
              value={form.studio_name}
              onChange={handleChange}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">Tagline</label>
            <input
              name="tagline"
              value={form.tagline}
              onChange={handleChange}
              placeholder="Capturing timeless moments"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">City</label>
            <input
              name="city"
              value={form.city}
              onChange={handleChange}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">Country</label>
            <input
              name="country"
              value={form.country}
              onChange={handleChange}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div className="sm:col-span-2">
            <label className="mb-1 block text-xs font-medium text-slate-300">Website URL</label>
            <input
              type="url"
              name="website"
              value={form.website}
              onChange={handleChange}
              placeholder="https://yourstudio.com"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div className="sm:col-span-2">
            <label className="mb-1 block text-xs font-medium text-slate-300">Bio</label>
            <textarea
              name="bio"
              rows={3}
              value={form.bio}
              onChange={handleChange}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div className="sm:col-span-2">
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-indigo-500 disabled:opacity-50"
            >
              <Save className="h-4 w-4" />
              {saving ? "Saving..." : "Save Studio Profile"}
            </button>
          </div>
        </form>
      </section>
    </DashboardLayout>
  );
}
