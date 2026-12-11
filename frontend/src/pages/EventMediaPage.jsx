import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Download,
  FileImage,
  Film,
  Image as ImageIcon,
  LoaderCircle,
  RotateCcw,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { Link, useParams } from "react-router-dom";
import DashboardLayout from "../components/DashboardLayout";
import apiClient from "../api/client";

const IMAGE_LIMIT = Number(import.meta.env.VITE_MEDIA_IMAGE_MAX_BYTES || 50 * 1024 * 1024);
const VIDEO_LIMIT = Number(import.meta.env.VITE_MEDIA_VIDEO_MAX_BYTES || 500 * 1024 * 1024);
const IMAGE_EXTENSIONS = ["jpg", "jpeg", "png", "webp"];
const VIDEO_EXTENSIONS = ["mp4", "mov"];
const MEDIA_FILTERS = [
  ["all", "All"],
  ["photos", "Photos"],
  ["videos", "Videos"],
  ["processing", "Processing"],
  ["failed", "Failed"],
];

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

function createClientFileId() {
  if (crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

function formatBytes(bytes) {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  const unit = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / 1024 ** unit).toFixed(unit ? 1 : 0)} ${units[unit]}`;
}

function formatDate(value) {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

function usePrivateBlob(url) {
  const [blobUrl, setBlobUrl] = useState("");
  const [loading, setLoading] = useState(Boolean(url));
  const [error, setError] = useState("");

  useEffect(() => {
    if (!url) {
      setBlobUrl("");
      setLoading(false);
      return undefined;
    }
    let active = true;
    let objectUrl = "";
    setBlobUrl("");
    setLoading(true);
    setError("");
    apiClient
      .get(url, { responseType: "blob" })
      .then(({ data }) => {
        if (!active) return;
        objectUrl = URL.createObjectURL(data);
        setBlobUrl(objectUrl);
      })
      .catch(() => {
        if (active) setError("Preview is unavailable.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [url]);

  return { blobUrl, loading, error };
}

function PrivateThumbnail({ asset }) {
  const { blobUrl, loading } = usePrivateBlob(asset.thumbnail_url);
  if (!asset.thumbnail_url || (!loading && !blobUrl)) {
    return (
      <div className="flex h-full items-center justify-center bg-slate-800 text-slate-500">
        {asset.media_type === "video" ? <Film className="h-10 w-10" /> : <ImageIcon className="h-10 w-10" />}
      </div>
    );
  }
  return blobUrl ? (
    <img className="h-full w-full object-cover" src={blobUrl} alt="" />
  ) : (
    <div className="flex h-full items-center justify-center bg-slate-800">
      <LoaderCircle className="h-6 w-6 animate-spin text-slate-500" />
    </div>
  );
}

function MediaPreview({ asset, onClose }) {
  const { blobUrl, loading, error } = usePrivateBlob(asset.file_url);
  useEffect(() => {
    function onKeyDown(event) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4" onClick={onClose}>
      <div
        className="relative max-h-[90vh] w-full max-w-5xl rounded-2xl border border-slate-700 bg-slate-950 p-3"
        onClick={(event) => event.stopPropagation()}
      >
        <button
          type="button"
          className="absolute right-4 top-4 z-10 rounded-full bg-slate-900 p-2 text-white hover:bg-slate-700"
          onClick={onClose}
          aria-label="Close preview"
        >
          <X className="h-5 w-5" />
        </button>
        <div className="flex min-h-64 max-h-[78vh] items-center justify-center overflow-hidden rounded-xl bg-black">
          {loading && <LoaderCircle className="h-8 w-8 animate-spin text-white" />}
          {error && <p className="text-sm text-rose-300">{error}</p>}
          {blobUrl && asset.media_type === "image" && (
            <img className="max-h-[78vh] max-w-full object-contain" src={blobUrl} alt={asset.original_filename} />
          )}
          {blobUrl && asset.media_type === "video" && (
            <video className="max-h-[78vh] max-w-full" src={blobUrl} controls autoPlay />
          )}
        </div>
        <p className="px-2 pt-3 text-sm text-slate-300">{asset.original_filename}</p>
      </div>
    </div>
  );
}

export default function EventMediaPage() {
  const { eventId } = useParams();
  const fileInput = useRef(null);
  const [event, setEvent] = useState(null);
  const [assets, setAssets] = useState([]);
  const [uploadFailures, setUploadFailures] = useState([]);
  const [overview, setOverview] = useState({});
  const [filter, setFilter] = useState("all");
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(1);
  const [includeArchived, setIncludeArchived] = useState(false);
  const [selected, setSelected] = useState(() => new Set());
  const [uploads, setUploads] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [preview, setPreview] = useState(null);

  const loadMedia = useCallback(async () => {
    setLoading(true);
    try {
      const { data } = await apiClient.get(`/api/events/${eventId}/media/`, {
        params: {
          filter,
          search: search || undefined,
          page,
          include_deleted: includeArchived ? "true" : undefined,
        },
      });
      setAssets(data.results);
      setUploadFailures(data.upload_failures || []);
      setOverview(data.overview);
      setPages(data.pages);
      setSelected(new Set());
      setError("");
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setLoading(false);
    }
  }, [eventId, filter, search, page, includeArchived]);

  useEffect(() => {
    let active = true;
    apiClient
      .get(`/api/events/${eventId}/`)
      .then(({ data }) => {
        if (active) setEvent(data);
      })
      .catch((requestError) => {
        if (active) setError(getErrorMessage(requestError));
      });
    return () => {
      active = false;
    };
  }, [eventId]);

  useEffect(() => {
    loadMedia();
  }, [loadMedia]);

  function updateUpload(clientFileId, values) {
    setUploads((current) =>
      current.map((upload) =>
        upload.clientFileId === clientFileId ? { ...upload, ...values } : upload
      )
    );
  }

  function validateFile(file) {
    const extension = file.name.split(".").pop()?.toLowerCase();
    if (IMAGE_EXTENSIONS.includes(extension)) {
      return file.size <= IMAGE_LIMIT ? "" : `File exceeds the ${formatBytes(IMAGE_LIMIT)} image limit.`;
    }
    if (VIDEO_EXTENSIONS.includes(extension)) {
      return file.size <= VIDEO_LIMIT ? "" : `File exceeds the ${formatBytes(VIDEO_LIMIT)} video limit.`;
    }
    return "Only JPG, JPEG, PNG, WEBP, MP4, and MOV files are supported.";
  }

  async function uploadFiles(filesToUpload) {
    const prepared = [...filesToUpload].map((file) => ({
      clientFileId: createClientFileId(),
      name: file.name,
      size: file.size,
      file,
      progress: 0,
      error: validateFile(file),
      status: validateFile(file) ? "failed" : "pending",
      batchId: "",
    }));
    setUploads((current) => [...prepared, ...current]);
    const valid = prepared.filter((upload) => !upload.error);
    if (!valid.length) return;

    setUploading(true);
    setError("");
    setNotice("");
    try {
      const { data: batch } = await apiClient.post(
        `/api/events/${eventId}/media/batches/`,
        {
          files: valid.map((upload) => ({
            client_file_id: upload.clientFileId,
            original_filename: upload.file.name,
          })),
        }
      );
      valid.forEach((upload) =>
        updateUpload(upload.clientFileId, { batchId: batch.id })
      );
      const records = new Map(
        batch.files.map((record) => [record.client_file_id, record])
      );
      let nextIndex = 0;
      async function worker() {
        while (nextIndex < valid.length) {
          const currentIndex = nextIndex++;
          const upload = valid[currentIndex];
          const record = records.get(upload.clientFileId);
          await uploadOne({ ...upload, batchId: batch.id, fileRecordId: record.id });
        }
      }
      await Promise.all(
        Array.from({ length: Math.min(3, valid.length) }, () => worker())
      );
      const { data: finalBatch } = await apiClient.post(
        `/api/media/batches/${batch.id}/complete/`
      );
      setNotice(
        `${finalBatch.successful_files} uploaded, ${finalBatch.failed_files} failed.`
      );
      await loadMedia();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setUploading(false);
    }
  }

  async function uploadOne(upload) {
    const formData = new FormData();
    formData.append("file", upload.file);
    updateUpload(upload.clientFileId, { status: "uploading", progress: 0, error: "" });
    try {
      await apiClient.post(
        `/api/media/batches/${upload.batchId}/files/${upload.clientFileId}/`,
        formData,
        {
          onUploadProgress: (progressEvent) => {
            const progress = progressEvent.total
              ? Math.round((progressEvent.loaded / progressEvent.total) * 100)
              : 0;
            updateUpload(upload.clientFileId, { progress });
          },
        }
      );
      updateUpload(upload.clientFileId, {
        status: "completed",
        progress: 100,
        file: null,
      });
    } catch (requestError) {
      updateUpload(upload.clientFileId, {
        status: "failed",
        error: getErrorMessage(requestError),
      });
    }
  }

  async function retryFailed() {
    const failed = uploads.filter(
      (upload) => upload.status === "failed" && upload.file && upload.batchId
    );
    if (!failed.length) return;
    setUploading(true);
    setError("");
    try {
      const byBatch = new Map();
      failed.forEach((upload) => {
        if (!byBatch.has(upload.batchId)) byBatch.set(upload.batchId, []);
        byBatch.get(upload.batchId).push(upload);
      });
      for (const [batchId, batchUploads] of byBatch) {
        await Promise.all(batchUploads.map((upload) => uploadOne(upload)));
        const { data: finalBatch } = await apiClient.post(
          `/api/media/batches/${batchId}/complete/`
        );
        setNotice(
          `${finalBatch.successful_files} uploaded, ${finalBatch.failed_files} failed.`
        );
      }
      await loadMedia();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setUploading(false);
    }
  }

  function toggleSelected(assetId) {
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(assetId)) next.delete(assetId);
      else next.add(assetId);
      return next;
    });
  }

  async function runBulkAction(action) {
    if (!selected.size) return;
    if (
      action === "archive" &&
      !window.confirm(
        `Delete ${selected.size} selected item${selected.size === 1 ? "" : "s"}? They will be hidden from the guest website and can be restored later.`,
      )
    ) {
      return;
    }
    setError("");
    try {
      const { data } = await apiClient.post(
        `/api/events/${eventId}/media/bulk/`,
        { action, media_ids: [...selected] }
      );
      setNotice(`${data.updated} item${data.updated === 1 ? "" : "s"} updated.`);
      await loadMedia();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    }
  }

  async function deleteAsset(asset) {
    if (
      !window.confirm(
        `Delete "${asset.original_filename}"? It will be hidden from the guest website and can be restored later.`,
      )
    ) {
      return;
    }
    setError("");
    setNotice("");
    try {
      await apiClient.delete(`/api/events/${eventId}/media/${asset.id}/`);
      if (preview?.id === asset.id) setPreview(null);
      setNotice("Media deleted and hidden from the guest website. You can restore it from archived media.");
      await loadMedia();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    }
  }

  async function downloadAsset(asset) {
    try {
      const { data } = await apiClient.get(asset.file_url, { responseType: "blob" });
      const url = URL.createObjectURL(data);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = asset.original_filename;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    }
  }

  const failedUploads = useMemo(
    () => uploads.filter((upload) => upload.status === "failed" || upload.status === "pending" && upload.error),
    [uploads]
  );
  const retryableUploads = uploads.filter(
    (upload) => upload.status === "failed" && upload.file && upload.batchId
  );
  const allCurrentSelected =
    assets.length > 0 && assets.every((asset) => selected.has(asset.id));

  return (
    <DashboardLayout
      title="Event media"
      subtitle={event?.title || "Upload and organize event photos and videos"}
      navItems={[
        { label: "Studio Profile", icon: ImageIcon, to: "/photographer" },
        { label: "Events", icon: FileImage, to: "/photographer/events" },
      ]}
    >
      <div className="mx-auto max-w-7xl space-y-6">
        <Link
          to={`/photographer/events/${eventId}`}
          className="inline-flex items-center gap-2 text-sm text-slate-400 hover:text-white"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to event
        </Link>
        {error && <Notice tone="error">{error}</Notice>}
        {notice && <Notice tone="success">{notice}</Notice>}

        <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard label="Total media" value={overview.total || 0} icon={ImageIcon} />
          <StatCard label="Photos" value={overview.photos || 0} icon={FileImage} />
          <StatCard label="Videos" value={overview.videos || 0} icon={Film} />
          <StatCard
            label="Storage used"
            value={formatBytes(overview.storage_used || 0)}
            icon={Download}
            detail={`${overview.pending || 0} processing · ${overview.failed || 0} media failed · ${overview.upload_failed || 0} uploads failed`}
          />
        </section>

        <section
          className={`rounded-2xl border border-dashed p-6 text-center transition sm:p-8 ${
            dragging
              ? "border-indigo-400 bg-indigo-500/10"
              : "border-slate-700 bg-slate-900/60"
          }`}
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault();
            setDragging(false);
            if (event.dataTransfer.files.length) uploadFiles(event.dataTransfer.files);
          }}
        >
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-500/10 text-indigo-300">
            <Upload className="h-6 w-6" />
          </div>
          <h2 className="mt-4 text-lg font-semibold text-white">Upload photos and videos</h2>
          <p className="mt-1 text-sm text-slate-400">
            Drop files here or choose multiple JPG, PNG, WEBP, MP4, and MOV files.
          </p>
          <button
            type="button"
            className="mt-4 rounded-xl bg-indigo-500 px-4 py-2.5 text-sm font-semibold text-white hover:bg-indigo-400 disabled:opacity-50"
            onClick={() => fileInput.current?.click()}
            disabled={uploading}
          >
            Browse files
          </button>
          <input
            ref={fileInput}
            className="sr-only"
            type="file"
            multiple
            accept=".jpg,.jpeg,.png,.webp,.mp4,.mov"
            onChange={(event) => {
              if (event.target.files?.length) uploadFiles(event.target.files);
              event.target.value = "";
            }}
          />
          <p className="mt-3 text-xs text-slate-500">
            Images up to {formatBytes(IMAGE_LIMIT)} · Videos up to {formatBytes(VIDEO_LIMIT)}
          </p>
        </section>

        {uploads.length > 0 && (
          <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4 sm:p-5">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="font-semibold text-white">Upload activity</h2>
                <p className="text-xs text-slate-400">
                  {uploads.filter((upload) => upload.status === "completed").length} complete · {failedUploads.length} failed
                </p>
              </div>
              {retryableUploads.length > 0 && (
                <button
                  type="button"
                  onClick={retryFailed}
                  disabled={uploading}
                  className="inline-flex items-center gap-2 rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-800 disabled:opacity-50"
                >
                  <RotateCcw className="h-4 w-4" />
                  Retry failed
                </button>
              )}
            </div>
            <div className="max-h-64 space-y-2 overflow-auto">
              {uploads.slice(0, 30).map((upload) => (
                <div key={upload.clientFileId} className="rounded-xl bg-slate-950/80 p-3">
                  <div className="flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm text-slate-200">{upload.name || "Uploaded file"}</p>
                      <p className="text-xs text-slate-500">{formatBytes(upload.size || 0)}</p>
                    </div>
                    <UploadStatus status={upload.status} error={upload.error} />
                  </div>
                  {upload.status === "uploading" && (
                    <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-800">
                      <div
                        className="h-full bg-indigo-400 transition-[width]"
                        style={{ width: `${upload.progress}%` }}
                      />
                    </div>
                  )}
                  {upload.error && <p className="mt-1 text-xs text-rose-300">{upload.error}</p>}
                </div>
              ))}
            </div>
          </section>
        )}

        <section className="space-y-4">
          <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-end">
            <div>
              <h2 className="text-xl font-semibold text-white">Media library</h2>
              <p className="mt-1 text-sm text-slate-400">
                {overview.total || 0} active files · {formatBytes(overview.storage_used || 0)} stored
              </p>
            </div>
            <form
              className="flex flex-wrap gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                setPage(1);
                setSearch(searchInput.trim());
              }}
            >
              <input
                className="rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white outline-none focus:border-indigo-400"
                value={searchInput}
                onChange={(event) => setSearchInput(event.target.value)}
                placeholder="Search filenames"
                aria-label="Search filenames"
              />
              <button className="rounded-xl border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-800">
                Search
              </button>
            </form>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-2">
              {MEDIA_FILTERS.map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  onClick={() => {
                    setFilter(value);
                    setPage(1);
                  }}
                  className={`rounded-full border px-3 py-1.5 text-sm ${
                    filter === value
                      ? "border-indigo-400 bg-indigo-500/10 text-indigo-200"
                      : "border-slate-700 text-slate-400 hover:text-white"
                  }`}
                >
                  {label}
                </button>
              ))}
              <label className="inline-flex items-center gap-2 rounded-full border border-slate-700 px-3 py-1.5 text-sm text-slate-400">
                <input
                  type="checkbox"
                  checked={includeArchived}
                  onChange={(event) => setIncludeArchived(event.target.checked)}
                />
                Show archived
              </label>
            </div>
            {selected.size > 0 && (
              <div className="flex flex-wrap gap-2">
                <span className="self-center text-xs text-slate-400">{selected.size} selected</span>
                {includeArchived ? (
                  <BulkButton onClick={() => runBulkAction("restore")} icon={RotateCcw}>Restore</BulkButton>
                ) : (
                  <>
                    <BulkButton onClick={() => runBulkAction("publish")} icon={CheckCircle2}>Publish</BulkButton>
                    <BulkButton onClick={() => runBulkAction("unpublish")} icon={X}>Unpublish</BulkButton>
                    <BulkButton onClick={() => runBulkAction("archive")} icon={Trash2}>Delete</BulkButton>
                  </>
                )}
              </div>
            )}
          </div>

          <div className="flex items-center gap-2 text-xs text-slate-500">
            <input
              type="checkbox"
              checked={allCurrentSelected}
              onChange={() =>
                setSelected(
                  allCurrentSelected
                    ? new Set()
                    : new Set(assets.map((asset) => asset.id))
                )
              }
              aria-label="Select all visible media"
            />
            Select all visible files
          </div>

          {loading ? (
            <div className="flex justify-center py-16">
              <LoaderCircle className="h-7 w-7 animate-spin text-indigo-300" />
            </div>
          ) : assets.length || uploadFailures.length ? (
            <div className="space-y-4">
              {assets.length > 0 && (
                <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
                  {assets.map((asset) => (
                    <article
                      key={asset.id}
                      className="overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/70"
                    >
                      <div className="relative aspect-[4/3] overflow-hidden bg-slate-800">
                        <button
                          type="button"
                          className="h-full w-full"
                          onClick={() => setPreview(asset)}
                          aria-label={`Preview ${asset.original_filename}`}
                        >
                          <PrivateThumbnail asset={asset} />
                        </button>
                        <input
                          type="checkbox"
                          className="absolute left-3 top-3 h-4 w-4 accent-indigo-500"
                          checked={selected.has(asset.id)}
                          onChange={() => toggleSelected(asset.id)}
                          aria-label={`Select ${asset.original_filename}`}
                        />
                        <span className="absolute right-3 top-3 rounded-full bg-slate-950/80 px-2 py-1 text-[10px] uppercase text-slate-200">
                          {asset.media_type}
                        </span>
                      </div>
                      <div className="space-y-3 p-3.5">
                        <div>
                          <p className="truncate text-sm font-medium text-white" title={asset.original_filename}>
                            {asset.original_filename}
                          </p>
                          <p className="mt-1 text-xs text-slate-500">
                            {formatBytes(asset.file_size)} · {asset.width && asset.height ? `${asset.width} × ${asset.height}` : asset.duration ? `${Math.round(asset.duration)} sec` : asset.processing_status}
                          </p>
                          <p className="mt-1 text-xs text-slate-500">{formatDate(asset.uploaded_at)}</p>
                        </div>
                        <div className="flex items-center justify-between gap-2 border-t border-slate-800 pt-2">
                          <span className="text-xs capitalize text-slate-400">
                            {asset.is_deleted ? "Archived" : asset.processing_status}
                            {asset.is_published ? " · Published" : ""}
                          </span>
                          <div className="flex gap-1">
                            <button
                              type="button"
                              className="rounded-lg p-2 text-slate-400 hover:bg-slate-800 hover:text-white"
                              onClick={() => setPreview(asset)}
                              aria-label="Preview media"
                            >
                              <ImageIcon className="h-4 w-4" />
                            </button>
                            <button
                              type="button"
                              className="rounded-lg p-2 text-slate-400 hover:bg-slate-800 hover:text-white"
                              onClick={() => downloadAsset(asset)}
                              aria-label="Download media"
                            >
                              <Download className="h-4 w-4" />
                            </button>
                            {!asset.is_deleted && (
                              <button
                                type="button"
                                className="rounded-lg p-2 text-rose-300 hover:bg-rose-500/10 hover:text-rose-200"
                                onClick={() => deleteAsset(asset)}
                                aria-label={`Delete ${asset.original_filename}`}
                              >
                                <Trash2 className="h-4 w-4" />
                              </button>
                            )}
                          </div>
                        </div>
                      </div>
                    </article>
                  ))}
                </div>
              )}
              {uploadFailures.length > 0 && (
                <div className="space-y-3">
                  <h3 className="font-medium text-white">Failed uploads</h3>
                  {uploadFailures.map((failure) => (
                    <article
                      key={failure.id}
                      className="flex items-start gap-3 rounded-xl border border-rose-500/20 bg-rose-500/5 p-4"
                    >
                      <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-300" />
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium text-white">
                          {failure.original_filename}
                        </p>
                        <p className="mt-1 text-sm text-rose-200">
                          {failure.error_message || "The upload failed. Try uploading this file again."}
                        </p>
                      </div>
                    </article>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div className="rounded-2xl border border-slate-800 bg-slate-900/50 px-6 py-14 text-center">
              <ImageIcon className="mx-auto h-10 w-10 text-slate-600" />
              <p className="mt-3 font-medium text-white">No media found</p>
              <p className="mt-1 text-sm text-slate-400">Upload photos or videos to this event to get started.</p>
            </div>
          )}
          {pages > 1 && (
            <div className="flex items-center justify-center gap-4">
              <button
                type="button"
                className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-300 disabled:opacity-40"
                disabled={page <= 1}
                onClick={() => setPage((value) => value - 1)}
              >
                Previous
              </button>
              <span className="text-sm text-slate-400">Page {page} of {pages}</span>
              <button
                type="button"
                className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-300 disabled:opacity-40"
                disabled={page >= pages}
                onClick={() => setPage((value) => value + 1)}
              >
                Next
              </button>
            </div>
          )}
        </section>
      </div>
      {preview && <MediaPreview asset={preview} onClose={() => setPreview(null)} />}
    </DashboardLayout>
  );
}

function StatCard({ label, value, icon: Icon, detail }) {
  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
      <div className="flex items-center justify-between">
        <p className="text-sm text-slate-400">{label}</p>
        <Icon className="h-4 w-4 text-indigo-300" />
      </div>
      <p className="mt-2 text-2xl font-semibold text-white">{value}</p>
      {detail && <p className="mt-1 text-xs text-slate-500">{detail}</p>}
    </div>
  );
}

function Notice({ tone, children }) {
  const isError = tone === "error";
  const Icon = isError ? AlertCircle : CheckCircle2;
  return (
    <div className={`flex items-start gap-2 rounded-xl border p-3 text-sm ${
      isError
        ? "border-rose-500/30 bg-rose-500/10 text-rose-200"
        : "border-emerald-500/30 bg-emerald-500/10 text-emerald-200"
    }`}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" />
      <span>{children}</span>
    </div>
  );
}

function UploadStatus({ status, error }) {
  if (status === "completed") {
    return <span className="text-xs text-emerald-300">Complete</span>;
  }
  if (status === "uploading") {
    return <span className="text-xs text-indigo-300">Uploading</span>;
  }
  if (status === "failed" || error) {
    return <span className="text-xs text-rose-300">Failed</span>;
  }
  return <span className="text-xs text-slate-500">Queued</span>;
}

function BulkButton({ onClick, icon: Icon, children }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
    >
      <Icon className="h-3.5 w-3.5" />
      {children}
    </button>
  );
}
