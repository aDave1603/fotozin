import { useEffect, useMemo, useState } from "react";
import {
  Activity,
  ArrowLeft,
  CalendarDays,
  Check,
  ChevronDown,
  Clock3,
  Image as ImageIcon,
  LoaderCircle,
  Plus,
  QrCode,
  Search,
  Settings2,
  Shield,
  Trash2,
  Upload,
  UsersRound,
} from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";
import DashboardLayout from "../components/DashboardLayout";
import apiClient from "../api/client";

const EVENT_TYPES = [
  ["wedding", "Wedding"],
  ["birthday", "Birthday"],
  ["engagement", "Engagement"],
  ["corporate", "Corporate"],
  ["pre_wedding", "Pre-wedding"],
  ["other", "Other"],
];

const EVENT_STATUSES = [
  ["draft", "Draft"],
  ["processing", "Processing"],
  ["published", "Published"],
  ["archived", "Archived"],
];

const inputClass =
  "mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-white outline-none transition focus:border-indigo-400 focus:ring-2 focus:ring-indigo-500/20";

function getErrorMessage(error) {
  const data = error.response?.data;
  if (typeof data === "string") return data;
  if (data?.detail) return data.detail;
  if (data && typeof data === "object") {
    return Object.entries(data)
      .map(([field, messages]) => `${field}: ${Array.isArray(messages) ? messages.join(", ") : messages}`)
      .join(" ");
  }
  return "The request could not be completed. Please try again.";
}

function formatDate(value) {
  if (!value) return "Date not set";
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
  }).format(new Date(`${value}T00:00:00`));
}

function toLocalDateTime(value) {
  if (!value) return "";
  const date = new Date(value);
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
  return date.toISOString().slice(0, 16);
}

function toUTCDateTime(value) {
  return value ? new Date(value).toISOString() : "";
}

function StatusBadge({ status }) {
  const classes = {
    draft: "border-slate-600 bg-slate-800 text-slate-300",
    processing: "border-amber-500/30 bg-amber-500/10 text-amber-300",
    published: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
    archived: "border-slate-700 bg-slate-900 text-slate-500",
  };
  return (
    <span className={`rounded-full border px-2.5 py-1 text-xs font-medium ${classes[status] || classes.draft}`}>
      {status || "draft"}
    </span>
  );
}

function DashboardFrame({ title, subtitle, children }) {
  return (
    <DashboardLayout
      title={title}
      subtitle={subtitle}
      navItems={[
        { label: "Studio Profile", icon: Shield, to: "/photographer" },
        { label: "Events", icon: CalendarDays, to: "/photographer/events", active: true },
      ]}
    >
      {children}
    </DashboardLayout>
  );
}

