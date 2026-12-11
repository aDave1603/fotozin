import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  Check,
  Eye,
  EyeOff,
  LoaderCircle,
  RefreshCw,
  Shield,
  UsersRound,
  X,
} from "lucide-react";
import { Link, useParams } from "react-router-dom";
import DashboardLayout from "../components/DashboardLayout";
import apiClient from "../api/client";

function getErrorMessage(error) {
  const data = error.response?.data;
  if (typeof data === "string") return data;
  if (data?.detail) return data.detail;
  if (data && typeof data === "object") {
    return Object.entries(data)
      .map(([field, messages]) =>
        `${field}: ${Array.isArray(messages) ? messages.join(", ") : messages}`
      )
      .join(" ");
  }
  return "The request could not be completed. Please try again.";
}

function DashboardFrame({ children }) {
  const { eventId } = useParams();
  return (
    <DashboardLayout
      title="People and face groups"
      subtitle="Event-scoped, local face processing"
      navItems={[
        { label: "Studio Profile", icon: Shield, to: "/photographer" },
        { label: "Events", icon: UsersRound, to: "/photographer/events", active: true },
        { label: "People", icon: UsersRound, to: `/photographer/events/${eventId}/people` },
      ]}
    >
      {children}
    </DashboardLayout>
  );
}

