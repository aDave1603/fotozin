import { useState } from "react";
import {
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  Camera,
  Check,
  ChevronDown,
  Images,
  Menu,
  QrCode,
  ScanFace,
  ShieldCheck,
  Sparkles,
  UsersRound,
  Video,
  X,
} from "lucide-react";
import { Link } from "react-router-dom";

const photos = {
  hero: "https://images.unsplash.com/photo-1519741497674-611481863552?auto=format&fit=crop&w=1400&q=85",
  couple: "https://images.unsplash.com/photo-1532712938310-34cb3982ef74?auto=format&fit=crop&w=900&q=85",
  celebration: "https://images.unsplash.com/photo-1511795409834-ef04bbd61622?auto=format&fit=crop&w=900&q=85",
  ceremony: "https://images.unsplash.com/photo-1523438885200-e635ba2c371e?auto=format&fit=crop&w=900&q=85",
  details: "https://images.unsplash.com/photo-1464366400600-7168b8af9bc3?auto=format&fit=crop&w=900&q=85",
  guests: "https://images.unsplash.com/photo-1511285560929-80b456fea0bc?auto=format&fit=crop&w=900&q=85",
};

const features = [
  {
    icon: ScanFace,
    title: "People, found naturally",
    description:
      "Consent-led AI groups familiar faces, so guests can find the moments they are part of.",
    tone: "sage",
  },
  {
    icon: Images,
    title: "A library that stays in order",
    description:
      "Manage photo and video uploads, publication, and event collections in one calm workspace.",
    tone: "sand",
  },
  {
    icon: ShieldCheck,
    title: "Private by design",
    description:
      "Password protection, expiry controls, and private media delivery keep each gallery in your hands.",
    tone: "clay",
  },
  {
    icon: QrCode,
    title: "One scan to the story",
    description:
      "Create event QR codes that take guests straight to the right gallery.",
    tone: "blue",
  },
  {
    icon: UsersRound,
    title: "Guests come right in",
    description:
      "Share a link or QR code. Guests can explore without creating an account.",
    tone: "rose",
  },
  {
    icon: Camera,
    title: "Made for your studio",
    description:
      "Create events, organize delivery, and understand gallery activity from one photographer dashboard.",
    tone: "lavender",
  },
];

const steps = [
  {
    number: "01",
    title: "Create your event",
    description:
      "Set up a beautiful, private home for every celebration in just a few moments.",
  },
  {
    number: "02",
    title: "Bring every frame together",
    description:
      "Upload your photos and videos, then organize what is ready to share.",
  },
  {
    number: "03",
    title: "Share with one scan",
    description:
      "Generate an event QR code or send a direct gallery link to your guests.",
  },
  {
    number: "04",
    title: "Let guests relive it",
    description:
      "Guests browse the gallery and discover People collections, no account needed.",
  },
];

const navItems = [
  ["Home", "home"],
  ["Features", "features"],
  ["How it works", "how-it-works"],
  ["Pricing", "pricing"],
];

function Brand({ onClick }) {
  return (
    <a
      href="#home"
      onClick={onClick}
      className="group inline-flex items-center gap-2.5"
      aria-label="FotoZin home"
    >
      <span className="flex h-10 w-10 items-center justify-center rounded-full border border-slate-700 text-slate-200 transition group-hover:border-indigo-400 group-hover:bg-slate-800">
        <Camera className="h-[18px] w-[18px]" strokeWidth={1.5} />
      </span>
      <span className="font-serif text-[25px] leading-none tracking-[-0.06em] text-white">
        FotoZin
      </span>
    </a>
  );
}

function PhotoFrame({ src, alt, className = "", priority = false }) {
  return (
    <div className={`relative overflow-hidden bg-slate-800 ${className}`}>
      <div
        aria-hidden="true"
        className="absolute inset-0 bg-gradient-to-br from-slate-700 via-slate-800 to-slate-900"
      />
      <img
        src={src}
        alt={alt}
        loading={priority ? "eager" : "lazy"}
        fetchPriority={priority ? "high" : "auto"}
        decoding="async"
        onError={(event) => {
          event.currentTarget.style.display = "none";
        }}
        className="relative h-full w-full object-cover transition duration-700 ease-out group-hover:scale-[1.035]"
      />
    </div>
  );
}

function SectionEyebrow({ children, light = false }) {
  return (
    <p
      className={`mb-4 text-[11px] font-semibold uppercase tracking-[0.22em] ${
        light ? "text-indigo-200" : "text-indigo-300"
      }`}
    >
      {children}
    </p>
  );
}

