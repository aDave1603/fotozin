import { useCallback, useEffect, useState } from "react";
import axios from "axios";
import {
  ArrowLeft,
  ArrowRight,
  Download,
  Image as ImageIcon,
  LoaderCircle,
  LockKeyhole,
  Play,
  UsersRound,
  Video,
  X,
} from "lucide-react";
import { useParams } from "react-router-dom";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";
const publicClient = axios.create({ baseURL: API_BASE_URL });

function accessStorageKey(publicToken) {
  return `fotozin_gallery_access_${publicToken}`;
}

function errorMessage(error) {
  const detail = error.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (error.response?.status === 429) {
    return "Too many attempts. Please wait a moment and try again.";
  }
  return "This gallery is unavailable or has expired.";
}

function formatEventDate(value) {
  if (!value) return null;
  const date = new Date(`${value}T00:00:00`);
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleDateString(undefined, {
        year: "numeric",
        month: "long",
        day: "numeric",
      });
}

function PageMessage({ children, action }) {
  return (
    <main className="flex min-h-screen items-center justify-center bg-stone-950 px-5 text-center text-stone-100">
      <div className="max-w-md">
        <ImageIcon className="mx-auto mb-4 h-10 w-10 text-amber-300" />
        <p className="text-lg">{children}</p>
        {action}
      </div>
    </main>
  );
}

