import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  Copy,
  Download,
  ExternalLink,
  LoaderCircle,
  Printer,
  QrCode,
  RefreshCw,
  Share2,
  Shield,
  Trash2,
  ToggleLeft,
  ToggleRight,
} from "lucide-react";
import { Link, useParams } from "react-router-dom";
import DashboardLayout from "../components/DashboardLayout";
import apiClient from "../api/client";

const defaultDesign = {
  box_size: 10,
  error_correction: "M",
  foreground_color: "#111827",
  background_color: "#FFFFFF",
};

function getErrorMessage(error) {
  const data = error.response?.data;
  if (typeof data === "string") return data;
  if (data?.detail) return data.detail;
  if (data && typeof data === "object") {
    return Object.entries(data)
      .map(([field, messages]) =>
        `${field}: ${Array.isArray(messages) ? messages.join(", ") : messages}`,
      )
      .join(" ");
  }
  return "The request could not be completed. Please try again.";
}

function formatDate(value) {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

function qrEndpoint(eventId, qrId) {
  return `/api/events/${eventId}/qr-codes/${qrId}/`;
}

export default function EventQRCodesPage() {
  const { eventId } = useParams();
  const [event, setEvent] = useState(null);
  const [qrCodes, setQrCodes] = useState([]);
  const [previewUrls, setPreviewUrls] = useState({});
  const [selectedQrId, setSelectedQrId] = useState("");
  const [design, setDesign] = useState(defaultDesign);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const selectedQr = useMemo(
    () => qrCodes.find((qrCode) => qrCode.id === selectedQrId) || null,
    [qrCodes, selectedQrId],
  );

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [eventResponse, qrResponse] = await Promise.all([
        apiClient.get(`/api/events/${eventId}/`),
        apiClient.get(`/api/events/${eventId}/qr-codes/`),
      ]);
      setEvent(eventResponse.data);
      setQrCodes(qrResponse.data);
      setSelectedQrId((current) =>
        qrResponse.data.some((qrCode) => qrCode.id === current)
          ? current
          : qrResponse.data[0]?.id || "",
      );
      return true;
    } catch (requestError) {
      setError(getErrorMessage(requestError));
      return false;
    } finally {
      setLoading(false);
    }
  }, [eventId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  useEffect(() => {
    let cancelled = false;
    const objectUrls = [];
    if (!qrCodes.length) {
      setPreviewUrls({});
      return undefined;
    }
    Promise.all(
      qrCodes.map(async (qrCode) => {
        try {
          const response = await apiClient.get(qrCode.qr_image_url, {
            responseType: "blob",
          });
          const objectUrl = URL.createObjectURL(response.data);
          objectUrls.push(objectUrl);
          return [qrCode.id, objectUrl];
        } catch (requestError) {
          if (!cancelled) {
            setError(
              `A QR preview could not be loaded. ${getErrorMessage(requestError)}`,
            );
          }
          return [qrCode.id, ""];
        }
      }),
    ).then((entries) => {
      if (!cancelled) setPreviewUrls(Object.fromEntries(entries));
    });
    return () => {
      cancelled = true;
      objectUrls.forEach((url) => URL.revokeObjectURL(url));
    };
  }, [eventId, qrCodes]);

  useEffect(() => {
    if (!selectedQr) return;
    setDesign({
      box_size: selectedQr.box_size,
      error_correction: selectedQr.error_correction,
      foreground_color: selectedQr.foreground_color,
      background_color: selectedQr.background_color,
    });
  }, [selectedQr]);

  async function runAction(action, successMessage) {
    setSaving(true);
    setError("");
    setNotice("");
    try {
      await action();
      const reloaded = await loadData();
      if (reloaded) setNotice(successMessage);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  }

  async function generateCode(createAnother = false) {
    let generatedId = "";
    await runAction(async () => {
      const { data } = await apiClient.post(
        `/api/events/${eventId}/qr-codes/`,
        { ...design, create_another: createAnother },
      );
      generatedId = data.id;
    }, createAnother ? "Another QR code is ready." : "QR code is ready.");
    if (generatedId) setSelectedQrId(generatedId);
  }

  async function updateDesign(qrCode) {
    await runAction(
      () => apiClient.patch(qrEndpoint(eventId, qrCode.id), design),
      "QR design updated.",
    );
  }

  async function toggleActive(qrCode) {
    const nextActive = !qrCode.is_active;
    await runAction(
      () =>
        apiClient.patch(qrEndpoint(eventId, qrCode.id), {
          is_active: nextActive,
        }),
      nextActive
        ? "QR code activated."
        : "QR code deactivated. Its QR link will no longer resolve.",
    );
  }

  async function deleteQrCode(qrCode) {
    if (
      !window.confirm(
        "Permanently delete this QR code and its image? Any printed copies will stop working.",
      )
    ) {
      return;
    }
    await runAction(
      () => apiClient.delete(qrEndpoint(eventId, qrCode.id)),
      "QR code deleted. Its public link no longer works.",
    );
  }

  async function regenerate(qrCode) {
    if (
      !window.confirm(
        "Regenerate this QR code? Previously printed copies of this code will stop working. Other QR codes for this event are not affected.",
      )
    ) {
      return;
    }
    await runAction(
      () =>
        apiClient.post(
          `/api/events/${eventId}/qr-codes/${qrCode.id}/regenerate/`,
        ),
      "QR code regenerated. Other event QR codes remain active.",
    );
  }

  async function copyGalleryLink(url) {
    try {
      await navigator.clipboard.writeText(url);
      setNotice("Gallery link copied.");
      setError("");
    } catch {
      setError("Clipboard access is unavailable in this browser.");
    }
  }

  async function downloadQr(qrCode) {
    setError("");
    try {
      const { data } = await apiClient.get(qrCode.download_url, {
        responseType: "blob",
      });
      const objectUrl = URL.createObjectURL(data);
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = `${event.slug || "event"}-qr.png`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(objectUrl);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    }
  }

  async function shareGallery(qrCode) {
    if (!navigator.share) {
      await copyGalleryLink(qrCode.gallery_url);
      return;
    }
    try {
      await navigator.share({
        title: event.studio?.name || event.title,
        text: `View photos from ${event.title}`,
        url: qrCode.gallery_url,
      });
    } catch (shareError) {
      if (shareError.name !== "AbortError") {
        setError("The gallery could not be shared from this browser.");
      }
    }
  }

  function printQr(qrCode) {
    if (!qrCode || !qrCode.is_active || !previewUrls[qrCode.id]) return;
    window.print();
  }

  const galleryAvailable =
    event?.status === "published" &&
    event.settings?.is_active &&
    event.settings?.allow_gallery_view &&
    (!event.settings?.expiry_date ||
      new Date(event.settings.expiry_date) > new Date());

  if (loading) {
    return (
      <DashboardLayout title="Event QR Codes" subtitle="Loading event...">
        <div className="flex justify-center py-16">
          <LoaderCircle className="h-7 w-7 animate-spin text-indigo-300" />
        </div>
      </DashboardLayout>
    );
  }

  return (
    <DashboardLayout
      title="Event QR Codes"
      subtitle={event?.title || "Manage guest access QR codes"}
      navItems={[
        { label: "Studio Profile", icon: Shield, to: "/photographer" },
        { label: "Events", icon: QrCode, to: "/photographer/events", active: true },
      ]}
    >
      <div className="mx-auto max-w-6xl space-y-6">
        <Link
          to={`/photographer/events/${eventId}`}
          className="inline-flex items-center gap-2 text-sm text-slate-400 hover:text-white"
        >
          <ArrowLeft className="h-4 w-4" /> Back to event
        </Link>

        {error && (
          <div
            role="alert"
            className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200"
          >
            {error}
          </div>
        )}
        {notice && (
          <div
            role="status"
            className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-200"
          >
            {notice}
          </div>
        )}

        {!event ? (
          <section className="rounded-2xl border border-slate-800 bg-slate-900 p-6 text-slate-300">
            Event unavailable or you do not have permission to manage its QR codes.
          </section>
        ) : (
          <>
            <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <p className="text-sm text-slate-400">Event</p>
                  <h2 className="mt-1 text-xl font-semibold text-white">
                    {event.title}
                  </h2>
                  <p className="mt-1 text-sm text-slate-400">
                    {event.event_date || "Date not set"}
                  </p>
                  <p
                    className={`mt-3 inline-flex rounded-full border px-3 py-1 text-xs ${
                      galleryAvailable
                        ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                        : "border-amber-500/30 bg-amber-500/10 text-amber-200"
                    }`}
                  >
                    {galleryAvailable
                      ? "Gallery currently available"
                      : "Gallery unavailable until published and enabled"}
                  </p>
                </div>
                {selectedQr && (
                  <div className="flex flex-wrap gap-2">
                    <a
                      href={selectedQr.gallery_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-2 rounded-xl border border-slate-700 px-3 py-2 text-sm hover:bg-slate-800"
                    >
                      <ExternalLink className="h-4 w-4" /> Preview gallery
                    </a>
                    <button
                      type="button"
                      onClick={() => copyGalleryLink(selectedQr.gallery_url)}
                      className="inline-flex items-center gap-2 rounded-xl border border-slate-700 px-3 py-2 text-sm hover:bg-slate-800"
                    >
                      <Copy className="h-4 w-4" /> Copy gallery link
                    </button>
                    <button
                      type="button"
                      onClick={() => shareGallery(selectedQr)}
                      className="inline-flex items-center gap-2 rounded-xl border border-slate-700 px-3 py-2 text-sm hover:bg-slate-800"
                    >
                      <Share2 className="h-4 w-4" /> Share
                    </button>
                  </div>
                )}
              </div>
            </section>

            <section className="grid gap-6 lg:grid-cols-[0.8fr_1.2fr]">
              <form
                className="space-y-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6"
                onSubmit={(submitEvent) => {
                  submitEvent.preventDefault();
                  generateCode(false);
                }}
              >
                <div className="flex items-center gap-3">
                  <div className="rounded-xl bg-indigo-500/10 p-2 text-indigo-300">
                    <QrCode className="h-5 w-5" />
                  </div>
                  <div>
                    <h2 className="font-semibold text-white">QR design</h2>
                    <p className="text-xs text-slate-400">
                      High-contrast PNG, generated securely on the server.
                    </p>
                  </div>
                </div>

                <label className="block text-sm text-slate-300">
                  QR size
                  <select
                    className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2.5 text-white"
                    value={design.box_size}
                    onChange={(changeEvent) =>
                      setDesign((current) => ({
                        ...current,
                        box_size: Number(changeEvent.target.value),
                      }))
                    }
                  >
                    {[6, 8, 10, 12, 14, 16].map((size) => (
                      <option key={size} value={size}>
                        {size} px per module
                      </option>
                    ))}
                  </select>
                </label>

                <label className="block text-sm text-slate-300">
                  Error correction
                  <select
                    className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2.5 text-white"
                    value={design.error_correction}
                    onChange={(changeEvent) =>
                      setDesign((current) => ({
                        ...current,
                        error_correction: changeEvent.target.value,
                      }))
                    }
                  >
                    <option value="L">Low (7%)</option>
                    <option value="M">Medium (15%)</option>
                    <option value="Q">Quartile (25%)</option>
                    <option value="H">High (30%)</option>
                  </select>
                </label>

                <div className="grid grid-cols-2 gap-3">
                  <label className="block text-sm text-slate-300">
                    Foreground
                    <input
                      className="mt-1.5 h-11 w-full cursor-pointer rounded-lg border border-slate-700 bg-slate-950 p-1"
                      type="color"
                      value={design.foreground_color}
                      onChange={(changeEvent) =>
                        setDesign((current) => ({
                          ...current,
                          foreground_color: changeEvent.target.value.toUpperCase(),
                        }))
                      }
                    />
                  </label>
                  <label className="block text-sm text-slate-300">
                    Background
                    <input
                      className="mt-1.5 h-11 w-full cursor-pointer rounded-lg border border-slate-700 bg-slate-950 p-1"
                      type="color"
                      value={design.background_color}
                      onChange={(changeEvent) =>
                        setDesign((current) => ({
                          ...current,
                          background_color: changeEvent.target.value.toUpperCase(),
                        }))
                      }
                    />
                  </label>
                </div>

                {selectedQr && (
                  <label className="block text-sm text-slate-300">
                    Apply design to an existing code
                    <select
                      className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2.5 text-white"
                      value={selectedQrId}
                      onChange={(changeEvent) =>
                        setSelectedQrId(changeEvent.target.value)
                      }
                    >
                      {qrCodes.map((qrCode) => (
                        <option key={qrCode.id} value={qrCode.id}>
                          {qrCode.is_active ? "Active" : "Inactive"} -{" "}
                          {formatDate(qrCode.created_at)}
                        </option>
                      ))}
                    </select>
                  </label>
                )}

                <div className="flex flex-wrap gap-2">
                  <button
                    type="submit"
                    disabled={saving}
                    className="inline-flex items-center gap-2 rounded-xl bg-indigo-500 px-4 py-2.5 text-sm font-semibold text-white hover:bg-indigo-400 disabled:opacity-50"
                  >
                    {saving ? (
                      <LoaderCircle className="h-4 w-4 animate-spin" />
                    ) : (
                      <QrCode className="h-4 w-4" />
                    )}
                    Generate QR code
                  </button>
                  <button
                    type="button"
                    disabled={saving}
                    onClick={() => generateCode(true)}
                    className="rounded-xl border border-slate-700 px-4 py-2.5 text-sm hover:bg-slate-800 disabled:opacity-50"
                  >
                    Generate another
                  </button>
                </div>
                {selectedQr && (
                  <button
                    type="button"
                    disabled={saving}
                    onClick={() => updateDesign(selectedQr)}
                    className="w-full rounded-xl border border-indigo-400/30 px-4 py-2.5 text-sm text-indigo-200 hover:bg-indigo-500/10 disabled:opacity-50"
                  >
                    Update selected QR design
                  </button>
                )}
                <p className="text-xs leading-relaxed text-slate-500">
                  Colors with insufficient contrast are rejected to keep codes
                  scannable. Changing a design preserves its QR link.
                </p>
              </form>

              <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
                <div className="mb-4 flex items-center justify-between gap-3">
                  <div>
                    <h2 className="font-semibold text-white">QR codes</h2>
                    <p className="mt-1 text-xs text-slate-400">
                      {qrCodes.length
                        ? `${qrCodes.length} code${qrCodes.length === 1 ? "" : "s"} for this event`
                        : "No QR codes generated yet"}
                    </p>
                  </div>
                  {selectedQr?.is_active && (
                    <button
                      type="button"
                      onClick={() => printQr(selectedQr)}
                      className="inline-flex items-center gap-2 rounded-xl border border-slate-700 px-3 py-2 text-sm hover:bg-slate-800"
                    >
                      <Printer className="h-4 w-4" /> Print layout
                    </button>
                  )}
                </div>

                {!qrCodes.length ? (
                  <div className="flex min-h-64 flex-col items-center justify-center rounded-xl border border-dashed border-slate-700 text-center">
                    <QrCode className="mb-3 h-10 w-10 text-slate-600" />
                    <p className="font-medium text-slate-300">Ready to create a guest QR</p>
                    <p className="mt-1 max-w-xs text-sm text-slate-500">
                      The code will open this event's public gallery after its
                      active status is checked.
                    </p>
                  </div>
                ) : (
                  <div className="space-y-4">
                    {qrCodes.map((qrCode) => (
                      <article
                        key={qrCode.id}
                        className={`grid gap-4 rounded-xl border p-4 sm:grid-cols-[160px_1fr] ${
                          selectedQrId === qrCode.id
                            ? "border-indigo-400/40 bg-indigo-500/5"
                            : "border-slate-800 bg-slate-950/60"
                        }`}
                      >
                        <button
                          type="button"
                          onClick={() => setSelectedQrId(qrCode.id)}
                          className="flex aspect-square items-center justify-center rounded-xl bg-white p-3"
                          aria-label={`Select QR code for ${event.title}`}
                        >
                          {previewUrls[qrCode.id] ? (
                            <img
                              src={previewUrls[qrCode.id]}
                              alt={`QR code for ${event.title}`}
                              className="h-full w-full object-contain"
                            />
                          ) : (
                            <LoaderCircle className="h-6 w-6 animate-spin text-slate-500" />
                          )}
                        </button>
                        <div className="flex min-w-0 flex-col justify-between gap-4">
                          <div>
                            <div className="flex flex-wrap items-center gap-2">
                              <span
                                className={`rounded-full border px-2.5 py-1 text-xs ${
                                  qrCode.is_active
                                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                                    : "border-slate-700 bg-slate-800 text-slate-400"
                                }`}
                              >
                                {qrCode.is_active ? "Active" : "Inactive"}
                              </span>
                              <span className="text-xs text-slate-500">
                                Created {formatDate(qrCode.created_at)}
                              </span>
                            </div>
                            <p className="mt-3 truncate text-sm text-slate-300">
                              {qrCode.gallery_url}
                            </p>
                            <p className="mt-1 break-all text-xs text-slate-500">
                              Scans open {qrCode.target_url}
                            </p>
                          </div>
                          <div className="flex flex-wrap gap-2">
                            <button
                              type="button"
                              onClick={() => downloadQr(qrCode)}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 px-3 py-2 text-xs hover:bg-slate-800"
                            >
                              <Download className="h-3.5 w-3.5" /> PNG
                            </button>
                            <button
                              type="button"
                              onClick={() => copyGalleryLink(qrCode.gallery_url)}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 px-3 py-2 text-xs hover:bg-slate-800"
                            >
                              <Copy className="h-3.5 w-3.5" /> Copy link
                            </button>
                            <button
                              type="button"
                              onClick={() => regenerate(qrCode)}
                              disabled={saving}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/30 px-3 py-2 text-xs text-amber-200 hover:bg-amber-500/10 disabled:opacity-50"
                            >
                              <RefreshCw className="h-3.5 w-3.5" /> Regenerate
                            </button>
                            <button
                              type="button"
                              onClick={() => toggleActive(qrCode)}
                              disabled={saving}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 px-3 py-2 text-xs hover:bg-slate-800 disabled:opacity-50"
                            >
                              {qrCode.is_active ? (
                                <ToggleRight className="h-3.5 w-3.5" />
                              ) : (
                                <ToggleLeft className="h-3.5 w-3.5" />
                              )}
                              {qrCode.is_active ? "Deactivate" : "Activate"}
                            </button>
                            <button
                              type="button"
                              onClick={() => deleteQrCode(qrCode)}
                              disabled={saving}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/30 px-3 py-2 text-xs text-rose-200 hover:bg-rose-500/10 disabled:opacity-50"
                            >
                              <Trash2 className="h-3.5 w-3.5" /> Delete
                            </button>
                          </div>
                        </div>
                      </article>
                    ))}
                  </div>
                )}
              </section>
            </section>
          </>
        )}

        {event && selectedQr && previewUrls[selectedQr.id] && (
          <section className="printable-qr hidden" aria-hidden="true">
            {event.studio?.name && <p>{event.studio.name}</p>}
            <h1>{event.title}</h1>
            {event.event_date && <p>{event.event_date}</p>}
            <img src={previewUrls[selectedQr.id]} alt="" />
            <p>Scan to view event photos</p>
            <p>{selectedQr.gallery_url}</p>
          </section>
        )}
      </div>
    </DashboardLayout>
  );
}

export function QRRedirectPage() {
  const { qrToken } = useParams();
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    async function resolveCode() {
      try {
        const { data } = await apiClient.get(
          `/api/events/public/qr/${encodeURIComponent(qrToken)}/resolve/`,
        );
        if (!cancelled) {
          const separator = data.gallery_url.includes("?") ? "&" : "?";
          window.location.replace(
            `${data.gallery_url}${separator}qr=${encodeURIComponent(qrToken)}`,
          );
        }
      } catch (requestError) {
        if (!cancelled) {
          setError(
            requestError.response?.status === 404
              ? "This QR code is inactive or its gallery is unavailable."
              : "This QR code could not be opened. Please try again later.",
          );
        }
      }
    }
    resolveCode();
    return () => {
      cancelled = true;
    };
  }, [qrToken]);

  return (
    <main className="flex min-h-screen items-center justify-center bg-stone-950 px-5 text-center text-stone-100">
      <div className="max-w-md">
        {error ? (
          <>
            <QrCode className="mx-auto mb-4 h-10 w-10 text-amber-300" />
            <h1 className="text-xl font-semibold">Gallery unavailable</h1>
            <p role="alert" className="mt-2 text-sm text-stone-400">
              {error}
            </p>
          </>
        ) : (
          <>
            <LoaderCircle className="mx-auto mb-4 h-8 w-8 animate-spin text-amber-300" />
            <p className="text-sm text-stone-300">Opening event gallery...</p>
          </>
        )}
      </div>
    </main>
  );
}