function MarketingHomePage() {
  const [menuOpen, setMenuOpen] = useState(false);

  function scrollToSection(event, sectionId) {
    event.preventDefault();
    document.getElementById(sectionId)?.scrollIntoView({ behavior: "smooth" });
    setMenuOpen(false);
  }

  return (
    <main
      id="marketing-home"
      className="min-h-screen overflow-hidden bg-slate-950 font-sans text-slate-100 selection:bg-indigo-500/30 selection:text-white"
    >
      <header className="absolute inset-x-0 top-0 z-30">
        <div className="mx-auto flex max-w-[1440px] items-center justify-between px-5 py-5 sm:px-8 lg:px-14 lg:py-7">
          <Brand onClick={(event) => scrollToSection(event, "home")} />

          <nav
            aria-label="Main navigation"
            className="hidden items-center gap-8 md:flex"
          >
            {navItems.map(([label, sectionId]) => (
              <a
                key={sectionId}
                href={`#${sectionId}`}
                onClick={(event) => scrollToSection(event, sectionId)}
                className="text-[13px] text-slate-300 transition hover:text-white"
              >
                {label}
              </a>
            ))}
          </nav>

          <div className="hidden items-center gap-5 md:flex">
            <Link
              to="/login"
              className="text-[13px] font-medium text-slate-300 transition hover:text-white"
            >
              Log in
            </Link>
            <Link
              to="/register/photographer"
              className="group inline-flex items-center gap-2 rounded-full bg-indigo-600 px-5 py-3 text-[13px] font-medium text-white transition hover:bg-indigo-500"
            >
              Get started
              <ArrowUpRight className="h-3.5 w-3.5 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />
            </Link>
          </div>

          <button
            type="button"
            aria-label={menuOpen ? "Close navigation" : "Open navigation"}
            aria-expanded={menuOpen}
            aria-controls="mobile-navigation"
            onClick={() => setMenuOpen((open) => !open)}
            className="flex h-10 w-10 items-center justify-center rounded-full border border-slate-700 text-slate-100 md:hidden"
          >
            {menuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>

        {menuOpen && (
          <nav
            id="mobile-navigation"
            aria-label="Mobile navigation"
            className="mx-4 rounded-2xl border border-slate-800 bg-slate-900 p-3 shadow-xl md:hidden"
          >
            {navItems.map(([label, sectionId]) => (
              <a
                key={sectionId}
                href={`#${sectionId}`}
                onClick={(event) => scrollToSection(event, sectionId)}
                className="flex items-center justify-between rounded-xl px-4 py-3 text-sm text-slate-300 hover:bg-slate-800"
              >
                {label}
                <ArrowDownRight className="h-4 w-4 text-indigo-300" />
              </a>
            ))}
            <div className="mt-2 grid grid-cols-2 gap-2 border-t border-slate-800 pt-3">
              <Link
                to="/login"
                onClick={() => setMenuOpen(false)}
                className="rounded-full px-4 py-3 text-center text-sm font-medium text-slate-300 hover:bg-slate-800"
              >
                Log in
              </Link>
              <Link
                to="/register/photographer"
                onClick={() => setMenuOpen(false)}
                className="rounded-full bg-indigo-600 px-4 py-3 text-center text-sm font-medium text-white hover:bg-indigo-500"
              >
                Get started
              </Link>
            </div>
          </nav>
        )}
      </header>

      <section
        id="home"
        className="relative mx-auto grid min-h-[760px] max-w-[1440px] items-center gap-12 px-5 pb-20 pt-32 sm:px-8 md:min-h-[810px] lg:grid-cols-[0.92fr_1.08fr] lg:gap-8 lg:px-14 lg:pb-24 lg:pt-36"
      >
        <div className="relative z-10 max-w-[610px] animate-[marketingFadeInUp_700ms_ease-out_both]">
          <SectionEyebrow>For the stories worth keeping</SectionEyebrow>
          <h1 className="font-serif text-[clamp(3.35rem,7.3vw,6.45rem)] leading-[0.93] tracking-[-0.065em] text-white">
            Every Moment.
            <span className="mt-1 block font-normal italic text-indigo-300">
              Beautifully
            </span>
            Preserved.
          </h1>
          <p className="mt-7 max-w-[440px] text-base leading-7 text-slate-300 sm:text-[17px] sm:leading-8">
            A thoughtful home for your event photos and films. Create private
            galleries, share them in a scan, and make every guest feel part of
            the story.
          </p>
          <div className="mt-8 flex flex-wrap items-center gap-4">
            <Link
              to="/register/photographer"
              className="group inline-flex items-center gap-3 rounded-full bg-indigo-600 px-6 py-3.5 text-sm font-medium text-white transition hover:bg-indigo-500"
            >
              Get started
              <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
            </Link>
            <a
              href="#features"
              onClick={(event) => scrollToSection(event, "features")}
              className="inline-flex items-center gap-2 px-2 py-3 text-sm font-medium text-slate-300 transition hover:text-indigo-300"
            >
              Explore features
              <ChevronDown className="h-4 w-4" />
            </a>
          </div>
          <div className="mt-12 flex items-center gap-3 text-xs text-slate-400">
            <span className="flex -space-x-2">
              {["A", "M", "S"].map((letter, index) => (
                <span
                  key={letter}
                  className={`flex h-8 w-8 items-center justify-center rounded-full border-2 border-slate-950 font-serif text-xs ${
                    index === 0
                      ? "bg-amber-500/80"
                      : index === 1
                        ? "bg-emerald-500/80"
                        : "bg-rose-500/80"
                  }`}
                >
                  {letter}
                </span>
              ))}
            </span>
            <span>For the people behind every beautiful frame</span>
          </div>
        </div>

        <div className="group relative mx-auto h-[450px] w-full max-w-[640px] animate-[marketingFadeInUp_900ms_ease-out_both] sm:h-[540px] lg:h-[610px]">
          <div className="absolute right-[4%] top-[2%] h-[82%] w-[72%] rotate-[2.5deg] rounded-[2rem] bg-slate-800" />
          <PhotoFrame
            src={photos.hero}
            alt="A wedding bouquet and dress in warm ceremony light"
            priority
            className="absolute right-[8%] top-0 h-[82%] w-[72%] rounded-[1.75rem] shadow-[0_30px_90px_-40px_rgba(54,48,37,0.5)]"
          />
          <PhotoFrame
            src={photos.ceremony}
            alt="A ceremony arch framed by greenery and soft light"
            className="absolute bottom-[2%] left-[3%] h-[43%] w-[43%] rounded-[1.5rem] border-[7px] border-slate-950 shadow-[0_24px_70px_-35px_rgba(0,0,0,0.55)]"
          />
          <div className="absolute bottom-[11%] right-[4%] max-w-[210px] rounded-2xl border border-slate-700 bg-slate-900/95 p-4 shadow-xl backdrop-blur">
            <div className="flex items-center justify-between">
              <span className="text-[10px] font-semibold uppercase tracking-[0.16em] text-indigo-300">
                The day, together
              </span>
              <Sparkles className="h-4 w-4 text-indigo-300" />
            </div>
            <p className="mt-2 font-serif text-lg leading-tight text-white">
              A gallery made to be revisited.
            </p>
            <div className="mt-3 flex items-center gap-2 text-[11px] text-slate-400">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
              Private. Personal. Yours.
            </div>
          </div>
          <div className="absolute left-[8%] top-[10%] -rotate-6 rounded-full border border-slate-700 bg-slate-900/80 px-4 py-2 text-[10px] uppercase tracking-[0.18em] text-slate-300 backdrop-blur">
            Moments in their best light
          </div>
        </div>
      </section>

      <div className="border-y border-slate-800 bg-slate-900/70">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-center gap-x-10 gap-y-3 px-5 py-5 text-center sm:px-8 lg:justify-between lg:px-14">
          <p className="text-[10px] font-semibold uppercase tracking-[0.2em] text-slate-400">
            Made for the moments that matter
          </p>
          <div className="flex flex-wrap items-center justify-center gap-x-7 gap-y-2 text-xs text-slate-300">
            <span className="inline-flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-indigo-300" />
              Private galleries
            </span>
            <span className="inline-flex items-center gap-2">
              <QrCode className="h-4 w-4 text-indigo-300" />
              Effortless sharing
            </span>
            <span className="inline-flex items-center gap-2">
              <UsersRound className="h-4 w-4 text-indigo-300" />
              Guest friendly
            </span>
          </div>
        </div>
      </div>

      <section
        id="gallery"
        className="mx-auto max-w-[1440px] px-5 py-24 sm:px-8 sm:py-28 lg:px-14 lg:py-36"
      >
        <div className="grid gap-8 lg:grid-cols-[0.7fr_1.3fr] lg:items-end">
          <div className="max-w-[490px]">
            <SectionEyebrow>A gallery, not a file dump</SectionEyebrow>
            <h2 className="font-serif text-4xl leading-[1.05] tracking-[-0.05em] text-white sm:text-5xl">
              Let the photographs
              <span className="block italic text-indigo-300">take their time.</span>
            </h2>
          </div>
          <div className="flex flex-col justify-between gap-5 sm:flex-row sm:items-end">
            <p className="max-w-[390px] text-sm leading-6 text-slate-400">
              Your work deserves a presentation as thoughtful as the day you
              captured it. A private, considered space for every frame.
            </p>
            <a
              href="#how-it-works"
              onClick={(event) => scrollToSection(event, "how-it-works")}
              className="inline-flex shrink-0 items-center gap-2 text-sm font-medium text-slate-300 transition hover:text-indigo-300"
            >
              See how it works <ArrowRight className="h-4 w-4" />
            </a>
          </div>
        </div>

        <div className="mt-10 grid auto-rows-[150px] grid-cols-2 gap-3 sm:auto-rows-[190px] sm:gap-4 lg:auto-rows-[220px] lg:grid-cols-12">
          <div className="group relative col-span-2 row-span-2 overflow-hidden rounded-[1.5rem] sm:col-span-1 lg:col-span-5">
            <PhotoFrame
              src={photos.couple}
              alt="Newlyweds walking together after their ceremony"
              className="h-full w-full"
            />
            <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/60 to-transparent p-5 pt-14 text-white">
              <p className="font-serif text-xl">The just-married glow</p>
              <p className="mt-1 text-[11px] text-white/75">A quiet frame from a big day</p>
            </div>
          </div>
          <div className="group relative col-span-1 row-span-2 overflow-hidden rounded-[1.5rem] lg:col-span-4">
            <PhotoFrame
              src={photos.celebration}
              alt="A warmly lit wedding reception ready for guests"
              className="h-full w-full"
            />
            <div className="absolute left-4 top-4 flex items-center gap-2 rounded-full bg-slate-900/90 px-3 py-1.5 text-[10px] font-medium text-slate-100 backdrop-blur">
              <Video className="h-3.5 w-3.5" />
              Films, too
            </div>
          </div>
          <div className="group relative col-span-1 row-span-1 overflow-hidden rounded-[1.5rem] lg:col-span-3">
            <PhotoFrame
              src={photos.details}
              alt="Thoughtful details arranged for an intimate celebration"
              className="h-full w-full"
            />
          </div>
          <div className="group relative col-span-1 row-span-1 overflow-hidden rounded-[1.5rem] lg:col-span-3">
            <PhotoFrame
              src={photos.guests}
              alt="Friends celebrating together at an outdoor wedding"
              className="h-full w-full"
            />
          </div>
          <div className="group relative col-span-1 row-span-1 overflow-hidden rounded-[1.5rem] lg:col-span-3">
            <PhotoFrame
              src={photos.ceremony}
              alt="An outdoor wedding ceremony framed by foliage"
              className="h-full w-full"
            />
          </div>
          <div className="col-span-2 flex items-center justify-between rounded-[1.5rem] border border-slate-800 bg-slate-900/70 px-5 py-4 sm:col-span-1 lg:col-span-3 lg:px-6">
            <div>
              <p className="font-serif text-xl text-slate-100">Every frame, in its place.</p>
              <p className="mt-1 text-xs leading-5 text-slate-400">
                Photos, films, and the people in them.
              </p>
            </div>
            <Images className="h-6 w-6 shrink-0 text-indigo-300" strokeWidth={1.4} />
          </div>
        </div>
      </section>

      <section id="features" className="border-y border-slate-800 bg-slate-900/50">
        <div className="mx-auto max-w-[1440px] px-5 py-24 sm:px-8 sm:py-28 lg:px-14 lg:py-36">
          <div className="grid gap-8 lg:grid-cols-[0.8fr_1.2fr] lg:items-end">
            <div>
              <SectionEyebrow>Good things, thoughtfully together</SectionEyebrow>
              <h2 className="max-w-[510px] font-serif text-4xl leading-[1.04] tracking-[-0.05em] text-white sm:text-5xl">
                All the little things
                <span className="block italic text-indigo-300">that make a big day.</span>
              </h2>
            </div>
            <p className="max-w-[420px] text-sm leading-6 text-slate-400 lg:justify-self-end">
              Less time arranging files. More time making photographs people
              will keep coming back to.
            </p>
          </div>

          <div className="mt-12 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {features.map(({ icon: Icon, title, description, tone }, index) => (
              <article
                key={title}
                className={`group min-h-[230px] rounded-[1.4rem] border border-slate-800 p-6 transition duration-300 hover:-translate-y-1 hover:border-indigo-500/50 hover:shadow-[0_20px_50px_-35px_rgba(0,0,0,0.8)] sm:p-7 ${
                  index === 0
                    ? "bg-slate-800/80"
                    : index === 3
                      ? "bg-slate-900"
                      : "bg-slate-900/70"
                }`}
              >
                <span
                  className={`flex h-11 w-11 items-center justify-center rounded-full ${
                    tone === "sage"
                      ? "bg-emerald-500/10 text-emerald-300"
                      : tone === "sand"
                        ? "bg-amber-500/10 text-amber-300"
                        : tone === "clay"
                          ? "bg-orange-500/10 text-orange-300"
                          : tone === "blue"
                            ? "bg-sky-500/10 text-sky-300"
                            : tone === "rose"
                              ? "bg-rose-500/10 text-rose-300"
                              : "bg-violet-500/10 text-violet-300"
                  }`}
                >
                  <Icon className="h-5 w-5" strokeWidth={1.6} />
                </span>
                <h3 className="mt-7 font-serif text-[23px] tracking-[-0.035em] text-slate-100">
                  {title}
                </h3>
                <p className="mt-2 max-w-[310px] text-sm leading-6 text-slate-400">
                  {description}
                </p>
                <ArrowUpRight className="mt-5 h-4 w-4 text-indigo-300 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />
              </article>
            ))}
          </div>
        </div>
      </section>

      <section
        id="how-it-works"
        className="mx-auto grid max-w-[1440px] gap-14 px-5 py-24 sm:px-8 sm:py-28 lg:grid-cols-[0.85fr_1.15fr] lg:gap-24 lg:px-14 lg:py-36"
      >
        <div className="relative">
          <div className="max-w-[450px] lg:sticky lg:top-16">
            <SectionEyebrow>A little less logistics</SectionEyebrow>
            <h2 className="font-serif text-4xl leading-[1.04] tracking-[-0.05em] text-white sm:text-5xl">
              From your camera
              <span className="block italic text-indigo-300">to their keepsake.</span>
            </h2>
            <p className="mt-6 max-w-[380px] text-sm leading-6 text-slate-400">
              Four simple steps from the last shutter to the first time someone
              finds their favourite photograph.
            </p>
            <div className="group relative mt-9 h-[300px] overflow-hidden rounded-[1.5rem] sm:h-[360px]">
              <PhotoFrame
                src={photos.guests}
                alt="Friends sharing a joyful moment at a celebration"
                className="h-full w-full"
              />
              <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/65 to-transparent p-5 pt-16 text-white">
                <p className="font-serif text-xl">The day keeps giving.</p>
                <p className="mt-1 text-xs text-white/75">Long after the last dance.</p>
              </div>
            </div>
          </div>
        </div>

        <div className="divide-y divide-slate-800">
          {steps.map((step) => (
            <article
              key={step.number}
              className="grid gap-4 py-7 first:pt-0 last:pb-0 sm:grid-cols-[70px_1fr] sm:gap-6 sm:py-9"
            >
              <span className="font-serif text-sm italic text-indigo-300">
                {step.number}
              </span>
              <div>
                <h3 className="font-serif text-2xl tracking-[-0.035em] text-slate-100 sm:text-[28px]">
                  {step.title}
                </h3>
                <p className="mt-2 max-w-[440px] text-sm leading-6 text-slate-400">
                  {step.description}
                </p>
              </div>
            </article>
          ))}
          <div className="mt-8 rounded-[1.5rem] border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
            <div className="flex items-start gap-3">
              <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-indigo-500/10 text-indigo-300">
                <Check className="h-4 w-4" />
              </span>
              <div>
                <p className="font-medium text-slate-100">No guest accounts to manage</p>
                <p className="mt-1 text-sm leading-6 text-slate-400">
                  Guests open a shared gallery directly. The experience stays
                  simple from the first scan.
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section id="pricing" className="bg-slate-900/40">
        <div className="mx-auto grid max-w-[1440px] gap-10 px-5 py-20 sm:px-8 sm:py-24 lg:grid-cols-[0.9fr_1.1fr] lg:items-center lg:px-14 lg:py-28">
          <div>
            <SectionEyebrow>Pricing, without guesswork</SectionEyebrow>
            <h2 className="max-w-[520px] font-serif text-4xl leading-[1.04] tracking-[-0.05em] text-white sm:text-5xl">
              The right space
              <span className="block italic text-indigo-300">for your studio.</span>
            </h2>
            <p className="mt-5 max-w-[440px] text-sm leading-6 text-slate-400">
              Current plans and included storage are available in your secure
              account. We keep this page price-free rather than publish details
              that may be out of date.
            </p>
          </div>
          <div className="rounded-[1.75rem] border border-slate-800 bg-slate-950/80 p-6 sm:p-9">
            <div className="flex items-start justify-between gap-4">
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-[0.2em] text-indigo-300">
                  For photography studios
                </p>
                <h3 className="mt-3 font-serif text-3xl tracking-[-0.04em] text-slate-100">
                  A more considered way to deliver.
                </h3>
              </div>
              <Sparkles className="mt-1 h-5 w-5 shrink-0 text-indigo-300" />
            </div>
            <ul className="mt-6 space-y-3 border-t border-slate-800 pt-5 text-sm text-slate-300">
              {[
                "Private event galleries",
                "Photo and video management",
                "Guest QR sharing and People discovery",
              ].map((item) => (
                <li key={item} className="flex items-center gap-2.5">
                  <Check className="h-4 w-4 shrink-0 text-emerald-400" />
                  {item}
                </li>
              ))}
            </ul>
            <div className="mt-7 flex flex-wrap items-center gap-4">
              <Link
                to="/register/photographer"
                className="group inline-flex items-center gap-2 rounded-full bg-indigo-600 px-5 py-3 text-sm font-medium text-white transition hover:bg-indigo-500"
              >
                Create your studio account
                <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
              </Link>
              <Link
                to="/login"
                className="text-sm font-medium text-slate-300 underline decoration-indigo-400/60 underline-offset-4 transition hover:text-white"
              >
                Already with us? Log in
              </Link>
            </div>
          </div>
        </div>
      </section>

      <section className="relative overflow-hidden border-y border-slate-800 bg-slate-900/70 text-slate-100">
        <div className="absolute -right-20 -top-32 h-[440px] w-[440px] rounded-full border border-white/[0.08]" />
        <div className="absolute -right-4 -top-16 h-[310px] w-[310px] rounded-full border border-white/[0.08]" />
        <div className="relative mx-auto grid max-w-[1440px] gap-8 px-5 py-20 sm:px-8 sm:py-24 lg:grid-cols-[1fr_auto] lg:items-end lg:px-14 lg:py-28">
          <div className="max-w-[720px]">
            <SectionEyebrow light>The last frame is only the beginning</SectionEyebrow>
            <h2 className="font-serif text-4xl leading-[1.02] tracking-[-0.055em] sm:text-6xl">
              Your Memories Deserve
              <span className="block italic text-indigo-300">More Than a Folder.</span>
            </h2>
            <p className="mt-5 max-w-[480px] text-sm leading-6 text-white/65">
              Give every celebration a place to live, and every guest a reason to return.
            </p>
          </div>
          <Link
            to="/register/photographer"
            className="group inline-flex w-fit items-center gap-3 rounded-full bg-indigo-600 px-6 py-3.5 text-sm font-medium text-white transition hover:bg-indigo-500"
          >
            Get started
            <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
          </Link>
        </div>
      </section>

      <footer className="border-t border-slate-800 bg-slate-950">
        <div className="mx-auto flex max-w-[1440px] flex-col gap-7 px-5 py-8 sm:px-8 md:flex-row md:items-center md:justify-between lg:px-14">
          <Brand onClick={(event) => scrollToSection(event, "home")} />
          <p className="text-xs text-slate-500">
            © {new Date().getFullYear()} FotoZin. Every moment, thoughtfully kept.
          </p>
          <nav aria-label="Footer navigation" className="flex flex-wrap gap-x-5 gap-y-2 text-xs text-slate-400">
            {navItems.map(([label, sectionId]) => (
              <a
                key={sectionId}
                href={`#${sectionId}`}
                onClick={(event) => scrollToSection(event, sectionId)}
                className="transition hover:text-white"
              >
                {label}
              </a>
            ))}
            <Link to="/login" className="transition hover:text-white">
              Log in
            </Link>
          </nav>
        </div>
      </footer>
    </main>
  );
}

export default MarketingHomePage;