export default function EventAiPage() {
  const { eventId } = useParams();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [attested, setAttested] = useState(false);
  const [selectedGroups, setSelectedGroups] = useState([]);

  const loadData = useCallback(async (showLoading = false) => {
    if (showLoading) setLoading(true);
    try {
      const { data: response } = await apiClient.get(
        `/api/events/${eventId}/face-processing/`
      );
      setData(response);
      setError("");
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      if (showLoading) setLoading(false);
    }
  }, [eventId]);

  useEffect(() => {
    loadData(true);
  }, [loadData]);

  const hasRunningJob = useMemo(
    () => data?.jobs?.some((job) => ["queued", "processing"].includes(job.status)),
    [data?.jobs]
  );

  useEffect(() => {
    if (!hasRunningJob) return undefined;
    const timer = window.setInterval(() => loadData(false), 4000);
    return () => window.clearInterval(timer);
  }, [hasRunningJob, loadData]);

  async function confirmConsent() {
    setSaving(true);
    setError("");
    setNotice("");
    try {
      await apiClient.post(
        `/api/events/${eventId}/face-processing/consent/`,
        { acknowledged: true }
      );
      setAttested(false);
      setNotice("Face processing is enabled for this event.");
      await loadData(false);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  }

  async function revokeConsent() {
    if (
      !window.confirm(
        "Withdraw the event attestation and permanently remove stored face features and people groups?"
      )
    ) return;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      await apiClient.delete(`/api/events/${eventId}/face-processing/consent/`);
      setSelectedGroups([]);
      setNotice("Face processing was disabled and stored face data was removed.");
      await loadData(false);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  }

  async function queueRemaining() {
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const { data: response } = await apiClient.post(
        `/api/events/${eventId}/face-processing/`,
        {}
      );
      setNotice(
        response.queued_photos
          ? `${response.queued_photos} image(s) added to the processing queue.`
          : "There are no unprocessed images to queue."
      );
      await loadData(false);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  }

  async function retryNoFacePhotos() {
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const { data: response } = await apiClient.post(
        `/api/events/${eventId}/face-processing/`,
        { retry_no_faces: true }
      );
      setNotice(
        response.queued_photos
          ? `${response.queued_photos} completed image(s) with no detected faces added to the retry queue.`
          : "No completed no-face images are eligible for retry. Each image can be retried once."
      );
      await loadData(false);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  }

  async function runJobAction(jobId, action) {
    setSaving(true);
    setError("");
    try {
      await apiClient.post(`/api/ai-processing/jobs/${jobId}/${action}/`, {});
      setNotice(action === "retry" ? "Failed images queued for retry." : "Job cancelled.");
      await loadData(false);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  }

  async function updateGroup(groupId, payload, successMessage) {
    setSaving(true);
    setError("");
    try {
      await apiClient.patch(
        `/api/events/${eventId}/people/${groupId}/`,
        payload
      );
      setNotice(successMessage);
      await loadData(false);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  }

  async function moveFace(sourceGroupId, faceId, destinationGroupId) {
    setSaving(true);
    setError("");
    try {
      if (destinationGroupId) {
        await apiClient.post(
          `/api/events/${eventId}/people/${destinationGroupId}/faces/${faceId}/`,
          {}
        );
      } else {
        await apiClient.delete(
          `/api/events/${eventId}/people/${sourceGroupId}/faces/${faceId}/`
        );
      }
      setNotice(destinationGroupId ? "Face moved to another group." : "Face removed from its group.");
      await loadData(false);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  }

  async function splitGroup(groupId, faceIds) {
    setSaving(true);
    setError("");
    try {
      await apiClient.post(
        `/api/events/${eventId}/people/${groupId}/split/`,
        { detected_face_ids: faceIds }
      );
      setNotice(`${faceIds.length} face(s) split into a new group.`);
      await loadData(false);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  }

  async function mergeGroups() {
    if (selectedGroups.length < 2) return;
    const [targetGroupId, ...sourceGroupIds] = selectedGroups;
    setSaving(true);
    setError("");
    try {
      await apiClient.post(`/api/events/${eventId}/people/merge/`, {
        target_group_id: targetGroupId,
        source_group_ids: sourceGroupIds,
      });
      setSelectedGroups([]);
      setNotice(`${selectedGroups.length} groups merged.`);
      await loadData(false);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  }

  function toggleGroupSelection(groupId) {
    setSelectedGroups((current) =>
      current.includes(groupId)
        ? current.filter((value) => value !== groupId)
        : [...current, groupId]
    );
  }

  if (loading) {
    return (
      <DashboardFrame>
        <div className="mx-auto max-w-6xl py-16 text-center text-slate-400">
          <LoaderCircle className="mx-auto h-7 w-7 animate-spin" />
          <p className="mt-3">Loading face-processing status...</p>
        </div>
      </DashboardFrame>
    );
  }

  const overview = data?.overview || {};
  const consentActive = Boolean(data?.consent?.is_active);

  return (
    <DashboardFrame>
      <div className="mx-auto max-w-6xl space-y-6">
        <Link
          to={`/photographer/events/${eventId}`}
          className="inline-flex items-center gap-2 text-sm text-slate-400 hover:text-white"
        >
          <ArrowLeft className="h-4 w-4" /> Back to event
        </Link>

        {error && <Notice tone="error">{error}</Notice>}
        {notice && <Notice tone="success">{notice}</Notice>}

        <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
          <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
            <div>
              <h2 className="text-lg font-semibold text-white">Face processing & consent</h2>
              <p className="mt-1 max-w-3xl text-sm text-slate-400">
                Images are analyzed locally using YuNet and SFace. Processing is event-scoped;
                facial features are encrypted at rest and never included in API responses.
                This attestation is an operational safeguard, not legal advice.
              </p>
            </div>
            {consentActive ? (
              <button
                type="button"
                disabled={saving}
                onClick={revokeConsent}
                className="rounded-xl border border-rose-500/30 px-4 py-2.5 text-sm font-semibold text-rose-200 hover:bg-rose-500/10 disabled:opacity-50"
              >
                Withdraw & remove face data
              </button>
            ) : null}
          </div>
          {!consentActive ? (
            <div className="mt-5 rounded-xl border border-amber-500/20 bg-amber-500/5 p-4">
              <label className="flex items-start gap-3 text-sm text-slate-200">
                <input
                  type="checkbox"
                  checked={attested}
                  onChange={(event) => setAttested(event.target.checked)}
                  className="mt-1 h-4 w-4 accent-indigo-500"
                />
                <span>
                  I confirm that required notice and authorization have been obtained for face
                  processing in this event, including appropriate authorization where minors
                  appear.
                </span>
              </label>
              <button
                type="button"
                disabled={!attested || saving}
                onClick={confirmConsent}
                className="mt-4 inline-flex items-center gap-2 rounded-xl bg-indigo-500 px-4 py-2.5 text-sm font-semibold text-white hover:bg-indigo-400 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {saving ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Check className="h-4 w-4" />}
                Confirm and enable this event
              </button>
              <p className="mt-3 text-xs text-slate-500">
                India is the configured jurisdiction; obtain local legal review before using this feature.
              </p>
            </div>
          ) : (
            <div className="mt-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-500/20 bg-emerald-500/5 p-4">
              <div>
                <p className="text-sm font-medium text-emerald-200">Attestation active</p>
                <p className="mt-1 text-xs text-slate-400">
                  Notice version {data.consent.notice_version}; biometric retention is {data.retention_days} days after gallery expiry, or event date if no expiry is set.
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={saving}
                  onClick={queueRemaining}
                  className="inline-flex items-center gap-2 rounded-xl border border-indigo-400/30 px-4 py-2.5 text-sm font-semibold text-indigo-200 hover:bg-indigo-500/10 disabled:opacity-50"
                >
                  <RefreshCw className="h-4 w-4" /> Process remaining images
                </button>
                <button
                  type="button"
                  disabled={saving}
                  onClick={retryNoFacePhotos}
                  className="inline-flex items-center gap-2 rounded-xl border border-slate-700 px-4 py-2.5 text-sm font-semibold text-slate-200 hover:bg-slate-800 disabled:opacity-50"
                >
                  <RefreshCw className="h-4 w-4" /> Retry images with no detected faces
                </button>
              </div>
            </div>
          )}
          <p className="mt-4 text-xs text-slate-500">
            People display in the guest gallery is controlled separately by the event&apos;s “Enable People section” setting.
          </p>
        </section>

        <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <StatCard label="Eligible images" value={overview.total || 0} />
          <StatCard label="Processed" value={overview.processed || 0} />
          <StatCard label="Queued / processing" value={overview.pending || 0} />
          <StatCard label="Failed images" value={overview.failed || 0} />
        </section>

        <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="mb-4 flex items-center justify-between gap-3">
            <div>
              <h2 className="font-semibold text-white">Processing jobs</h2>
              <p className="mt-1 text-xs text-slate-400">
                Pipeline: {data?.pipeline_version || "Not configured"} · Run the local worker to process queued jobs.
              </p>
            </div>
            {hasRunningJob && <span className="text-xs text-indigo-300">Refreshing progress...</span>}
          </div>
          {data?.jobs?.length ? (
            <div className="space-y-3">
              {data.jobs.map((job) => (
                <JobCard
                  key={job.id}
                  job={job}
                  saving={saving}
                  onAction={runJobAction}
                />
              ))}
            </div>
          ) : (
            <p className="text-sm text-slate-400">No face-processing jobs have been created.</p>
          )}
        </section>

        <section className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold text-white">People groups</h2>
              <p className="mt-1 text-sm text-slate-400">
                Review uncertain matches and correct groups before enabling guest display.
                Ambiguous matches are left unassigned.
              </p>
            </div>
            {selectedGroups.length > 1 && (
              <button
                type="button"
                disabled={saving}
                onClick={mergeGroups}
                className="rounded-xl border border-indigo-400/30 px-4 py-2 text-sm font-semibold text-indigo-200 hover:bg-indigo-500/10 disabled:opacity-50"
              >
                Merge selected ({selectedGroups.length})
              </button>
            )}
          </div>
          {data?.groups?.length ? (
            <div className="grid gap-4 lg:grid-cols-2">
              {data.groups.map((group, index) => (
                <PersonGroupCard
                  key={group.id}
                  eventId={eventId}
                  group={group}
                  groupNumber={index + 1}
                  allGroups={data.groups}
                  selected={selectedGroups.includes(group.id)}
                  saving={saving}
                  onSelect={() => toggleGroupSelection(group.id)}
                  onUpdate={updateGroup}
                  onMoveFace={moveFace}
                  onSplit={splitGroup}
                  onError={setError}
                />
              ))}
            </div>
          ) : (
            <div className="rounded-2xl border border-dashed border-slate-700 bg-slate-900/40 p-8 text-center">
              <UsersRound className="mx-auto h-8 w-8 text-slate-500" />
              <p className="mt-3 font-medium text-white">No groups yet</p>
              <p className="mt-1 text-sm text-slate-400">
                Once consent is active, upload images and run the worker to detect and group faces.
              </p>
            </div>
          )}
        </section>
      </div>
    </DashboardFrame>
  );
}

function JobCard({ job, saving, onAction }) {
  const finished = ["completed", "failed", "partially_failed", "cancelled"].includes(job.status);
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-950/50 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-sm font-medium capitalize text-white">
            {job.status.replaceAll("_", " ")} · {job.completed_photos}/{job.total_photos} images
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {job.detected_faces} faces detected · {job.failed_photos} failed · {job.pipeline_version}
          </p>
          {job.error_message && <p className="mt-2 text-xs text-amber-300">{job.error_message}</p>}
        </div>
        <div className="flex gap-2">
          {job.failed_photos > 0 && (
            <button
              type="button"
              disabled={saving}
              onClick={() => onAction(job.id, "retry")}
              className="rounded-lg border border-indigo-400/30 px-3 py-1.5 text-xs text-indigo-200 hover:bg-indigo-500/10 disabled:opacity-50"
            >
              Retry failed
            </button>
          )}
          {!finished && (
            <button
              type="button"
              disabled={saving}
              onClick={() => onAction(job.id, "cancel")}
              className="rounded-lg border border-rose-500/30 px-3 py-1.5 text-xs text-rose-200 hover:bg-rose-500/10 disabled:opacity-50"
            >
              Cancel
            </button>
          )}
        </div>
      </div>
      <div className="mt-3 h-2 overflow-hidden rounded-full bg-slate-800">
        <div
          className="h-full rounded-full bg-indigo-500 transition-all"
          style={{ width: `${job.progress_percent}%` }}
        />
      </div>
      {job.photo_items?.some((item) => item.status === "failed") && (
        <ul className="mt-3 space-y-1 text-xs text-slate-400">
          {job.photo_items
            .filter((item) => item.status === "failed")
            .map((item) => (
              <li key={item.id}>
                {item.original_filename}: {item.error_message}
              </li>
            ))}
        </ul>
      )}
    </div>
  );
}

function PersonGroupCard({
  eventId,
  group,
  groupNumber,
  allGroups,
  selected,
  saving,
  onSelect,
  onUpdate,
  onMoveFace,
  onSplit,
  onError,
}) {
  const [name, setName] = useState(group.display_name || "");
  const [selectedFaces, setSelectedFaces] = useState([]);
  useEffect(() => {
    setName(group.display_name || "");
  }, [group.display_name]);

  function toggleFace(faceId) {
    setSelectedFaces((current) =>
      current.includes(faceId)
        ? current.filter((value) => value !== faceId)
        : [...current, faceId]
    );
  }

  async function move(faceId, destinationId) {
    try {
      await onMoveFace(group.id, faceId, destinationId);
    } catch (requestError) {
      onError(getErrorMessage(requestError));
    }
  }

  return (
    <article className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
      <div className="flex items-start justify-between gap-3">
        <label className="flex min-w-0 items-start gap-3">
          <input
            type="checkbox"
            checked={selected}
            onChange={onSelect}
            className="mt-1 h-4 w-4 accent-indigo-500"
            aria-label={`Select group ${groupNumber} for merging`}
          />
          <div className="min-w-0">
            <p className="truncate font-semibold text-white">
              {group.display_name || `Person group ${groupNumber}`}
            </p>
            <p className="mt-1 text-xs text-slate-400">
              {group.face_count} detection(s) · {group.is_confirmed ? "Photographer reviewed" : "Auto-grouped"}
              {group.is_hidden ? " · Hidden" : ""}
            </p>
          </div>
        </label>
        <button
          type="button"
          disabled={saving}
          onClick={() =>
            onUpdate(
              group.id,
              { is_hidden: !group.is_hidden },
              group.is_hidden ? "People group restored." : "People group hidden."
            )
          }
          className="rounded-lg border border-slate-700 p-2 text-slate-300 hover:bg-slate-800 disabled:opacity-50"
          aria-label={group.is_hidden ? "Restore group" : "Hide group"}
        >
          {group.is_hidden ? <Eye className="h-4 w-4" /> : <EyeOff className="h-4 w-4" />}
        </button>
      </div>

      <div className="mt-4 flex gap-2">
        <input
          value={name}
          onChange={(event) => setName(event.target.value)}
          maxLength={120}
          placeholder={`Name group ${groupNumber}`}
          className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white outline-none focus:border-indigo-400"
        />
        <button
          type="button"
          disabled={saving || name === (group.display_name || "")}
          onClick={() => onUpdate(group.id, { display_name: name }, "Group name saved.")}
          className="rounded-lg bg-indigo-500 px-3 py-2 text-sm font-medium text-white hover:bg-indigo-400 disabled:opacity-50"
        >
          Save
        </button>
      </div>

      {group.faces?.length ? (
        <div className="mt-4 grid grid-cols-3 gap-2 sm:grid-cols-4">
          {group.faces.map((face) => (
            <div key={face.id} className="group relative overflow-hidden rounded-lg border border-slate-800 bg-slate-950">
              <PrivateFacePreview url={face.thumbnail_url} />
              <label className="absolute left-1 top-1 rounded bg-slate-950/80 p-1">
                <input
                  type="checkbox"
                  checked={selectedFaces.includes(face.id)}
                  onChange={() => toggleFace(face.id)}
                  aria-label={`Select face in ${face.original_filename}`}
                  className="h-3.5 w-3.5 accent-indigo-500"
                />
              </label>
              <div className="space-y-1 p-1.5">
                <p className="truncate text-[10px] text-slate-400" title={face.original_filename}>
                  {face.original_filename}
                </p>
                <button
                  type="button"
                  onClick={() =>
                    onUpdate(
                      group.id,
                      { cover_face_id: face.id },
                      "Group cover face updated."
                    )
                  }
                  className="w-full truncate rounded bg-slate-800 px-1.5 py-1 text-[10px] text-slate-300 hover:bg-slate-700"
                >
                  {group.cover_face_id === face.id ? "Cover face" : "Set as cover"}
                </button>
                <select
                  defaultValue=""
                  onChange={(event) => {
                    if (event.target.value) move(face.id, event.target.value);
                    event.target.value = "";
                  }}
                  className="w-full rounded bg-slate-800 px-1.5 py-1 text-[10px] text-slate-300"
                  aria-label={`Move face from ${group.display_name || `group ${groupNumber}`}`}
                >
                  <option value="">Move to group...</option>
                  {allGroups
                    .filter((candidate) => candidate.id !== group.id)
                    .map((candidate) => (
                      <option key={candidate.id} value={candidate.id}>
                        {candidate.display_name || `Group ${candidate.id.slice(0, 6)}`}
                      </option>
                    ))}
                </select>
                <button
                  type="button"
                  onClick={() => move(face.id, "")}
                  className="w-full rounded bg-rose-950/60 px-1.5 py-1 text-[10px] text-rose-200 hover:bg-rose-900/70"
                >
                  Remove from group
                </button>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <p className="mt-4 text-sm text-slate-500">This group has no assigned faces.</p>
      )}
      {selectedFaces.length > 0 && (
        <button
          type="button"
          disabled={saving}
          onClick={() => {
            onSplit(group.id, selectedFaces);
            setSelectedFaces([]);
          }}
          className="mt-4 rounded-lg border border-violet-400/30 px-3 py-2 text-xs font-medium text-violet-200 hover:bg-violet-500/10 disabled:opacity-50"
        >
          Split selected faces ({selectedFaces.length})
        </button>
      )}
    </article>
  );
}

function PrivateFacePreview({ url }) {
  const [imageUrl, setImageUrl] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    let objectUrl = "";
    setLoading(true);
    apiClient
      .get(url, { responseType: "blob" })
      .then(({ data }) => {
        if (!active) return;
        objectUrl = URL.createObjectURL(data);
        setImageUrl(objectUrl);
      })
      .catch(() => {
        if (active) setImageUrl("");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [url]);

  if (!imageUrl) {
    return (
      <div className="flex aspect-square items-center justify-center bg-slate-800 text-slate-500">
        {loading ? <LoaderCircle className="h-5 w-5 animate-spin" /> : <UsersRound className="h-5 w-5" />}
      </div>
    );
  }
  return <img src={imageUrl} alt="Face preview" className="aspect-square w-full object-cover" />;
}

function StatCard({ label, value }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
      <p className="text-xs text-slate-400">{label}</p>
      <p className="mt-2 text-2xl font-semibold text-white">{value}</p>
    </div>
  );
}

function Notice({ tone, children }) {
  const classes =
    tone === "error"
      ? "border-rose-500/30 bg-rose-500/10 text-rose-200"
      : "border-emerald-500/30 bg-emerald-500/10 text-emerald-200";
  const Icon = tone === "error" ? X : Check;
  return (
    <div className={`flex items-start gap-2 rounded-xl border px-4 py-3 text-sm ${classes}`}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" />
      <span>{children}</span>
    </div>
  );
}
