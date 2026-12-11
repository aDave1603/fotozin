import { useCallback, useEffect, useState } from "react";
import {
  ArrowLeft,
  Check,
  ChevronLeft,
  ChevronRight,
  Eye,
  EyeOff,
  Image as ImageIcon,
  LoaderCircle,
  Merge,
  Search,
  Shield,
  UserRound,
  UsersRound,
  X,
} from "lucide-react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import DashboardLayout from "../components/DashboardLayout";
import apiClient from "../api/client";

const inputClass =
  "w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-white outline-none focus:border-indigo-400";
const cardClass = "rounded-2xl border border-slate-800 bg-slate-900/70";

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

async function fetchAllEventGroups(eventId) {
  const groups = [];
  let page = 1;
  while (true) {
    const { data } = await apiClient.get(`/api/events/${eventId}/people/`, {
      params: { page, page_size: 100, ordering: "name" },
    });
    groups.push(...(data.results || []));
    if (!data.next) return groups;
    page += 1;
  }
}

function Frame({ eventId, children }) {
  const base = `/photographer/events/${eventId}/people`;
  return (
    <DashboardLayout
      title="People"
      subtitle="Review and organize event face groups"
      navItems={[
        { label: "Studio Profile", icon: Shield, to: "/photographer" },
        { label: "Events", icon: UsersRound, to: "/photographer/events", active: true },
      ]}
    >
      <div className="mx-auto max-w-7xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link
            to={`/photographer/events/${eventId}`}
            className="inline-flex items-center gap-2 text-sm text-slate-400 hover:text-white"
          >
            <ArrowLeft className="h-4 w-4" /> Back to event
          </Link>
          <div className="flex flex-wrap gap-2">
            <Link
              to={base}
              className="rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-200 hover:bg-slate-800"
            >
              People groups
            </Link>
            <Link
              to={`${base}/unassigned`}
              className="rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-200 hover:bg-slate-800"
            >
              Unassigned faces
            </Link>
            <Link
              to={`${base}/processing`}
              className="rounded-lg border border-indigo-400/30 px-3 py-2 text-xs text-indigo-200 hover:bg-indigo-500/10"
            >
              AI processing
            </Link>
          </div>
        </div>
        {children}
      </div>
    </DashboardLayout>
  );
}

