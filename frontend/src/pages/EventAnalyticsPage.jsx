import { useEffect, useState } from "react";
import { ArrowLeft, RefreshCw } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import DashboardLayout from "../components/DashboardLayout";
import apiClient from "../api/client";
import {
  BarChart,
  DistributionChart,
  MetricCard,
} from "../components/AnalyticsCharts";

export default function EventAnalyticsPage() {
  const { eventId } = useParams();
  const [analytics, setAnalytics] = useState(null);
  const [range, setRange] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function load() {
    setLoading(true);
    setError("");
    try {
      const { data } = await apiClient.get(
        `/api/analytics/events/${eventId}/`,
        range ? { params: { range } } : undefined,
      );
      setAnalytics(data);
    } catch (requestError) {
      setError(
        requestError.response?.data?.detail ||
          "Event analytics could not be loaded.",
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, [eventId, range]);

  const mediaRows = analytics
    ? [
        { name: "Photos", count: analytics.media.total_photos },
        { name: "Videos", count: analytics.media.total_videos },
      ]
    : [];

  return (
    <DashboardLayout
      title="Event Analytics"
      subtitle={analytics?.event?.name || "Event performance"}
      navItems={[
        { label: "Events", icon: ArrowLeft, to: "/photographer/events", active: true },
      ]}
    >
      <div className="mx-auto max-w-7xl">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
          <Link
            to={`/photographer/events/${eventId}`}
            className="inline-flex items-center gap-2 text-sm text-slate-400 hover:text-white"
          >
            <ArrowLeft className="h-4 w-4" />
            Back to event
          </Link>
          <div className="flex gap-2">
            <select
              value={range}
              onChange={(event) => setRange(event.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            >
              <option value="">All time</option>
              <option value="7d">Last 7 days</option>
              <option value="30d">Last 30 days</option>
              <option value="90d">Last 3 months</option>
              <option value="180d">Last 6 months</option>
              <option value="365d">Last 12 months</option>
            </select>
            <button
              type="button"
              onClick={load}
              disabled={loading}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 disabled:opacity-50"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        </div>

        {error && (
          <div role="alert" className="mb-5 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
            {error}
          </div>
        )}

        {loading && !analytics ? (
          <div className="grid gap-4 md:grid-cols-4">
            {[1, 2, 3, 4].map((item) => (
              <div key={item} className="h-28 animate-pulse rounded-2xl bg-slate-900" />
            ))}
          </div>
        ) : analytics ? (
          <>
            <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard label="Uploaded photos" value={analytics.media.total_photos} detail={`${analytics.media.published_photos} published`} accent="indigo" />
              <MetricCard label="Uploaded videos" value={analytics.media.total_videos} detail={`${analytics.media.published_videos} published`} accent="emerald" />
              <MetricCard label="Detected faces" value={analytics.people.detected_faces} detail={`${analytics.people.person_groups} groups`} accent="amber" />
              <MetricCard label="Gallery visits" value={analytics.gallery.visits} detail={`${analytics.gallery.unique_sessions} unique sessions`} accent="rose" />
            </section>

            <section className="mt-5 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard label="Photo downloads" value={analytics.gallery.photo_downloads} accent="indigo" />
              <MetricCard label="Video downloads" value={analytics.gallery.video_downloads} accent="emerald" />
              <MetricCard label="QR codes" value={analytics.qr.generated} detail={`${analytics.qr.active} active`} accent="amber" />
              <MetricCard
                label="Gallery status"
                value={analytics.event.gallery_published ? "Published" : "Not published"}
                detail={analytics.event.publication_status}
                accent={analytics.event.gallery_published ? "emerald" : "rose"}
              />
            </section>

            <section className="mt-6 grid gap-5 lg:grid-cols-2">
              <BarChart title="Upload activity" rows={analytics.upload_activity} />
              <DistributionChart title="Photo / video distribution" rows={mediaRows} labelKey="name" />
              <BarChart title="Gallery visits" rows={analytics.visit_activity} />
              <BarChart title="Downloads" rows={analytics.download_activity} />
            </section>

            <section className="mt-6 grid gap-5 lg:grid-cols-2">
              <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
                <h2 className="font-semibold text-white">AI processing status</h2>
                <div className="mt-4 grid grid-cols-2 gap-3">
                  {Object.entries(analytics.ai_jobs).map(([key, value]) => (
                    <div key={key} className="rounded-xl border border-slate-800 bg-slate-950/40 p-3">
                      <p className="text-xs capitalize text-slate-500">{key.replaceAll("_", " ")}</p>
                      <p className="mt-1 text-xl font-bold text-slate-200">{value}</p>
                    </div>
                  ))}
                </div>
              </div>

              <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
                <h2 className="font-semibold text-white">QR code visits</h2>
                {analytics.qr.codes.length ? (
                  <div className="mt-4 space-y-3">
                    {analytics.qr.codes.map((code) => (
                      <div key={code.id} className="flex items-center justify-between rounded-xl border border-slate-800 px-3 py-3">
                        <div>
                          <p className="font-mono text-xs text-slate-300">{code.id.slice(0, 8)}…</p>
                          <p className="mt-1 text-xs text-slate-500">{code.is_active ? "Active" : "Inactive"}</p>
                        </div>
                        <p className="text-lg font-bold text-indigo-300">{code.visits}</p>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="mt-4 text-sm text-slate-500">No QR codes generated for this event.</p>
                )}
              </div>
            </section>
          </>
        ) : null}
      </div>
    </DashboardLayout>
  );
}
