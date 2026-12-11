import { useState } from "react";
import { Camera, LogOut, Menu, ShieldCheck, X } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

const ROLE_LABELS = {
  super_admin: { label: "Super Admin", icon: ShieldCheck, color: "bg-amber-500/15 text-amber-300 border-amber-500/30" },
  photographer: { label: "Photographer Studio", icon: Camera, color: "bg-indigo-500/15 text-indigo-300 border-indigo-500/30" },
};

export default function DashboardLayout({ title, subtitle, navItems = [], children }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [activeNavItem, setActiveNavItem] = useState(
    () => navItems.find((item) => item.active)?.label || navItems[0]?.label || ""
  );

  const roleMeta = ROLE_LABELS[user?.role] || ROLE_LABELS.photographer;
  const RoleIcon = roleMeta.icon;

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 lg:flex">
      {/* Mobile overlay */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/60 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r border-slate-800 bg-slate-900/95 transition-transform lg:static lg:translate-x-0 ${
          sidebarOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex h-16 items-center justify-between border-b border-slate-800 px-5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-600 text-white shadow-sm">
              <Camera className="h-5 w-5" />
            </div>
            <span className="text-lg font-bold tracking-tight text-white">FotoZin</span>
          </div>
          <button
            type="button"
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 lg:hidden"
            onClick={() => setSidebarOpen(false)}
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="px-4 py-4">
          <div className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium ${roleMeta.color}`}>
            <RoleIcon className="h-3.5 w-3.5" />
            {roleMeta.label}
          </div>
        </div>

        <nav className="flex-1 space-y-1 px-3">
          {navItems.map((item) => {
            const Icon = item.icon;
            const content = (
              <>
                <span className="flex items-center gap-2.5">
                  <Icon className="h-4 w-4" />
                  {item.label}
                </span>
                {item.badge && (
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] uppercase tracking-wider text-slate-400">
                    {item.badge}
                  </span>
                )}
              </>
            );
            const className = `flex items-center justify-between rounded-lg px-3 py-2.5 text-sm font-medium ${
              (item.active ?? activeNavItem === item.label)
                ? "border border-indigo-500/30 bg-indigo-600/20 text-indigo-300"
                : "text-slate-400 hover:bg-slate-800/70 hover:text-slate-200"
            }`;
            return item.targetId ? (
              <button
                key={item.label}
                type="button"
                onClick={() => {
                  setActiveNavItem(item.label);
                  document
                    .getElementById(item.targetId)
                    ?.scrollIntoView({ behavior: "smooth", block: "start" });
                  setSidebarOpen(false);
                }}
                className={`${className} w-full text-left`}
              >
                {content}
              </button>
            ) : item.onClick ? (
              <button
                key={item.label}
                type="button"
                onClick={() => {
                  setActiveNavItem(item.label);
                  item.onClick();
                  setSidebarOpen(false);
                }}
                className={`${className} w-full text-left`}
              >
                {content}
              </button>
            ) : item.to ? (
              <Link
                key={item.label}
                to={item.to}
                onClick={() => {
                  setActiveNavItem(item.label);
                  setSidebarOpen(false);
                }}
                className={className}
              >
                {content}
              </Link>
            ) : (
              <div key={item.label} className={className}>
                {content}
              </div>
            );
          })}
        </nav>

        <div className="border-t border-slate-800 p-4">
          <div className="mb-3 truncate">
            <p className="truncate text-sm font-medium text-white">{user?.full_name}</p>
            <p className="truncate text-xs text-slate-400">{user?.email}</p>
          </div>
          <button
            type="button"
            onClick={handleLogout}
            className="flex w-full items-center justify-center gap-2 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-2 text-sm font-medium text-slate-200 transition hover:bg-slate-800 hover:text-white"
          >
            <LogOut className="h-4 w-4" />
            Sign Out
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex flex-1 flex-col">
        <header className="flex h-16 items-center justify-between border-b border-slate-800 bg-slate-900/60 px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="rounded-lg p-2 text-slate-400 hover:bg-slate-800 lg:hidden"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div>
              <h1 className="text-lg font-semibold text-white">{title}</h1>
              {subtitle && <p className="text-xs text-slate-400">{subtitle}</p>}
            </div>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 lg:p-8">{children}</main>
      </div>
    </div>
  );
}