export default function EventsPage() {
  const navigate = useNavigate();
  const [studios, setStudios] = useState([]);
  const [selectedStudio, setSelectedStudio] = useState("");
  const [events, setEvents] = useState([]);
  const [search, setSearch] = useState("");
  const [eventType, setEventType] = useState("");
  const [eventStatus, setEventStatus] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    apiClient
      .get("/api/studios/")
      .then(({ data }) => {
        if (!active) return;
        const accessible = data.filter((studio) => studio.is_active);
        setStudios(accessible);
        setSelectedStudio((current) =>
          accessible.some((studio) => studio.id === current)
            ? current
            : accessible[0]?.id || ""
        );
      })
      .catch((requestError) => {
        if (active) setError(getErrorMessage(requestError));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!selectedStudio) {
      setEvents([]);
      return undefined;
    }
    let active = true;
    const params = { studio: selectedStudio };
    if (search.trim()) params.search = search.trim();
    if (eventType) params.event_type = eventType;
    if (eventStatus) params.status = eventStatus;
    apiClient
      .get("/api/events/", { params })
      .then(({ data }) => {
        if (active) {
          setEvents(Array.isArray(data) ? data : data.results || []);
          setError("");
        }
      })
      .catch((requestError) => {
        if (active) setError(getErrorMessage(requestError));
      });
    return () => {
      active = false;
    };
  }, [selectedStudio, search, eventType, eventStatus]);

  const selectedStudioName = useMemo(
    () => studios.find((studio) => studio.id === selectedStudio)?.name || "Your studio",
    [studios, selectedStudio]
  );

  return (
    <DashboardFrame
      title="Events"
      subtitle="Manage events and gallery access for your studios"
    >
      <div className="mx-auto max-w-7xl space-y-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-sm text-slate-400">Studio workspace</p>
            <label className="relative mt-2 block max-w-sm">
              <span className="sr-only">Select studio</span>
              <select
                className={`${inputClass} mt-0 appearance-none pr-10`}
                value={selectedStudio}
                onChange={(event) => setSelectedStudio(event.target.value)}
                disabled={!studios.length}
              >
                {studios.length ? (
                  studios.map((studio) => (
                    <option key={studio.id} value={studio.id}>
                      {studio.name}
                    </option>
                  ))
                ) : (
                  <option value="">No accessible studios</option>
                )}
              </select>
              <ChevronDown className="pointer-events-none absolute right-3 top-3 h-4 w-4 text-slate-500" />
            </label>
          </div>
          <Link
            to={`/photographer/events/new?studio=${selectedStudio}`}
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-indigo-500 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-indigo-400 disabled:opacity-50"
            aria-disabled={!selectedStudio}
            onClick={(event) => {
              if (!selectedStudio) event.preventDefault();
            }}
          >
            <Plus className="h-4 w-4" />
            Create event
          </Link>
        </div>

        {error && <ErrorNotice>{error}</ErrorNotice>}

        <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 sm:p-5">
          <div className="grid gap-3 md:grid-cols-[minmax(220px,1fr)_200px_180px]">
            <label className="relative">
              <span className="sr-only">Search events</span>
              <Search className="absolute left-3 top-3 h-4 w-4 text-slate-500" />
              <input
                className={`${inputClass} mt-0 pl-9`}
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Search title, description, or location"
              />
            </label>
            <select className={`${inputClass} mt-0`} value={eventType} onChange={(event) => setEventType(event.target.value)}>
              <option value="">All event types</option>
              {EVENT_TYPES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
            <select className={`${inputClass} mt-0`} value={eventStatus} onChange={(event) => setEventStatus(event.target.value)}>
              <option value="">All statuses</option>
              {EVENT_STATUSES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </div>
        </section>

        {loading ? (
          <LoadingState />
        ) : !studios.length ? (
          <EmptyState
            title="No accessible studios"
            body="Join or create a studio before managing events."
          />
        ) : events.length ? (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {events.map((event) => (
              <Link
                key={event.id}
                to={`/photographer/events/${event.id}`}
                className="group overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/70 transition hover:-translate-y-0.5 hover:border-indigo-500/50"
              >
                <div className="relative flex h-44 items-center justify-center overflow-hidden bg-slate-800">
                  {event.cover_image ? (
                    <img src={event.cover_image} alt="" className="h-full w-full object-cover transition group-hover:scale-[1.02]" />
                  ) : (
                    <ImageIcon className="h-10 w-10 text-slate-600" />
                  )}
                  <div className="absolute right-3 top-3"><StatusBadge status={event.status} /></div>
                </div>
                <div className="space-y-3 p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="truncate font-semibold text-white">{event.title}</p>
                      <p className="mt-1 text-xs capitalize text-slate-400">
                        {event.studio?.name || selectedStudioName} · {event.event_type.replace("_", " ")}
                      </p>
                    </div>
                    <CalendarDays className="mt-0.5 h-4 w-4 shrink-0 text-indigo-300" />
                  </div>
                  <p className="text-sm text-slate-400">{formatDate(event.event_date)}</p>
                </div>
              </Link>
            ))}
          </div>
        ) : (
          <EmptyState
            title="No events match these filters"
            body="Create an event or adjust the search and filters."
          />
        )}
      </div>
    </DashboardFrame>
  );
}

export function EventCreatePage() {
  const navigate = useNavigate();
  const [studios, setStudios] = useState([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [studioId, setStudioId] = useState(
    new URLSearchParams(window.location.search).get("studio") || ""
  );

  useEffect(() => {
    apiClient
      .get("/api/studios/")
      .then(({ data }) => {
        const activeStudios = data.filter((studio) => studio.is_active);
        setStudios(activeStudios);
        setStudioId((current) =>
          activeStudios.some((studio) => studio.id === current)
            ? current
            : activeStudios[0]?.id || ""
        );
      })
      .catch((requestError) => setError(getErrorMessage(requestError)));
  }, []);

  async function createEvent(values) {
    setSaving(true);
    setError("");
    try {
      const payload = buildEventFormData(values, studioId);
      const { data } = await apiClient.post("/api/events/", payload);
      navigate(`/photographer/events/${data.id}`);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  }

  return (
    <DashboardFrame title="Create event" subtitle="Add an event to an accessible studio">
      <div className="mx-auto max-w-3xl">
        <BackLink to="/photographer/events" />
        {error && <ErrorNotice>{error}</ErrorNotice>}
        {!studios.length ? (
          <EmptyState title="No accessible studios" body="You need an active studio membership to create an event." />
        ) : (
          <section className="mt-5 rounded-2xl border border-slate-800 bg-slate-900/70 p-5 sm:p-7">
            <label className="block text-sm font-medium text-slate-200">
              Studio
              <select className={inputClass} value={studioId} onChange={(event) => setStudioId(event.target.value)}>
                {studios.map((studio) => <option key={studio.id} value={studio.id}>{studio.name}</option>)}
              </select>
            </label>
            <EventForm onSubmit={createEvent} saving={saving} submitLabel="Create event" />
          </section>
        )}
      </div>
    </DashboardFrame>
  );
}

export function EventDetailPage() {
  const { eventId } = useParams();
  const navigate = useNavigate();
  const [event, setEvent] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function loadEvent() {
    setLoading(true);
    try {
      const { data } = await apiClient.get(`/api/events/${eventId}/`);
      setEvent(data);
      setError("");
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadEvent();
  }, [eventId]);

  async function updateEvent(values) {
    setSaving(true);
    setNotice("");
    setError("");
    try {
      const payload = buildEventFormData(values);
      const { data } = await apiClient.patch(`/api/events/${eventId}/`, payload);
      setEvent(data);
      setNotice("Event information saved.");
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  }

  async function runAction(action) {
    setNotice("");
    setError("");
    try {
      const { data } = await apiClient.post(`/api/events/${eventId}/${action}/`);
      setEvent(data);
      const actionLabels = {
        publish: "published",
        unpublish: "unpublished",
        archive: "archived",
        restore: "restored",
      };
      setNotice(`Event ${actionLabels[action]}.`);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    }
  }

  async function deleteEvent() {
    if (
      !window.confirm(
        "Permanently delete this event and all its media, QR codes, and cover image? This cannot be undone.",
      )
    ) {
      return;
    }
    setNotice("");
    setError("");
    try {
      await apiClient.delete(`/api/events/${eventId}/`);
      navigate("/photographer/events", { replace: true });
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    }
  }

  if (loading) {
    return <DashboardFrame title="Event details"><LoadingState /></DashboardFrame>;
  }

  return (
    <DashboardFrame
      title={event?.title || "Event details"}
      subtitle={event?.studio?.name || "Studio event"}
    >
      <div className="mx-auto max-w-5xl space-y-6">
        <BackLink to="/photographer/events" />
        {error && <ErrorNotice>{error}</ErrorNotice>}
        {notice && <SuccessNotice>{notice}</SuccessNotice>}
        {!event ? (
          <EmptyState title="Event unavailable" body="The event could not be loaded or you do not have access." />
        ) : (
          <>
            <section className="grid gap-5 lg:grid-cols-[1.25fr_0.75fr]">
              <div className="overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/70">
                <div className="flex h-56 items-center justify-center bg-slate-800">
                  {event.cover_image ? (
                    <img src={event.cover_image} alt="" className="h-full w-full object-cover" />
                  ) : (
                    <ImageIcon className="h-12 w-12 text-slate-600" />
                  )}
                </div>
                <div className="space-y-3 p-5">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <p className="text-lg font-semibold text-white">{event.title}</p>
                      <p className="mt-1 text-sm capitalize text-slate-400">
                        {event.event_type.replace("_", " ")} · {event.studio.name}
                      </p>
                    </div>
                    <StatusBadge status={event.status} />
                  </div>
                  <p className="text-sm text-slate-300">{event.description || "No description added."}</p>
                  <div className="flex flex-wrap gap-4 text-sm text-slate-400">
                    <span className="inline-flex items-center gap-2"><CalendarDays className="h-4 w-4" />{formatDate(event.event_date)}</span>
                    {event.location && <span>{event.location}</span>}
                  </div>
                  <div className="flex flex-wrap gap-2 border-t border-slate-800 pt-4">
                    {event.status === "archived" ? (
                      <ActionButton onClick={() => runAction("restore")}>Restore event</ActionButton>
                    ) : event.status === "published" ? (
                      <ActionButton onClick={() => runAction("unpublish")}>Unpublish</ActionButton>
                    ) : (
                      <ActionButton onClick={() => runAction("publish")}>Publish</ActionButton>
                    )}
                    <ActionButton variant="danger" onClick={deleteEvent}>
                      <Trash2 className="h-4 w-4" /> Delete event
                    </ActionButton>
                  </div>
                </div>
              </div>

              <div className="space-y-4">
                <Link
                  to={`/photographer/events/${event.id}/media`}
                  className="block rounded-2xl border border-slate-800 bg-slate-900/70 p-5 transition hover:border-indigo-500/50"
                >
                  <div className="flex items-start gap-3">
                    <div className="rounded-xl bg-indigo-500/10 p-2 text-indigo-300">
                      <ImageIcon className="h-5 w-5" />
                    </div>
                    <div>
                      <p className="font-semibold text-white">Photos and videos</p>
                      <p className="mt-1 text-sm text-slate-400">
                        Upload, preview, organize, and manage this event's media.
                      </p>
                      <span className="mt-3 inline-flex text-sm font-medium text-indigo-300">
                        Open media library
                      </span>
                    </div>
                  </div>
                </Link>
                <Link
                  to={`/photographer/events/${event.id}/people`}
                  className="block rounded-2xl border border-slate-800 bg-slate-900/70 p-5 transition hover:border-violet-500/50"
                >
                  <div className="flex items-start gap-3">
                    <div className="rounded-xl bg-violet-500/10 p-2 text-violet-300">
                      <UsersRound className="h-5 w-5" />
                    </div>
                    <div>
                      <p className="font-semibold text-white">People and face groups</p>
                      <p className="mt-1 text-sm text-slate-400">
                        Enable consent-gated local face processing and correct groups.
                      </p>
                      <span className="mt-3 inline-flex text-sm font-medium text-violet-300">
                        Open People workspace
                      </span>
                    </div>
                  </div>
                </Link>
                <Link
                  to={`/photographer/events/${event.id}/qr-codes`}
                  className="block rounded-2xl border border-slate-800 bg-slate-900/70 p-5 transition hover:border-amber-500/50"
                >
                  <div className="flex items-start gap-3">
                    <div className="rounded-xl bg-amber-500/10 p-2 text-amber-300">
                      <QrCode className="h-5 w-5" />
                    </div>
                    <div>
                      <p className="font-semibold text-white">Guest QR codes</p>
                      <p className="mt-1 text-sm text-slate-400">
                        Generate, print, and deactivate independent gallery QR codes.
                      </p>
                      <span className="mt-3 inline-flex text-sm font-medium text-amber-300">
                        Manage QR codes
                      </span>
                    </div>
                  </div>
                </Link>
                <Link
                  to={`/photographer/events/${event.id}/analytics`}
                  className="block rounded-2xl border border-slate-800 bg-slate-900/70 p-5 transition hover:border-emerald-500/50"
                >
                  <div className="flex items-start gap-3">
                    <div className="rounded-xl bg-emerald-500/10 p-2 text-emerald-300">
                      <Activity className="h-5 w-5" />
                    </div>
                    <div>
                      <p className="font-semibold text-white">Event analytics</p>
                      <p className="mt-1 text-sm text-slate-400">
                        Review media, guest visits, downloads, QR usage, and AI status.
                      </p>
                      <span className="mt-3 inline-flex text-sm font-medium text-emerald-300">
                        Open analytics
                      </span>
                    </div>
                  </div>
                </Link>
                <InfoCard
                  icon={Shield}
                  title="Gallery publication"
                  body={
                    event.status === "published" &&
                    event.settings?.is_active &&
                    event.settings?.allow_gallery_view
                      ? "Published and enabled in settings. Expiry and password rules are enforced for guests."
                      : "Not currently available to guests. Check the event status and gallery settings."
                  }
                  trailing={<StatusBadge status={event.status} />}
                />
              </div>
            </section>

            <section className="grid gap-6 xl:grid-cols-2">
              <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
                <div className="mb-5 flex items-center gap-3">
                  <div className="rounded-xl bg-indigo-500/10 p-2 text-indigo-300"><CalendarDays className="h-5 w-5" /></div>
                  <div>
                    <h2 className="font-semibold text-white">Event information</h2>
                    <p className="text-xs text-slate-400">Update the event details and cover image.</p>
                  </div>
                </div>
                <EventForm
                  initialEvent={event}
                  onSubmit={updateEvent}
                  saving={saving}
                  submitLabel="Save event"
                  studioLabel={event.studio.name}
                />
              </div>

              <EventSettingsForm
                event={event}
                onSaved={(settings) => {
                  setEvent((current) => ({ ...current, settings }));
                  setNotice("Gallery access settings saved.");
                }}
                onError={setError}
              />
            </section>
          </>
        )}
      </div>
    </DashboardFrame>
  );
}

function EventForm({ initialEvent, onSubmit, saving, submitLabel, studioLabel }) {
  const [form, setForm] = useState(() => ({
    title: initialEvent?.title || "",
    event_type: initialEvent?.event_type || "wedding",
    description: initialEvent?.description || "",
    event_date: initialEvent?.event_date || "",
    location: initialEvent?.location || "",
    cover_image: null,
  }));
  const [previewUrl, setPreviewUrl] = useState(initialEvent?.cover_image || "");

  useEffect(() => {
    setForm({
      title: initialEvent?.title || "",
      event_type: initialEvent?.event_type || "wedding",
      description: initialEvent?.description || "",
      event_date: initialEvent?.event_date || "",
      location: initialEvent?.location || "",
      cover_image: null,
    });
    setPreviewUrl(initialEvent?.cover_image || "");
  }, [initialEvent]);

  function updateField(event) {
    const { name, value, files } = event.target;
    if (name === "cover_image") {
      const file = files?.[0] || null;
      setForm((current) => ({ ...current, cover_image: file }));
      setPreviewUrl(file ? URL.createObjectURL(file) : initialEvent?.cover_image || "");
      return;
    }
    setForm((current) => ({ ...current, [name]: value }));
  }

  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit(form);
      }}
    >
      {studioLabel ? (
        <div className="rounded-xl border border-slate-800 bg-slate-950/70 px-3.5 py-3 text-sm text-slate-300">
          Studio: <span className="font-medium text-white">{studioLabel}</span>
        </div>
      ) : null}
      <label className="block text-sm font-medium text-slate-200">
        Event title
        <input className={inputClass} name="title" value={form.title} onChange={updateField} required maxLength={200} />
      </label>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block text-sm font-medium text-slate-200">
          Event type
          <select className={inputClass} name="event_type" value={form.event_type} onChange={updateField}>
            {EVENT_TYPES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <label className="block text-sm font-medium text-slate-200">
          Event date
          <input className={inputClass} type="date" name="event_date" value={form.event_date} onChange={updateField} />
        </label>
      </div>
      <label className="block text-sm font-medium text-slate-200">
        Location
        <input className={inputClass} name="location" value={form.location} onChange={updateField} maxLength={200} />
      </label>
      <label className="block text-sm font-medium text-slate-200">
        Description
        <textarea className={inputClass} name="description" rows={3} value={form.description} onChange={updateField} />
      </label>
      <div>
        <label className="block text-sm font-medium text-slate-200" htmlFor="event-cover">
          Cover image
        </label>
        {previewUrl && <img src={previewUrl} alt="Event cover preview" className="mt-2 h-36 w-full rounded-xl object-cover" />}
        <label className="mt-2 flex cursor-pointer items-center justify-center gap-2 rounded-xl border border-dashed border-slate-700 px-4 py-5 text-sm text-slate-300 transition hover:border-indigo-400">
          <Upload className="h-4 w-4" />
          {form.cover_image?.name || "Choose an image"}
          <input id="event-cover" className="sr-only" type="file" name="cover_image" accept="image/*" onChange={updateField} />
        </label>
      </div>
      <button
        className="inline-flex items-center justify-center gap-2 rounded-xl bg-indigo-500 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-indigo-400 disabled:cursor-not-allowed disabled:opacity-50"
        disabled={saving}
        type="submit"
      >
        {saving && <LoaderCircle className="h-4 w-4 animate-spin" />}
        {saving ? "Saving..." : submitLabel}
      </button>
    </form>
  );
}

function EventSettingsForm({ event, onSaved, onError }) {
  const initial = event.settings || {};
  const [form, setForm] = useState(() => ({
    access_type: initial.access_type || "public_link",
    password: "",
    expiry_date: toLocalDateTime(initial.expiry_date),
    allow_download: initial.allow_download ?? true,
    allow_ai_people: initial.allow_ai_people ?? true,
    allow_video_view: initial.allow_video_view ?? false,
    allow_gallery_view: initial.allow_gallery_view ?? true,
    is_active: initial.is_active ?? true,
  }));
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const settings = event.settings || {};
    setForm({
      access_type: settings.access_type || "public_link",
      password: "",
      expiry_date: toLocalDateTime(settings.expiry_date),
      allow_download: settings.allow_download ?? true,
      allow_ai_people: settings.allow_ai_people ?? true,
      allow_video_view: settings.allow_video_view ?? false,
      allow_gallery_view: settings.allow_gallery_view ?? true,
      is_active: settings.is_active ?? true,
    });
  }, [event.settings]);

  function toggleField(name) {
    setForm((current) => ({ ...current, [name]: !current[name] }));
  }

  async function saveSettings(eventObject) {
    eventObject.preventDefault();
    setSaving(true);
    onError("");
    const payload = {
      ...form,
      expiry_date: toUTCDateTime(form.expiry_date) || null,
    };
    if (!payload.password) delete payload.password;
    try {
      const { data } = await apiClient.patch(
        `/api/events/${event.id}/settings/`,
        payload
      );
      setForm((current) => ({ ...current, password: "" }));
      onSaved(data);
    } catch (requestError) {
      onError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
      <div className="mb-5 flex items-center gap-3">
        <div className="rounded-xl bg-violet-500/10 p-2 text-violet-300"><Settings2 className="h-5 w-5" /></div>
        <div>
          <h2 className="font-semibold text-white">Event access settings</h2>
          <p className="text-xs text-slate-400">Passwords are hashed and never returned by the API.</p>
        </div>
      </div>
      <form className="space-y-4" onSubmit={saveSettings}>
        <label className="block text-sm font-medium text-slate-200">
          Gallery access
          <select
            className={inputClass}
            value={form.access_type}
            onChange={(eventObject) => setForm((current) => ({ ...current, access_type: eventObject.target.value }))}
          >
            <option value="public_link">Public link</option>
            <option value="password_protected">Password protected</option>
          </select>
        </label>
        {form.access_type === "password_protected" && (
          <label className="block text-sm font-medium text-slate-200">
            Gallery password
            <input
              className={inputClass}
              type="password"
              minLength={8}
              autoComplete="new-password"
              value={form.password}
              onChange={(eventObject) => setForm((current) => ({ ...current, password: eventObject.target.value }))}
              placeholder="Set a new password"
            />
            <span className="mt-1 block text-xs font-normal text-slate-500">
              Leave blank to keep the current password.
            </span>
          </label>
        )}
        <label className="block text-sm font-medium text-slate-200">
          Gallery expiry
          <span className="relative block">
            <Clock3 className="absolute left-3 top-3 h-4 w-4 text-slate-500" />
            <input
              className={`${inputClass} pl-9`}
              type="datetime-local"
              value={form.expiry_date}
              onChange={(eventObject) => setForm((current) => ({ ...current, expiry_date: eventObject.target.value }))}
            />
          </span>
        </label>
        <div className="space-y-2 rounded-xl border border-slate-800 bg-slate-950/60 p-3">
          <Toggle label="Allow downloads" checked={form.allow_download} onClick={() => toggleField("allow_download")} />
          <Toggle label="Enable People section" checked={form.allow_ai_people} onClick={() => toggleField("allow_ai_people")} />
          <Toggle label="Allow video viewing" checked={form.allow_video_view} onClick={() => toggleField("allow_video_view")} />
          <Toggle label="Allow gallery access" checked={form.allow_gallery_view} onClick={() => toggleField("allow_gallery_view")} />
          <Toggle label="Gallery link is active" checked={form.is_active} onClick={() => toggleField("is_active")} />
        </div>
        <button
          className="inline-flex items-center gap-2 rounded-xl bg-indigo-500 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-indigo-400 disabled:opacity-50"
          disabled={saving}
          type="submit"
        >
          {saving ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Check className="h-4 w-4" />}
          {saving ? "Saving..." : "Save access settings"}
        </button>
      </form>
    </div>
  );
}

function buildEventFormData(values, studioId) {
  const formData = new FormData();
  if (studioId) formData.append("studio_id", studioId);
  formData.append("title", values.title);
  formData.append("event_type", values.event_type);
  formData.append("description", values.description || "");
  formData.append("location", values.location || "");
  if (values.event_date) formData.append("event_date", values.event_date);
  if (values.cover_image) formData.append("cover_image", values.cover_image);
  return formData;
}

function Toggle({ label, checked, onClick }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex w-full items-center justify-between gap-3 py-1 text-left text-sm text-slate-300"
      aria-pressed={checked}
    >
      {label}
      <span className={`flex h-5 w-9 items-center rounded-full p-0.5 transition ${checked ? "bg-indigo-500" : "bg-slate-700"}`}>
        <span className={`h-4 w-4 rounded-full bg-white transition ${checked ? "translate-x-4" : ""}`} />
      </span>
    </button>
  );
}

function InfoCard({ icon: Icon, title, body, trailing }) {
  return (
    <div className="flex items-start gap-3 rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
      <div className="rounded-xl bg-slate-800 p-2 text-indigo-300"><Icon className="h-4 w-4" /></div>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="font-medium text-white">{title}</p>
          {trailing}
        </div>
        <p className="mt-1 text-sm leading-6 text-slate-400">{body}</p>
      </div>
    </div>
  );
}

function ActionButton({ children, onClick, variant = "primary" }) {
  return (
    <button
      className={`inline-flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition ${
        variant === "secondary"
          ? "border border-slate-700 text-slate-300 hover:bg-slate-800"
          : variant === "danger"
            ? "border border-rose-500/30 bg-rose-500/10 text-rose-200 hover:bg-rose-500/20"
            : "bg-indigo-500 text-white hover:bg-indigo-400"
      }`}
      type="button"
      onClick={onClick}
    >
      {children}
    </button>
  );
}

function BackLink({ to }) {
  return (
    <Link to={to} className="inline-flex items-center gap-2 text-sm text-slate-400 transition hover:text-white">
      <ArrowLeft className="h-4 w-4" />
      Back to events
    </Link>
  );
}

function EmptyState({ title, body }) {
  return (
    <div className="rounded-2xl border border-dashed border-slate-700 bg-slate-900/40 px-6 py-12 text-center">
      <CalendarDays className="mx-auto h-8 w-8 text-slate-600" />
      <h2 className="mt-3 font-semibold text-white">{title}</h2>
      <p className="mx-auto mt-1 max-w-md text-sm text-slate-400">{body}</p>
    </div>
  );
}

function ErrorNotice({ children }) {
  return <div role="alert" className="mb-4 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">{children}</div>;
}

function SuccessNotice({ children }) {
  return <div role="status" className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-300">{children}</div>;
}

function LoadingState() {
  return (
    <div className="flex items-center justify-center gap-3 rounded-2xl border border-slate-800 bg-slate-900/50 px-6 py-14 text-sm text-slate-400">
      <LoaderCircle className="h-5 w-5 animate-spin text-indigo-300" />
      Loading events...
    </div>
  );
}
