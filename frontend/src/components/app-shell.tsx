"use client";

import type { Session } from "@supabase/supabase-js";
import {
  Bell, BookOpen, Columns3, FolderTree, Bot, Building2, Calculator, Database, Eye, FileBarChart, Flame, LayoutDashboard,
  LogOut, Menu, Receipt, MessageSquareText, Search, Settings, Swords, Telescope, User, X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { api, type DiscoveryRun } from "@/lib/api";
import { clearToken, getAuthMode, getToken } from "@/lib/auth";
import { supabase } from "@/lib/supabase";
import { cn, formatDate } from "@/lib/utils";

const NAV = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/discovery", label: "Product Discovery", icon: Telescope },
  { href: "/hot", label: "Hot Products", icon: Flame },
  { href: "/competitors", label: "Competitors", icon: Swords },
  { href: "/categories", label: "Category Explorer", icon: FolderTree },
  { href: "/compare", label: "Compare", icon: Columns3 },
  { href: "/profitability", label: "Profitability", icon: Calculator },
  { href: "/fees", label: "Amazon Fees", icon: Receipt },
  { href: "/reviews", label: "Review Intelligence", icon: MessageSquareText },
  { href: "/assistant", label: "AI Assistant", icon: Bot },
  { href: "/suppliers", label: "Suppliers", icon: Building2 },
  { href: "/sources", label: "Data Sources", icon: Database },
  { href: "/settings", label: "Investment Profile", icon: Settings },
];

// Modules from the brief that later phases add. Shown so the roadmap is visible, but not clickable.
const PLANNED = [
  { label: "Watchlist & Alerts", icon: Eye, phase: 7 },
  { label: "Reports", icon: FileBarChart, phase: 8 },
];