export default function PublicGalleryPage() {
  const { publicToken } = useParams();
  const qrToken = new URLSearchParams(window.location.search).get("qr") || "";
  const galleryPathToken = encodeURIComponent(publicToken || "");
  const [accessState, setAccessState] = useState("loading");
  const [gallery, setGallery] = useState(null);
  const [guestToken, setGuestToken] = useState("");
  const [password, setPassword] = useState("");
  const [passwordError, setPasswordError] = useState("");
  const [activeSection, setActiveSection] = useState("photos");
  const [selectedPerson, setSelectedPerson] = useState(null);
  const [items, setItems] = useState([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(1);
  const [contentLoading, setContentLoading] = useState(false);
  const [contentError, setContentError] = useState("");
  const [selectedIndex, setSelectedIndex] = useState(null);
  const [passwordSubmitting, setPasswordSubmitting] = useState(false);

  const loadAccess = useCallback(async () => {
    const storedToken = sessionStorage.getItem(accessStorageKey(publicToken));
    try {
      const { data } = await publicClient.get(
        `/api/events/public/${galleryPathToken}/`,
        {
          params: qrToken ? { qr: qrToken } : undefined,
          headers: storedToken
            ? { "X-Gallery-Access": storedToken }
            : undefined,
        },
      );
      if (data.requires_password) {
        sessionStorage.removeItem(accessStorageKey(publicToken));
        setGuestToken("");
        setGallery(null);
        setAccessState("password");
        return;
      }
      sessionStorage.setItem(
        accessStorageKey(publicToken),
        data.guest_access_token,
      );
      setGuestToken(data.guest_access_token);
      setGallery(data);
      setAccessState("ready");
    } catch (error) {
      setAccessState("unavailable");
      setContentError(errorMessage(error));
    }
  }, [galleryPathToken, publicToken, qrToken]);

  useEffect(() => {
    loadAccess();
  }, [loadAccess]);

  useEffect(() => {
    const existing = document.querySelector('meta[name="referrer"]');
    const previousContent = existing?.getAttribute("content");
    const meta = existing || document.createElement("meta");
    meta.setAttribute("name", "referrer");
    meta.setAttribute("content", "no-referrer");
    if (!existing) document.head.appendChild(meta);
    const previousTitle = document.title;
    document.title = gallery?.title
      ? `${gallery.title} — Gallery`
      : "Event Gallery";
    return () => {
      document.title = previousTitle;
      if (existing && previousContent) {
        existing.setAttribute("content", previousContent);
      } else {
        meta.remove();
      }
    };
  }, [gallery]);

  const loadPage = useCallback(
    async (pageNumber, append = false) => {
      if (!guestToken) return [];
      setContentLoading(true);
      setContentError("");
      try {
        let endpoint;
        const params = { page: pageNumber };
        if (activeSection === "people" && !selectedPerson) {
          endpoint = `/api/events/public/${galleryPathToken}/people/`;
        } else if (activeSection === "people") {
          endpoint = `/api/events/public/${galleryPathToken}/people/${encodeURIComponent(selectedPerson.key)}/photos/`;
        } else {
          endpoint = `/api/events/public/${galleryPathToken}/media/`;
          params.type = activeSection === "videos" ? "video" : "image";
        }
        const { data } = await publicClient.get(endpoint, {
          headers: { "X-Gallery-Access": guestToken },
          params,
        });
        setItems((current) =>
          append ? [...current, ...data.results] : data.results,
        );
        setCount(data.count);
        setPage(data.page);
        setPages(data.pages);
        return data.results;
      } catch (error) {
        if (error.response?.status === 403) {
          await loadAccess();
          setContentError(
            "Your gallery access expired. Enter the password again to continue.",
          );
        } else {
          setContentError(errorMessage(error));
        }
        return [];
      } finally {
        setContentLoading(false);
      }
    },
    [activeSection, galleryPathToken, guestToken, loadAccess, publicToken, selectedPerson],
  );

  useEffect(() => {
    if (accessState !== "ready") return;
    setItems([]);
    setSelectedIndex(null);
    loadPage(1);
  }, [accessState, activeSection, loadPage]);

  const submitPassword = async (event) => {
    event.preventDefault();
    setPasswordSubmitting(true);
    setPasswordError("");
    try {
      const { data } = await publicClient.post(
        `/api/events/public/${galleryPathToken}/`,
        { password },
        {
          params: qrToken ? { qr: qrToken } : undefined,
        },
      );
      sessionStorage.setItem(
        accessStorageKey(publicToken),
        data.guest_access_token,
      );
      setGuestToken(data.guest_access_token);
      setGallery(data);
      setPassword("");
      setAccessState("ready");
    } catch (error) {
      setPasswordError(
        error.response?.status === 429
          ? errorMessage(error)
          : "That password is incorrect. Please try again.",
      );
    } finally {
      setPasswordSubmitting(false);
    }
  };

  const selectSection = (section) => {
    setItems([]);
    setCount(0);
    setPage(1);
    setPages(1);
    setSelectedIndex(null);
    setSelectedPerson(null);
    setActiveSection(section);
    setContentError("");
    setContentLoading(true);
  };

  const selectPerson = (person) => {
    setItems([]);
    setCount(0);
    setPage(1);
    setPages(1);
    setSelectedIndex(null);
    setSelectedPerson(person);
    setContentError("");
    setContentLoading(true);
  };

  const showAllPeople = () => {
    setItems([]);
    setCount(0);
    setPage(1);
    setPages(1);
    setSelectedIndex(null);
    setSelectedPerson(null);
    setContentError("");
    setContentLoading(true);
  };

  const loadNextPage = async () => {
    const oldLength = items.length;
    const newItems = await loadPage(page + 1, true);
    if (selectedIndex === oldLength - 1 && newItems.length) {
      setSelectedIndex(oldLength);
    }
  };

  const moveLightbox = async (direction) => {
    const nextIndex = selectedIndex + direction;
    if (nextIndex >= 0 && nextIndex < items.length) {
      setSelectedIndex(nextIndex);
    } else if (direction > 0 && page < pages) {
      await loadNextPage();
    }
  };

  if (accessState === "loading") {
    return (
      <PageMessage>
        <LoaderCircle className="mx-auto h-7 w-7 animate-spin" />
      </PageMessage>
    );
  }

  if (accessState === "unavailable") {
    return (
      <PageMessage
        action={
          <button
            className="mt-5 rounded-xl bg-amber-300 px-5 py-2.5 font-semibold text-stone-950"
            onClick={() => {
              setAccessState("loading");
              loadAccess();
            }}
          >
            Try again
          </button>
        }
      >
        {contentError || "This gallery is unavailable or has expired."}
      </PageMessage>
    );
  }

  if (accessState === "password") {
    return (
      <main className="flex min-h-screen items-center justify-center bg-stone-950 px-5 text-stone-100">
        <form
          onSubmit={submitPassword}
          className="w-full max-w-md rounded-3xl border border-white/10 bg-stone-900 p-8 shadow-2xl"
        >
          <LockKeyhole className="mb-5 h-9 w-9 text-amber-300" />
          <p className="text-sm uppercase tracking-[0.22em] text-amber-200">
            Private gallery
          </p>
          <h1 className="mt-2 text-3xl font-semibold">Enter the password</h1>
          <p className="mt-3 text-sm text-stone-400">
            Ask the event host for the gallery password.
          </p>
          <input
            autoComplete="current-password"
            className="mt-6 w-full rounded-xl border border-white/15 bg-stone-950 px-4 py-3 text-white outline-none focus:border-amber-300"
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
          {passwordError && (
            <p role="alert" className="mt-3 text-sm text-rose-300">
              {passwordError}
            </p>
          )}
          <button
            type="submit"
            disabled={passwordSubmitting}
            className="mt-4 flex w-full items-center justify-center gap-2 rounded-xl bg-amber-300 px-4 py-3 font-semibold text-stone-950 disabled:opacity-60"
          >
            {passwordSubmitting && (
              <LoaderCircle className="h-4 w-4 animate-spin" />
            )}
            View gallery
          </button>
        </form>
      </main>
    );
  }

  const currentItem =
    selectedIndex === null ? null : items[selectedIndex] || null;

  return (
    <main className="min-h-screen bg-stone-950 text-stone-100">
      <header className="relative isolate min-h-[300px] overflow-hidden border-b border-white/10 sm:min-h-[380px]">
        {gallery.cover_image && (
          <img
            src={gallery.cover_image}
            alt=""
            className="absolute inset-0 -z-20 h-full w-full object-cover"
          />
        )}
        <div className="absolute inset-0 -z-10 bg-gradient-to-t from-stone-950 via-stone-950/65 to-stone-950/25" />
        <div className="mx-auto flex min-h-[300px] max-w-7xl flex-col justify-end px-5 py-8 sm:min-h-[380px] sm:px-8">
          {gallery.studio_name && (
            <p className="mb-5 text-sm font-medium text-white">
              {gallery.studio_name}
            </p>
          )}
          <h1 className="max-w-3xl text-4xl font-semibold tracking-tight sm:text-6xl">
            {gallery.title}
          </h1>
          {(formatEventDate(gallery.event_date) || gallery.location) && (
            <p className="mt-3 text-sm text-stone-200 sm:text-base">
              {[formatEventDate(gallery.event_date), gallery.location]
                .filter(Boolean)
                .join(" - ")}
            </p>
          )}
        </div>
      </header>

      <div className="mx-auto max-w-7xl px-4 py-7 sm:px-8 sm:py-10">
        {gallery.studio_name && (
          <div className="sticky top-0 z-30 -mx-4 mb-5 border-b border-white/10 bg-stone-950/95 px-4 py-3 backdrop-blur sm:-mx-8 sm:px-8">
            <p className="text-sm font-semibold text-white">
              {gallery.studio_name}
            </p>
          </div>
        )}
        <nav className="mb-7 flex flex-wrap gap-2 border-b border-white/10 pb-5">
          {[
            { key: "photos", label: "All Photos", icon: ImageIcon, show: true },
            {
              key: "people",
              label: "People",
              icon: UsersRound,
              show: gallery.allow_people,
            },
            {
              key: "videos",
              label: "Videos",
              icon: Video,
              show: gallery.allow_videos,
            },
          ]
            .filter((section) => section.show)
            .map(({ key, label, icon: Icon }) => (
              <button
                key={key}
                onClick={() => selectSection(key)}
                className={`inline-flex items-center gap-2 rounded-full px-4 py-2 text-sm transition ${
                  activeSection === key
                    ? "bg-amber-300 font-semibold text-stone-950"
                    : "bg-white/5 text-stone-300 hover:bg-white/10"
                }`}
              >
                <Icon className="h-4 w-4" />
                {label}
                {activeSection === key && count > 0 && (
                  <span className="text-xs opacity-70">{count}</span>
                )}
              </button>
            ))}
        </nav>

        {activeSection === "people" && selectedPerson && (
          <div className="mb-6 flex items-center justify-between gap-3">
            <div>
              <button
                className="mb-2 inline-flex items-center gap-2 text-sm text-stone-400 hover:text-white"
                onClick={showAllPeople}
              >
                <ArrowLeft className="h-4 w-4" /> All people
              </button>
              <h2 className="text-2xl font-semibold">{selectedPerson.name}</h2>
            </div>
          </div>
        )}

        {contentError && (
          <div
            role="alert"
            className="mb-6 rounded-xl border border-rose-400/20 bg-rose-400/10 px-4 py-3 text-sm text-rose-200"
          >
            {contentError}
          </div>
        )}

        {contentLoading && !items.length && (
          <div className="flex justify-center py-16">
            <LoaderCircle className="h-7 w-7 animate-spin text-amber-300" />
          </div>
        )}

        {!contentLoading && !contentError && !items.length && (
          <div className="rounded-3xl border border-dashed border-white/15 py-16 text-center">
            <ImageIcon className="mx-auto mb-4 h-9 w-9 text-stone-500" />
            <p className="text-lg font-medium">
              {activeSection === "people" && !selectedPerson
                ? "No people are available yet"
                : activeSection === "videos"
                  ? "No published videos"
                  : "No published photos"}
            </p>
            <p className="mt-2 text-sm text-stone-400">
              The event host may add more items later.
            </p>
          </div>
        )}

        {activeSection === "people" && !selectedPerson && items.length > 0 ? (
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
            {items.map((person) => (
              <button
                key={person.key}
                onClick={() => selectPerson(person)}
                className="group overflow-hidden rounded-2xl border border-white/10 bg-stone-900 text-left transition hover:-translate-y-0.5 hover:border-amber-300/50"
              >
                <div className="aspect-[4/5] overflow-hidden bg-stone-800">
                  {person.cover_url ? (
                    <img
                      src={person.cover_url}
                      alt=""
                      loading="lazy"
                      className="h-full w-full object-cover transition duration-300 group-hover:scale-105"
                    />
                  ) : (
                    <UsersRound className="m-auto h-12 w-12 text-stone-600" />
                  )}
                </div>
                <div className="p-3 sm:p-4">
                  <p className="truncate font-medium">{person.name}</p>
                  <p className="mt-1 text-sm text-stone-400">
                    {person.photo_count}{" "}
                    {person.photo_count === 1 ? "photo" : "photos"}
                  </p>
                </div>
              </button>
            ))}
          </div>
        ) : null}

        {!(activeSection === "people" && !selectedPerson) &&
          items.length > 0 && (
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 sm:gap-4 lg:grid-cols-4 xl:grid-cols-5">
              {items.map((item, index) => (
                <article
                  key={`${item.file_url}-${index}`}
                  className="group relative aspect-square overflow-hidden rounded-xl bg-stone-900 sm:rounded-2xl"
                >
                  <button
                    onClick={() => setSelectedIndex(index)}
                    aria-label={
                      item.media_type === "video"
                        ? "Preview video"
                        : "Preview photo"
                    }
                    className="h-full w-full"
                  >
                    {item.thumbnail_url ? (
                      <img
                        src={item.thumbnail_url}
                        alt=""
                        loading="lazy"
                        className="h-full w-full object-cover transition duration-300 group-hover:scale-105"
                      />
                    ) : item.media_type === "video" ? (
                      <div className="flex h-full items-center justify-center">
                        <Video className="h-10 w-10 text-stone-500" />
                      </div>
                    ) : (
                      <img
                        src={item.file_url}
                        alt=""
                        loading="lazy"
                        className="h-full w-full object-cover"
                      />
                    )}
                    {item.media_type === "video" && (
                      <span className="absolute inset-0 grid place-items-center bg-black/10">
                        <Play className="h-10 w-10 fill-white text-white drop-shadow" />
                      </span>
                    )}
                  </button>
                  {gallery.studio_name && (
                    <span className="pointer-events-none absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/80 to-transparent px-3 pb-3 pt-8 text-left text-xs font-semibold text-white sm:px-4 sm:pb-4 sm:text-sm">
                      {gallery.studio_name}
                    </span>
                  )}
                  {gallery.allow_download && (
                    <a
                      href={`${item.file_url}${item.file_url.includes("?") ? "&" : "?"}download=true`}
                      download
                      onClick={(event) => event.stopPropagation()}
                      aria-label="Download"
                      className="absolute right-2 top-2 rounded-full bg-black/60 p-2 text-white opacity-100 backdrop-blur transition sm:opacity-0 sm:group-hover:opacity-100"
                    >
                      <Download className="h-4 w-4" />
                    </a>
                  )}
                </article>
              ))}
            </div>
          )}

        {page < pages && (
          <div className="mt-9 flex justify-center">
            <button
              disabled={contentLoading}
              onClick={loadNextPage}
              className="rounded-full border border-white/15 px-6 py-3 text-sm font-medium hover:bg-white/5 disabled:opacity-50"
            >
              {contentLoading ? "Loading..." : "Load more"}
            </button>
          </div>
        )}
      </div>

      {currentItem && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/95 p-3 sm:p-8"
          role="dialog"
          aria-modal="true"
          aria-label="Media preview"
          onClick={() => setSelectedIndex(null)}
        >
          <button
            onClick={() => setSelectedIndex(null)}
            className="absolute right-4 top-4 rounded-full bg-white/10 p-2 text-white"
            aria-label="Close preview"
          >
            <X className="h-6 w-6" />
          </button>
          {selectedIndex > 0 && (
            <button
              onClick={(event) => {
                event.stopPropagation();
                moveLightbox(-1);
              }}
              className="absolute left-2 z-10 rounded-full bg-white/10 p-2 text-white sm:left-6"
              aria-label="Previous"
            >
              <ArrowLeft className="h-6 w-6" />
            </button>
          )}
          <div
            className="flex max-h-full max-w-full flex-col items-center"
            onClick={(event) => event.stopPropagation()}
          >
            {currentItem.media_type === "video" ? (
              <video
                src={currentItem.file_url}
                poster={currentItem.thumbnail_url || undefined}
                controls
                playsInline
                className="max-h-[82vh] max-w-full"
              />
            ) : (
              <img
                src={currentItem.file_url}
                alt=""
                className="max-h-[82vh] max-w-full object-contain"
              />
            )}
            <div className="mt-4 flex items-center gap-4 text-sm text-stone-300">
              <span>
                {selectedIndex + 1} of {count}
              </span>
              {gallery.allow_download && (
                <a
                  href={`${currentItem.file_url}${currentItem.file_url.includes("?") ? "&" : "?"}download=true`}
                  download
                  className="inline-flex items-center gap-2 rounded-full bg-white/10 px-4 py-2 hover:bg-white/20"
                >
                  <Download className="h-4 w-4" />
                  Download
                </a>
              )}
            </div>
          </div>
          {(selectedIndex < items.length - 1 || page < pages) && (
            <button
              onClick={(event) => {
                event.stopPropagation();
                moveLightbox(1);
              }}
              className="absolute right-2 z-10 rounded-full bg-white/10 p-2 text-white sm:right-6"
              aria-label="Next"
            >
              <ArrowRight className="h-6 w-6" />
            </button>
          )}
        </div>
      )}
    </main>
  );
}