export default function EventPeoplePage() {
  const { eventId, groupId } = useParams();
  const location = useLocation();
  const isUnassigned = location.pathname.endsWith("/unassigned");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [ordering, setOrdering] = useState("updated");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState([]);
  const [mergeTarget, setMergeTarget] = useState("");
  const [unassigned, setUnassigned] = useState(null);
  const [unassignedPage, setUnassignedPage] = useState(1);
  const [noFacePhotoPage, setNoFacePhotoPage] = useState(1);
  const [unassignedPhoto, setUnassignedPhoto] = useState(null);
  const [selectedFaces, setSelectedFaces] = useState([]);
  const [groupsForActions, setGroupsForActions] = useState([]);
  const [assignTarget, setAssignTarget] = useState("");

  const loadGroups = useCallback(async () => {
    const params = { page, page_size: 24, ordering };
    if (search.trim()) params.search = search.trim();
    if (statusFilter) params.status = statusFilter;
    const { data: response } = await apiClient.get(
      `/api/events/${eventId}/people/`,
      { params }
    );
    setData(response);
  }, [eventId, ordering, page, search, statusFilter]);

  const loadUnassigned = useCallback(async () => {
    const { data: response } = await apiClient.get(
      `/api/events/${eventId}/people/unassigned/`,
      {
        params: {
          page: unassignedPage,
          page_size: 48,
          photo_page: noFacePhotoPage,
          photo_page_size: 24,
        },
      }
    );
    setUnassigned(response);
  }, [eventId, noFacePhotoPage, unassignedPage]);

  useEffect(() => {
    if (groupId) return undefined;
    let active = true;
    setLoading(true);
    const load = isUnassigned ? loadUnassigned : loadGroups;
    load()
      .then(() => {
        if (active) setError("");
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
  }, [groupId, isUnassigned, loadGroups, loadUnassigned]);

  useEffect(() => {
    setSelected([]);
    setSelectedFaces([]);
    setPage(1);
    setUnassignedPage(1);
    setNoFacePhotoPage(1);
  }, [search, statusFilter, ordering, isUnassigned]);

  useEffect(() => {
    let active = true;
    fetchAllEventGroups(eventId)
      .then((response) => {
        if (active) setGroupsForActions(response);
      })
      .catch(() => {
        if (active) setError("Could not load person groups for assignment.");
      });
    return () => {
      active = false;
    };
  }, [eventId]);

  async function runBulkAction(action) {
    if (!selected.length) return;
    const labels = {
      confirm: "Confirm the selected groups?",
      mark_review: "Mark the selected groups as needing review?",
      hide: "Hide the selected groups?",
      restore: "Restore the selected groups?",
    };
    if (!window.confirm(labels[action])) return;
    setError("");
    setNotice("");
    try {
      await apiClient.post(`/api/events/${eventId}/people/bulk/`, {
        group_ids: selected,
        action,
      });
      setSelected([]);
      setNotice(`Updated ${selected.length} group(s).`);
      await loadGroups();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    }
  }

  async function mergeSelected() {
    const target = selected.includes(mergeTarget) ? mergeTarget : selected[0];
    const sources = selected.filter((id) => id !== target);
    if (!target || !sources.length) return;
    if (!window.confirm(`Merge ${sources.length} group(s) into the selected group?`)) return;
    setError("");
    setNotice("");
    try {
      await apiClient.post(`/api/events/${eventId}/people/merge/`, {
        target_group_id: target,
        source_group_ids: sources,
      });
      setSelected([]);
      setNotice("Groups merged. The selected group was kept.");
      await loadGroups();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    }
  }

  async function assignUnassigned(createNew = false) {
    if (!selectedFaces.length) return;
    const displayName = createNew ? window.prompt("Name this person (optional):", "") : "";
    if (createNew && displayName === null) return;
    if (!window.confirm(`Assign ${selectedFaces.length} selected face(s)?`)) return;
    setError("");
    setNotice("");
    try {
      await apiClient.post(`/api/events/${eventId}/people/assign/`, {
        detected_face_ids: selectedFaces,
        ...(createNew
          ? { display_name: displayName }
          : { group_id: assignTarget }),
      });
      setSelectedFaces([]);
      setNotice(
        createNew
          ? "A new person group was created from the selected faces."
          : "Selected faces were assigned to the person group."
      );
      await loadUnassigned();
      await loadGroups();
      setGroupsForActions(await fetchAllEventGroups(eventId));
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    }
  }

  if (groupId) {
    return (
      <GroupDetailPage
        eventId={eventId}
        groupId={groupId}
        onError={setError}
        onNotice={setNotice}
        error={error}
        notice={notice}
        groups={groupsForActions}
      />
    );
  }

  if (isUnassigned) {
    return (
      <Frame eventId={eventId}>
        <Feedback error={error} notice={notice} />
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="text-xl font-semibold text-white">Unassigned faces</h2>
            <p className="mt-1 text-sm text-slate-400">
              Ambiguous detections remain here until you choose to organize them.
            </p>
          </div>
          <span className="text-sm text-slate-400">
            {unassigned?.count ?? 0} unassigned
          </span>
        </div>
        {selectedFaces.length > 0 && (
          <section className={`${cardClass} flex flex-wrap items-center gap-3 p-4`}>
            <span className="text-sm text-white">{selectedFaces.length} selected</span>
            <select
              className={`${inputClass} max-w-xs`}
              value={assignTarget}
              onChange={(event) => setAssignTarget(event.target.value)}
            >
              <option value="">Choose an existing person...</option>
              {groupsForActions.map((group) => (
                <option key={group.id} value={group.id}>
                  {group.person_name}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={!assignTarget}
              onClick={() => assignUnassigned(false)}
              className="rounded-lg bg-indigo-500 px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
            >
              Assign selected
            </button>
            <button
              type="button"
              onClick={() => assignUnassigned(true)}
              className="rounded-lg border border-indigo-400/30 px-3 py-2 text-sm text-indigo-200 hover:bg-indigo-500/10"
            >
              Create person group
            </button>
            <button
              type="button"
              onClick={() => setSelectedFaces([])}
              className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-300"
            >
              Clear selection
            </button>
          </section>
        )}
        {unassignedPhoto && (
          <PhotoModal
            eventId={eventId}
            photo={unassignedPhoto}
            groups={groupsForActions}
            onClose={() => setUnassignedPhoto(null)}
            onChanged={async (message) => {
              if (message) setNotice(message);
              await loadUnassigned();
              const { data: refreshed } = await apiClient.get(
                `/api/events/${eventId}/people/photos/${unassignedPhoto.id}/`
              );
              setUnassignedPhoto(refreshed);
            }}
          />
        )}
        {loading ? (
          <LoadingState />
        ) : (
          <div className="space-y-6">
            {unassigned?.results?.length ? (
              <>
                <div className="grid gap-3 grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 xl:grid-cols-6">
                  {unassigned.results.map((face) => (
                    <article key={face.id} className={`${cardClass} overflow-hidden`}>
                      <button
                        type="button"
                        onClick={async () => {
                          try {
                            const { data: photo } = await apiClient.get(
                              `/api/events/${eventId}/people/photos/${face.photo_id}/`
                            );
                            setUnassignedPhoto(photo);
                          } catch (requestError) {
                            setError(getErrorMessage(requestError));
                          }
                        }}
                        className="block w-full text-left"
                      >
                        <SecureImage
                          url={face.thumbnail_url}
                          alt={`Face from ${face.original_filename}`}
                          className="aspect-square w-full object-cover"
                        />
                        <span className="block truncate px-3 pt-2 text-xs text-slate-400">
                          {face.original_filename}
                        </span>
                        <span className="block px-3 pb-3 pt-1 text-xs text-indigo-200">
                          Open original photo
                        </span>
                      </button>
                      <label className="flex items-center gap-2 border-t border-slate-800 px-3 py-2 text-xs text-slate-300">
                        <input
                          type="checkbox"
                          checked={selectedFaces.includes(face.id)}
                          onChange={() =>
                            setSelectedFaces((current) =>
                              current.includes(face.id)
                                ? current.filter((id) => id !== face.id)
                                : [...current, face.id]
                            )
                          }
                          className="h-4 w-4 accent-indigo-500"
                        />
                        Select face
                      </label>
                    </article>
                  ))}
                </div>
                <Pagination
                  page={unassignedPage}
                  count={unassigned?.count || 0}
                  pageSize={48}
                  onChange={setUnassignedPage}
                />
              </>
            ) : (
              <EmptyState
                title="No unassigned faces"
                message="All detected faces are currently assigned, or processing has not found any ambiguous faces."
              />
            )}
            {unassigned?.photos_without_faces?.count > 0 && (
              <section className={`${cardClass} space-y-4 p-4`}>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h3 className="font-semibold text-white">Photos with no detected faces</h3>
                    <p className="mt-1 text-sm text-slate-400">
                      These photos cannot be assigned to a person until a face is detected.
                      You can retry them from AI processing.
                    </p>
                  </div>
                  <Link
                    to={`/photographer/events/${eventId}/people/processing`}
                    className="rounded-lg border border-indigo-400/30 px-3 py-2 text-xs text-indigo-200 hover:bg-indigo-500/10"
                  >
                    Open AI processing
                  </Link>
                </div>
                <div className="grid gap-3 grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 xl:grid-cols-6">
                  {unassigned.photos_without_faces.results.map((photo) => (
                    <article key={photo.id} className={`${cardClass} overflow-hidden`}>
                      <SecureImage
                        url={photo.thumbnail_url}
                        alt={`No detected faces in ${photo.original_filename}`}
                        className="aspect-square w-full object-cover"
                      />
                      <span className="block truncate px-3 py-2 text-xs text-slate-400">
                        {photo.original_filename}
                      </span>
                    </article>
                  ))}
                </div>
                <Pagination
                  page={noFacePhotoPage}
                  count={unassigned.photos_without_faces.count}
                  pageSize={24}
                  onChange={setNoFacePhotoPage}
                />
              </section>
            )}
          </div>
        )}
      </Frame>
    );
  }

  return (
    <Frame eventId={eventId}>
      <Feedback error={error} notice={notice} />
      <section className="grid gap-3 grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        <Stat label="Detected faces" value={data?.stats?.detected_faces ?? "—"} />
        <Stat label="People groups" value={data?.stats?.people ?? "—"} />
        <Stat label="Unassigned" value={data?.stats?.unassigned_faces ?? "—"} />
        <Stat label="Needs review" value={data?.stats?.needs_review ?? "—"} />
        <Stat label="Hidden groups" value={data?.stats?.hidden_groups ?? "—"} />
        <Stat label="AI status" value={(data?.stats?.processing_status || "not started").replaceAll("_", " ")} />
      </section>

      <section className={`${cardClass} space-y-4 p-4 sm:p-5`}>
        <div className="grid gap-3 md:grid-cols-[minmax(200px,1fr)_190px_190px]">
          <label className="relative">
            <span className="sr-only">Search person groups</span>
            <Search className="absolute left-3 top-3 h-4 w-4 text-slate-500" />
            <input
              className={`${inputClass} pl-9`}
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search by person name"
            />
          </label>
          <select
            className={inputClass}
            value={statusFilter}
            onChange={(event) => setStatusFilter(event.target.value)}
            aria-label="Filter person groups"
          >
            <option value="">All groups</option>
            <option value="confirmed">Confirmed</option>
            <option value="review">Needs review</option>
            <option value="hidden">Hidden</option>
          </select>
          <select
            className={inputClass}
            value={ordering}
            onChange={(event) => setOrdering(event.target.value)}
            aria-label="Sort person groups"
          >
            <option value="name">Name</option>
            <option value="photo_count">Photo count</option>
            <option value="created">Recently created</option>
            <option value="updated">Recently updated</option>
          </select>
        </div>
      </section>

      {selected.length > 0 && (
        <section className={`${cardClass} flex flex-wrap items-center gap-2 p-4`}>
          <span className="mr-2 text-sm font-medium text-white">
            {selected.length} selected
          </span>
          <button type="button" onClick={() => runBulkAction("confirm")} className={actionClass}>
            <Check className="h-4 w-4" /> Confirm
          </button>
          <button type="button" onClick={() => runBulkAction("mark_review")} className={actionClass}>
            Mark for review
          </button>
          <button type="button" onClick={() => runBulkAction("hide")} className={actionClass}>
            <EyeOff className="h-4 w-4" /> Hide
          </button>
          <button type="button" onClick={() => runBulkAction("restore")} className={actionClass}>
            <Eye className="h-4 w-4" /> Restore
          </button>
          {selected.length > 1 && (
            <>
              <select
                className={`${inputClass} max-w-xs`}
                value={selected.includes(mergeTarget) ? mergeTarget : selected[0]}
                onChange={(event) => setMergeTarget(event.target.value)}
                aria-label="Choose the group to keep after merge"
              >
                {selected.map((id) => {
                  const group = data?.results?.find((item) => item.id === id)
                    || groupsForActions.find((item) => item.id === id);
                  return (
                    <option key={id} value={id}>
                      Keep {group?.person_name || "selected group"}
                    </option>
                  );
                })}
              </select>
              <button
                type="button"
                onClick={mergeSelected}
                className="inline-flex items-center gap-1 rounded-lg bg-violet-500 px-3 py-2 text-xs font-semibold text-white hover:bg-violet-400"
              >
                <Merge className="h-4 w-4" /> Merge
              </button>
            </>
          )}
          <button
            type="button"
            onClick={() => setSelected([])}
            className="rounded-lg px-3 py-2 text-xs text-slate-400 hover:text-white"
          >
            Cancel selection
          </button>
        </section>
      )}

      {loading ? (
        <LoadingState />
      ) : data?.results?.length ? (
        <>
          <div className="grid gap-4 grid-cols-1 sm:grid-cols-2 xl:grid-cols-3">
            {data.results.map((group) => (
              <GroupCard
                key={group.id}
                group={group}
                selected={selected.includes(group.id)}
                onSelect={() =>
                  setSelected((current) =>
                    current.includes(group.id)
                      ? current.filter((id) => id !== group.id)
                      : [...current, group.id]
                  )
                }
                onToggle={async (payload) => {
                  try {
                    if (!window.confirm(payload.is_hidden ? "Hide this group?" : "Restore this group?")) return;
                    await apiClient.patch(
                      `/api/events/${eventId}/people/${group.id}/`,
                      payload
                    );
                    setNotice(payload.is_hidden ? "Group hidden." : "Group restored.");
                    await loadGroups();
                  } catch (requestError) {
                    setError(getErrorMessage(requestError));
                  }
                }}
              />
            ))}
          </div>
          <Pagination
            page={page}
            count={data.count}
            pageSize={24}
            onChange={(nextPage) => setPage(nextPage)}
          />
        </>
      ) : (
        <EmptyState
          title={statusFilter || search ? "No groups match these filters" : "No people groups yet"}
          message={
            statusFilter || search
              ? "Try a different search or filter."
              : "Enable event face processing and run its worker. Face groups will appear here after processing."
          }
        />
      )}
    </Frame>
  );
}

function GroupCard({ group, selected, onSelect, onToggle }) {
  const [busy, setBusy] = useState(false);
  async function toggleHidden() {
    setBusy(true);
    try {
      await onToggle({ is_hidden: !group.is_hidden });
    } finally {
      setBusy(false);
    }
  }
  return (
    <article className={`${cardClass} overflow-hidden`}>
      <div className="relative">
        {group.cover_thumbnail_url ? (
          <SecureImage
            url={group.cover_thumbnail_url}
            alt={`Cover for ${group.person_name}`}
            className="h-48 w-full object-cover"
          />
        ) : (
          <div className="flex h-48 items-center justify-center bg-slate-800 text-slate-500">
            <UserRound className="h-12 w-12" />
          </div>
        )}
        <label className="absolute left-3 top-3 rounded-lg bg-slate-950/80 p-2">
          <input
            type="checkbox"
            checked={selected}
            onChange={onSelect}
            aria-label={`Select ${group.person_name}`}
            className="h-4 w-4 accent-indigo-500"
          />
        </label>
        <span className={`absolute right-3 top-3 rounded-full border px-2.5 py-1 text-xs ${
          group.review_status === "confirmed"
            ? "border-emerald-500/30 bg-slate-950/80 text-emerald-200"
            : group.review_status === "hidden"
              ? "border-slate-500 bg-slate-950/80 text-slate-300"
              : "border-amber-500/40 bg-slate-950/80 text-amber-200"
        }`}>
          {group.review_status === "review" ? "Needs review" : group.review_status}
        </span>
      </div>
      <div className="space-y-3 p-4">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <h3 className="truncate font-semibold text-white">{group.person_name}</h3>
            <p className="mt-1 text-xs text-slate-400">
              {group.photo_count} photos · {group.face_count} detected faces
            </p>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={toggleHidden}
            title={group.is_hidden ? "Restore group" : "Hide group"}
            className="rounded-lg border border-slate-700 p-2 text-slate-300 hover:bg-slate-800 disabled:opacity-50"
          >
            {group.is_hidden ? <Eye className="h-4 w-4" /> : <EyeOff className="h-4 w-4" />}
          </button>
        </div>
        <Link
          to={`${window.location.pathname.replace(/\/unassigned$/, "")}/groups/${group.id}`}
          className="block rounded-lg bg-indigo-500 px-3 py-2 text-center text-sm font-medium text-white hover:bg-indigo-400"
        >
          View person
        </Link>
      </div>
    </article>
  );
}

function GroupDetailPage({ eventId, groupId, error, notice, onError, onNotice, groups }) {
  const navigate = useNavigate();
  const base = `/photographer/events/${eventId}/people`;
  const [group, setGroup] = useState(null);
  const [photos, setPhotos] = useState(null);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [name, setName] = useState("");
  const [selectedFaces, setSelectedFaces] = useState([]);
  const [activePhoto, setActivePhoto] = useState(-1);
  const [showRenameDialog, setShowRenameDialog] = useState(false);
  const [showCoverDialog, setShowCoverDialog] = useState(false);
  const [newGroupChoices, setNewGroupChoices] = useState(groups);

  const load = useCallback(async () => {
    const [groupResponse, photosResponse] = await Promise.all([
      apiClient.get(`/api/events/${eventId}/people/${groupId}/`),
      apiClient.get(`/api/events/${eventId}/people/${groupId}/photos/`, {
        params: { page, page_size: 24 },
      }),
    ]);
    setGroup(groupResponse.data);
    setName(groupResponse.data.display_name || "");
    setPhotos(photosResponse.data);
  }, [eventId, groupId, page]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    load()
      .then(() => {
        if (active) onError("");
      })
      .catch((requestError) => {
        if (active) onError(getErrorMessage(requestError));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [load, onError]);

  useEffect(() => {
    let active = true;
    fetchAllEventGroups(eventId)
      .then((data) => {
        if (active) setNewGroupChoices(data);
      })
      .catch(() => {
        if (active) {
          setNewGroupChoices(groups);
          onError("Could not load person groups for face corrections.");
        }
      });
    return () => {
      active = false;
    };
  }, [eventId, groups]);

  async function patchGroup(payload, message) {
    setSaving(true);
    onError("");
    try {
      const { data } = await apiClient.patch(
        `/api/events/${eventId}/people/${groupId}/`,
        payload
      );
      setGroup(data);
      setName(data.display_name || "");
      onNotice(message);
      await load();
      return true;
    } catch (requestError) {
      onError(getErrorMessage(requestError));
      return false;
    } finally {
      setSaving(false);
    }
  }

  async function splitSelected() {
    const displayName = window.prompt("Name for the new person group (optional):", "");
    if (displayName === null) return;
    if (!window.confirm(`Split ${selectedFaces.length} selected face(s) into a new group?`)) return;
    setSaving(true);
    try {
      await apiClient.post(`/api/events/${eventId}/people/${groupId}/split/`, {
        detected_face_ids: selectedFaces,
        display_name: displayName,
      });
      setSelectedFaces([]);
      onNotice(`${selectedFaces.length} face(s) split into a new group.`);
      await load();
      setNewGroupChoices(await fetchAllEventGroups(eventId));
    } catch (requestError) {
      onError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <Frame eventId={eventId}><LoadingState /></Frame>;
  if (!group) {
    return (
      <Frame eventId={eventId}>
        <Feedback error={error || "This person group was not found."} notice="" />
        <button type="button" onClick={() => navigate(base)} className={actionClass}>
          Return to People
        </button>
      </Frame>
    );
  }

  return (
    <Frame eventId={eventId}>
      <Feedback error={error} notice={notice} />
      <section className={`${cardClass} grid gap-5 p-5 md:grid-cols-[180px_1fr]`}>
        {group.cover_thumbnail_url ? (
          <SecureImage
            url={group.cover_thumbnail_url}
            alt={`Cover for ${group.person_name}`}
            className="aspect-square w-full rounded-xl object-cover"
          />
        ) : (
          <div className="flex aspect-square items-center justify-center rounded-xl bg-slate-800 text-slate-500">
            <UserRound className="h-14 w-14" />
          </div>
        )}
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-xl font-semibold text-white">{group.person_name}</h2>
              <p className="mt-1 text-sm text-slate-400">
                {group.photo_count} photos · {group.face_count} detected faces · {group.review_status === "review" ? "Needs review" : group.review_status}
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={saving}
                onClick={() => {
                  const action = group.is_confirmed
                    ? "mark this group for review"
                    : "confirm this group";
                  if (window.confirm(`Are you sure you want to ${action}?`)) {
                    patchGroup(
                      { is_confirmed: !group.is_confirmed },
                      group.is_confirmed
                        ? "Group marked for review."
                        : "Group confirmed."
                    );
                  }
                }}
                className={actionClass}
              >
                <Check className="h-4 w-4" />
                {group.is_confirmed ? "Mark for review" : "Confirm group"}
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={() => {
                  if (window.confirm(group.is_hidden ? "Restore this group?" : "Hide this group?")) {
                    patchGroup({ is_hidden: !group.is_hidden }, group.is_hidden ? "Group restored." : "Group hidden.");
                  }
                }}
                className={actionClass}
              >
                {group.is_hidden ? <Eye className="h-4 w-4" /> : <EyeOff className="h-4 w-4" />}
                {group.is_hidden ? "Restore" : "Hide"}
              </button>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => setShowRenameDialog(true)} className={actionClass}>
              Rename person
            </button>
            <button type="button" onClick={() => setShowCoverDialog(true)} className={actionClass}>
              Change cover photo
            </button>
          </div>
          <p className="text-xs text-slate-500">
            Created {formatDateTime(group.created_at)} · Updated {formatDateTime(group.updated_at)}
          </p>
        </div>
      </section>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="font-semibold text-white">Photos containing {group.person_name}</h3>
          <p className="mt-1 text-xs text-slate-400">Choose a photo to inspect all detected faces and assignments.</p>
        </div>
        {selectedFaces.length > 0 && (
          <button
            type="button"
            disabled={saving}
            onClick={splitSelected}
            className="rounded-lg bg-violet-500 px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
          >
            Split selected faces ({selectedFaces.length})
          </button>
        )}
      </div>
      {photos?.results?.length ? (
        <>
          <div className="grid gap-3 grid-cols-2 sm:grid-cols-3 lg:grid-cols-4">
            {photos.results.map((photo) => (
              <article key={photo.id} className={`${cardClass} overflow-hidden`}>
                <button type="button" className="block w-full text-left" onClick={() => setActivePhoto(photos.results.indexOf(photo))}>
                  <SecureImage url={photo.thumbnail_url || photo.image_url} alt={photo.original_filename} className="aspect-[4/3] w-full object-cover" />
                  <span className="block truncate px-3 py-2 text-xs text-slate-300">{photo.original_filename}</span>
                </button>
                <div className="flex flex-wrap gap-1 border-t border-slate-800 px-2 py-2">
                  {photo.faces.filter((face) => face.group_id === groupId).map((face) => (
                    <label key={face.id} className="inline-flex items-center gap-1 rounded bg-slate-800 px-2 py-1 text-[10px] text-slate-300">
                      <input
                        type="checkbox"
                        checked={selectedFaces.includes(face.id)}
                        onChange={() => setSelectedFaces((current) =>
                          current.includes(face.id)
                            ? current.filter((id) => id !== face.id)
                            : [...current, face.id]
                        )}
                        className="h-3 w-3 accent-indigo-500"
                      />
                      Select face
                    </label>
                  ))}
                </div>
              </article>
            ))}
          </div>
          <Pagination page={page} count={photos.count} pageSize={24} onChange={setPage} />
        </>
      ) : (
        <EmptyState title="No photos in this group" message="This group currently has no assigned faces." />
      )}
      {activePhoto >= 0 && photos?.results?.[activePhoto] && (
        <PhotoModal
          eventId={eventId}
          photo={photos.results[activePhoto]}
          groups={newGroupChoices}
          currentGroupId={groupId}
          onClose={() => setActivePhoto(-1)}
          onPrevious={activePhoto > 0 ? () => setActivePhoto(activePhoto - 1) : null}
          onNext={activePhoto < photos.results.length - 1 ? () => setActivePhoto(activePhoto + 1) : null}
          onChanged={async (message) => {
            if (message) onNotice(message);
            await load();
          }}
        />
      )}
      {showRenameDialog && (
        <ModalShell title={`Rename ${group.person_name}`} onClose={() => setShowRenameDialog(false)}>
          <form
            className="space-y-4"
            onSubmit={async (event) => {
              event.preventDefault();
              const saved = await patchGroup(
                { display_name: name },
                "Person name saved."
              );
              if (saved) setShowRenameDialog(false);
            }}
          >
            <label className="block text-sm text-slate-300">
              Person name
              <input
                autoFocus
                className={`${inputClass} mt-2`}
                value={name}
                maxLength={120}
                onChange={(event) => setName(event.target.value)}
                placeholder={group.person_name}
              />
            </label>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setShowRenameDialog(false)} className={actionClass}>Cancel</button>
              <button type="submit" disabled={saving} className="rounded-lg bg-indigo-500 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">
                Save name
              </button>
            </div>
          </form>
        </ModalShell>
      )}
      {showCoverDialog && (
        <CoverSelectionDialog
          group={group}
          photos={photos?.results || []}
          page={page}
          saving={saving}
          onClose={() => setShowCoverDialog(false)}
          onSelect={async (face) => {
            if (!window.confirm("Use this face as the group's cover?")) return;
            const saved = await patchGroup(
              { cover_face_id: face.id },
              "Group cover photo updated."
            );
            if (saved) setShowCoverDialog(false);
          }}
        />
      )}
    </Frame>
  );
}

function CoverSelectionDialog({ group, photos, page, saving, onClose, onSelect }) {
  const faces = photos.flatMap((photo) =>
    photo.faces
      .filter((face) => face.group_id === group.id)
      .map((face) => ({ ...face, filename: photo.original_filename }))
  );
  return (
    <ModalShell title="Choose a cover face" onClose={onClose}>
      <p className="mb-4 text-sm text-slate-400">
        Select from this photo page (page {page}). Use the photo grid pagination to choose from another page.
      </p>
      {faces.length ? (
        <div className="grid max-h-[60vh] gap-3 overflow-y-auto grid-cols-2 sm:grid-cols-4">
          {faces.map((face) => (
            <button
              type="button"
              key={face.id}
              disabled={saving}
              onClick={() => onSelect(face)}
              className="overflow-hidden rounded-xl border border-slate-700 text-left hover:border-indigo-400 disabled:opacity-50"
            >
              <SecureImage url={face.thumbnail_url} alt="" className="aspect-square w-full object-cover" />
              <span className="block truncate px-2 py-2 text-xs text-slate-300">{face.filename}</span>
            </button>
          ))}
        </div>
      ) : (
        <p className="rounded-xl border border-dashed border-slate-700 p-6 text-center text-sm text-slate-400">
          No faces on this page can be used as the group cover.
        </p>
      )}
      <div className="mt-4 flex justify-end">
        <button type="button" onClick={onClose} className={actionClass}>Close</button>
      </div>
    </ModalShell>
  );
}

function ModalShell({ title, onClose, children }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4" role="dialog" aria-modal="true" aria-label={title}>
      <div className="w-full max-w-xl rounded-2xl border border-slate-700 bg-slate-950 p-5 shadow-2xl">
        <div className="mb-4 flex items-center justify-between gap-3">
          <h3 className="font-semibold text-white">{title}</h3>
          <button type="button" onClick={onClose} className="rounded-lg p-2 text-slate-300 hover:bg-slate-800" aria-label="Close dialog">
            <X className="h-4 w-4" />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

function PhotoModal({
  eventId,
  photo: initialPhoto,
  groups,
  currentGroupId,
  onClose,
  onPrevious,
  onNext,
  onChanged,
}) {
  const [busyFace, setBusyFace] = useState("");
  const [error, setError] = useState("");
  const [photo, setPhoto] = useState(initialPhoto);

  useEffect(() => {
    setPhoto(initialPhoto);
  }, [initialPhoto]);

  async function refreshPhoto() {
    const { data } = await apiClient.get(
      `/api/events/${eventId}/people/photos/${photo.id}/`
    );
    setPhoto(data);
  }

  async function updateFace(face, groupId) {
    if (face.group_id === groupId) return;
    const message = groupId
      ? "Move this face to the selected person group?"
      : "Remove this face from its group and leave it unassigned?";
    if (!window.confirm(message)) return;
    setBusyFace(face.id);
    setError("");
    try {
      if (face.group_id && !groupId) {
        await apiClient.delete(
          `/api/events/${eventId}/people/${face.group_id}/faces/${face.id}/`
        );
      } else if (face.group_id) {
        await apiClient.post(
          `/api/events/${eventId}/people/${groupId}/faces/${face.id}/`,
          {}
        );
      } else if (groupId) {
        await apiClient.post(`/api/events/${eventId}/people/assign/`, {
          detected_face_ids: [face.id],
          group_id: groupId,
        });
      }
      await onChanged(
        groupId
          ? "Face assignment updated."
          : "Face removed from its group and left unassigned."
      );
      await refreshPhoto();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setBusyFace("");
    }
  }

  async function setCover(face) {
    if (!currentGroupId || !window.confirm("Use this detected face as the group's cover?")) return;
    setBusyFace(face.id);
    setError("");
    try {
      await apiClient.patch(`/api/events/${eventId}/people/${currentGroupId}/`, {
        cover_face_id: face.id,
      });
      await onChanged("Group cover face updated.");
      await refreshPhoto();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setBusyFace("");
    }
  }

  const imageWidth = photo.width || 1;
  const imageHeight = photo.height || 1;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-3 sm:p-6" role="dialog" aria-modal="true" aria-label="Photo face details">
      <div className="max-h-[94vh] w-full max-w-6xl overflow-auto rounded-2xl border border-slate-700 bg-slate-950">
        <div className="sticky top-0 z-10 flex items-center justify-between gap-3 border-b border-slate-800 bg-slate-950 px-4 py-3">
          <div className="min-w-0">
            <p className="truncate font-medium text-white">{photo.original_filename}</p>
            <p className="text-xs text-slate-400">{photo.faces.length} detected face(s)</p>
          </div>
          <div className="flex items-center gap-1">
            {onPrevious && <button type="button" onClick={onPrevious} className="rounded-lg p-2 text-slate-300 hover:bg-slate-800" aria-label="Previous photo"><ChevronLeft className="h-5 w-5" /></button>}
            {onNext && <button type="button" onClick={onNext} className="rounded-lg p-2 text-slate-300 hover:bg-slate-800" aria-label="Next photo"><ChevronRight className="h-5 w-5" /></button>}
            <button type="button" onClick={onClose} className="rounded-lg p-2 text-slate-300 hover:bg-slate-800" aria-label="Close photo">
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>
        {error && <div className="m-4"><Feedback error={error} notice="" /></div>}
        <div className="grid gap-4 p-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(260px,0.8fr)]">
          <div className="relative h-fit overflow-hidden rounded-xl bg-black">
            <SecureImage url={photo.image_url} alt={photo.original_filename} className="block h-auto max-h-[72vh] w-full object-contain" />
            {photo.faces.map((face) => {
              const [left, top, right, bottom] = face.bbox;
              return (
                <div
                  key={face.id}
                  className={`pointer-events-none absolute border-2 ${face.group_id ? "border-emerald-400" : "border-amber-300"}`}
                  style={{
                    left: `${(left / imageWidth) * 100}%`,
                    top: `${(top / imageHeight) * 100}%`,
                    width: `${((right - left) / imageWidth) * 100}%`,
                    height: `${((bottom - top) / imageHeight) * 100}%`,
                  }}
                  title={face.group_name || "Unassigned"}
                />
              );
            })}
          </div>
          <div className="space-y-3">
            <h3 className="font-semibold text-white">Detected faces</h3>
            {photo.faces.map((face, index) => (
              <div key={face.id} className="rounded-xl border border-slate-800 bg-slate-900 p-3">
                <div className="flex items-center gap-3">
                  <SecureImage url={face.thumbnail_url} alt="" className="h-12 w-12 rounded-lg object-cover" />
                  <div className="min-w-0">
                    <p className="text-sm text-white">Face {index + 1}</p>
                    <p className="truncate text-xs text-slate-400">{face.group_name || "Unassigned"}</p>
                  </div>
                </div>
                <select
                  value={face.group_id || ""}
                  disabled={busyFace === face.id}
                  onChange={(event) => updateFace(face, event.target.value)}
                  className={`${inputClass} mt-3`}
                  aria-label={`Assign face ${index + 1}`}
                >
                  <option value="">Leave unassigned</option>
                  {groups.map((group) => (
                    <option key={group.id} value={group.id}>{group.person_name}</option>
                  ))}
                </select>
                {currentGroupId && face.group_id === currentGroupId && (
                  <button
                    type="button"
                    disabled={busyFace === face.id}
                    onClick={() => setCover(face)}
                    className="mt-2 w-full rounded-lg border border-indigo-400/30 px-3 py-2 text-xs text-indigo-200 hover:bg-indigo-500/10 disabled:opacity-50"
                  >
                    Set as group cover
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

function SecureImage({ url, alt, className }) {
  const [src, setSrc] = useState("");
  useEffect(() => {
    if (!url) {
      setSrc("");
      return undefined;
    }
    let active = true;
    let objectUrl = "";
    apiClient
      .get(url, { responseType: "blob" })
      .then(({ data }) => {
        if (!active) return;
        objectUrl = URL.createObjectURL(data);
        setSrc(objectUrl);
      })
      .catch(() => {
        if (active) setSrc("");
      });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [url]);
  return src ? (
    <img src={src} alt={alt} className={className} />
  ) : (
    <div className={`flex items-center justify-center bg-slate-800 text-slate-500 ${className}`}>
      <ImageIcon className="h-8 w-8" />
    </div>
  );
}

function Feedback({ error, notice }) {
  if (!error && !notice) return null;
  return (
    <div className={`rounded-xl border px-4 py-3 text-sm ${
      error
        ? "border-rose-500/30 bg-rose-500/10 text-rose-200"
        : "border-emerald-500/30 bg-emerald-500/10 text-emerald-200"
    }`}>
      {error || notice}
    </div>
  );
}

function Stat({ label, value }) {
  return (
    <div className={`${cardClass} p-4`}>
      <p className="text-xs text-slate-400">{label}</p>
      <p className="mt-2 break-words text-xl font-semibold capitalize text-white">{value}</p>
    </div>
  );
}

function LoadingState() {
  return (
    <div className={`${cardClass} flex items-center justify-center gap-3 p-10 text-sm text-slate-400`}>
      <LoaderCircle className="h-5 w-5 animate-spin" /> Loading people data...
    </div>
  );
}

function EmptyState({ title, message }) {
  return (
    <div className={`${cardClass} border-dashed p-10 text-center`}>
      <UsersRound className="mx-auto h-9 w-9 text-slate-500" />
      <h3 className="mt-3 font-semibold text-white">{title}</h3>
      <p className="mx-auto mt-1 max-w-lg text-sm text-slate-400">{message}</p>
    </div>
  );
}

function Pagination({ page, count, pageSize, onChange }) {
  const pages = Math.ceil((count || 0) / pageSize);
  if (pages <= 1) return null;
  return (
    <div className="flex items-center justify-center gap-3 pt-2">
      <button
        type="button"
        disabled={page <= 1}
        onClick={() => onChange(page - 1)}
        className="rounded-lg border border-slate-700 p-2 text-slate-300 disabled:opacity-40"
        aria-label="Previous page"
      >
        <ChevronLeft className="h-4 w-4" />
      </button>
      <span className="text-sm text-slate-400">Page {page} of {pages}</span>
      <button
        type="button"
        disabled={page >= pages}
        onClick={() => onChange(page + 1)}
        className="rounded-lg border border-slate-700 p-2 text-slate-300 disabled:opacity-40"
        aria-label="Next page"
      >
        <ChevronRight className="h-4 w-4" />
      </button>
    </div>
  );
}

function formatDateTime(value) {
  return value
    ? new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value))
    : "Unknown";
}

const actionClass =
  "inline-flex items-center gap-1.5 rounded-lg border border-slate-700 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800";