function NavLinks({ pathname, onNavigate }: { pathname: string | null; onNavigate?: () => void }) {
  return (
    <ul className="flex flex-col gap-1">
      {NAV.map(({ href, label, icon: Icon }) => {
        const active = pathname !== null && (href === "/" ? pathname === "/" : pathname.startsWith(href) || (href === "/discovery" && pathname.startsWith("/products")));
        return (
          <li key={href}>
            <Link href={href} onClick={onNavigate}
              className={cn("flex items-center gap-2.5 rounded-md px-3 py-2 text-sm", active ? "bg-primary/10 font-medium text-primary" : "text-slate-700 hover:bg-slate-100")}>
              <Icon className="h-4 w-4" />{label}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

function ActiveNavLinks({ onNavigate }: { onNavigate?: () => void }) {
  return <NavLinks pathname={usePathname()} onNavigate={onNavigate} />;
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <nav className="flex h-full flex-col gap-6 p-4">
      <div className="flex items-center gap-2 px-2">
        <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary text-white"><BookOpen className="h-4 w-4" /></div>
        <div className="leading-tight">
          <div className="text-sm font-semibold">Opportunity Intelligence</div>
          <div className="text-[11px] text-muted">Amazon India research</div>
        </div>
      </div>
      {/* The current path is only known at request time on dynamic routes, so highlight after it streams in */}
      <Suspense fallback={<NavLinks pathname={null} onNavigate={onNavigate} />}>
        <ActiveNavLinks onNavigate={onNavigate} />
      </Suspense>
      <div>
        <div className="px-3 pb-2 text-[11px] font-medium uppercase tracking-wide text-slate-400">Coming in later phases</div>
        <ul className="flex flex-col gap-0.5">
          {PLANNED.map(({ label, icon: Icon, phase }) => (
            <li key={label} className="flex cursor-not-allowed items-center gap-2.5 rounded-md px-3 py-1.5 text-sm text-slate-400" title={`Planned for phase ${phase}`}>
              <Icon className="h-4 w-4" />{label}<span className="ml-auto text-[10px]">P{phase}</span>
            </li>
          ))}
        </ul>
      </div>
    </nav>
  );
}

function Notifications() {
  const [open, setOpen] = useState(false);
  const [runs, setRuns] = useState<DiscoveryRun[]>([]);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    api<DiscoveryRun[]>("/discovery/runs?limit=8").then(setRuns).catch(() => setRuns([]));
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  return (
    <div className="relative" ref={ref}>
      <button aria-label="Notifications" onClick={() => setOpen(!open)} className="flex h-9 w-9 items-center justify-center rounded-md hover:bg-slate-100">
        <Bell className="h-4 w-4" />
      </button>
      {open && (
        <div className="absolute right-0 z-30 mt-2 w-80 rounded-lg border border-border bg-card p-2 shadow-lg">
          <div className="px-2 py-1 text-xs font-semibold">Recent discovery runs</div>
          {runs.length === 0 && <div className="px-2 py-3 text-xs text-muted">No runs yet.</div>}
          {runs.map((r) => (
            <div key={r.id} className="rounded-md px-2 py-2 text-xs hover:bg-slate-50">
              <div className="flex justify-between">
                <span className="font-medium">{r.source}</span>
                <span className={r.status === "failed" ? "text-red-700" : "text-emerald-700"}>{r.status}</span>
              </div>
              <div className="text-muted">
                {r.status === "failed" ? r.error : `${r.products_new} new, ${r.products_updated} updated`} · {formatDate(r.started_at, true)}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function UserMenu({ session, passwordMode }: { session: Session | null; passwordMode: boolean }) {
  const router = useRouter();
  const label = session?.user.email ?? (passwordMode ? "Owner" : "Demo user");
  return (
    <div className="flex items-center gap-2">
      <div className="hidden items-center gap-2 rounded-md px-2 py-1 sm:flex">
        <div className="flex h-7 w-7 items-center justify-center rounded-full bg-slate-200"><User className="h-3.5 w-3.5" /></div>
        <span className="max-w-40 truncate text-xs">{label}</span>
      </div>
      {session && supabase && (
        <button aria-label="Sign out" title="Sign out" onClick={async () => { await supabase!.auth.signOut(); router.replace("/login"); }}
          className="flex h-9 w-9 items-center justify-center rounded-md hover:bg-slate-100">
          <LogOut className="h-4 w-4" />
        </button>
      )}
      {passwordMode && (
        <button aria-label="Sign out" title="Sign out" onClick={() => { clearToken(); router.replace("/login"); }}
          className="flex h-9 w-9 items-center justify-center rounded-md hover:bg-slate-100">
          <LogOut className="h-4 w-4" />
        </button>
      )}
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [session, setSession] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);
  const [passwordMode, setPasswordMode] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [q, setQ] = useState("");

  useEffect(() => {
    if (!supabase) {
      // No Supabase: ask the backend whether a password is required.
      getAuthMode().then((mode) => {
        if (mode === "password" && !getToken()) { router.replace("/login"); return; }
        setPasswordMode(mode === "password");
        setReady(true);
      });
      return;
    }
    supabase.auth.getSession().then(({ data }) => {
      if (!data.session) router.replace("/login");
      else { setSession(data.session); setReady(true); }
    });
    const { data: sub } = supabase.auth.onAuthStateChange((_e, s) => setSession(s));
    return () => sub.subscription.unsubscribe();
  }, [router]);

  if (!ready) return <div className="p-10 text-sm text-muted">Checking sign-in…</div>;

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 overflow-y-auto border-r border-border bg-card lg:block"><Sidebar /></aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/30" onClick={() => setMobileOpen(false)} />
          <aside className="absolute left-0 top-0 h-full w-64 overflow-y-auto bg-card">
            <button aria-label="Close menu" className="absolute right-3 top-4" onClick={() => setMobileOpen(false)}><X className="h-4 w-4" /></button>
            <Sidebar onNavigate={() => setMobileOpen(false)} />
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-border bg-card/95 px-4 backdrop-blur">
          <button aria-label="Open menu" className="lg:hidden" onClick={() => setMobileOpen(true)}><Menu className="h-5 w-5" /></button>
          <form className="relative max-w-md flex-1" onSubmit={(e) => { e.preventDefault(); router.push(`/discovery?q=${encodeURIComponent(q)}`); }}>
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search products or ASINs…"
              className="h-9 w-full rounded-md border border-border bg-background pl-9 pr-3 text-sm outline-none focus:ring-2 focus:ring-primary/30" />
          </form>
          <div className="ml-auto flex items-center gap-1">
            <span className="hidden rounded-md bg-slate-100 px-2 py-1 text-[11px] text-slate-600 md:inline">Amazon.in · INR</span>
            <Notifications />
            <UserMenu session={session} passwordMode={passwordMode} />
          </div>
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 p-4 sm:p-6">{children}</main>
      </div>
    </div>
  );
}
