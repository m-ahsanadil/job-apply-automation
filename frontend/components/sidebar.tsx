"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth-context";

const NAV = [
  { href: "/", label: "Dashboard", icon: "◧" },
  { href: "/profiles", label: "Profiles", icon: "👤" },
  { href: "/jobs", label: "Jobs", icon: "🗂" },
  { href: "/gigs", label: "Quick Gigs", icon: "⚡" },
  { href: "/linkedin", label: "LinkedIn Leads", icon: "in" },
  { href: "/applied", label: "Applied", icon: "✓" },
  { href: "/settings", label: "Settings", icon: "⚙" },
];

function toggleTheme() {
  const root = document.documentElement;
  const isDark = root.classList.toggle("dark");
  localStorage.theme = isDark ? "dark" : "light";
}

function Brand() {
  return (
    <>
      <div className="text-lg font-bold tracking-tight">Job Apply</div>
      <div className="text-xs text-slate-500 dark:text-slate-400">resume-driven automation</div>
    </>
  );
}

/** Nav links + account footer, shared by the desktop sidebar and the mobile drawer.
 * `touch` raises every target to at least 44px for the drawer. */
function NavContent({ touch = false }: { touch?: boolean }) {
  const pathname = usePathname();
  const { user, logout } = useAuth();
  const nav = user?.role === "admin" ? [...NAV, { href: "/admin", label: "Admin", icon: "🛡" }] : NAV;
  const size = touch ? " min-h-11" : "";

  return (
    <>
      <nav className="flex flex-col gap-1">
        {nav.map((item) => {
          const active =
            item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              aria-current={active ? "page" : undefined}
              className={`flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors${size} ${
                active
                  ? "bg-indigo-600 text-white"
                  : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
              }`}
            >
              <span className="w-4 text-center">{item.icon}</span>
              {item.label}
            </Link>
          );
        })}
      </nav>

      <div className="mt-auto space-y-1">
        {user && (
          <div className="px-3 py-2 text-xs text-slate-500 dark:text-slate-400">
            <div className="truncate font-medium text-slate-700 dark:text-slate-300">
              {user.display_name || user.phone}
            </div>
            <div className="truncate">
              {user.phone} · {user.role}
            </div>
          </div>
        )}
        <button
          onClick={toggleTheme}
          className={`w-full rounded-lg px-3 py-2 text-left text-sm text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800${size}`}
        >
          ☀ / ☾ Theme
        </button>
        {user && (
          <button
            onClick={logout}
            className={`w-full rounded-lg px-3 py-2 text-left text-sm text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800${size}`}
          >
            ⏻ Log out
          </button>
        )}
      </div>
    </>
  );
}

const FOCUSABLE = 'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** Below md: a top bar with a menu button that opens the nav as a modal drawer. */
function MobileNav() {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [openedAt, setOpenedAt] = useState(pathname);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const drawerRef = useRef<HTMLDivElement>(null);

  // Navigating from inside the drawer closes it.
  if (open && pathname !== openedAt) setOpen(false);

  useEffect(() => {
    if (!open) return;
    const drawer = drawerRef.current;
    const trigger = buttonRef.current;
    drawer?.querySelector<HTMLElement>(FOCUSABLE)?.focus();
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        setOpen(false);
        return;
      }
      if (e.key !== "Tab" || !drawer) return;
      const items = Array.from(drawer.querySelectorAll<HTMLElement>(FOCUSABLE));
      if (items.length === 0) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (e.shiftKey && (document.activeElement === first || !drawer.contains(document.activeElement))) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && (document.activeElement === last || !drawer.contains(document.activeElement))) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.body.style.overflow = previousOverflow;
      trigger?.focus();
    };
  }, [open]);

  return (
    <div className="md:hidden">
      <header className="flex items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-2 dark:border-slate-800 dark:bg-slate-950">
        <div>
          <Brand />
        </div>
        <button
          ref={buttonRef}
          type="button"
          onClick={() => {
            setOpenedAt(pathname);
            setOpen(true);
          }}
          aria-expanded={open}
          aria-controls="mobile-nav"
          aria-label="Open navigation"
          className="flex h-11 w-11 items-center justify-center rounded-lg border border-slate-300 text-lg text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
        >
          ☰
        </button>
      </header>

      {open && (
        <div className="fixed inset-0 z-50">
          <div className="absolute inset-0 bg-slate-950/60" aria-hidden="true" onClick={() => setOpen(false)} />
          <div
            ref={drawerRef}
            id="mobile-nav"
            role="dialog"
            aria-modal="true"
            aria-label="Navigation"
            className="absolute inset-y-0 left-0 flex w-72 max-w-[85vw] flex-col overflow-y-auto border-r border-slate-200 bg-white p-4 shadow-xl dark:border-slate-800 dark:bg-slate-950"
          >
            <div className="mb-6 flex items-start justify-between gap-3 px-2">
              <div>
                <Brand />
              </div>
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="Close navigation"
                className="-mr-2 flex h-11 w-11 items-center justify-center rounded-lg text-lg text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
              >
                ✕
              </button>
            </div>
            <NavContent touch />
          </div>
        </div>
      )}
    </div>
  );
}

export function Sidebar() {
  return (
    <>
      <MobileNav />
      <aside className="hidden w-56 shrink-0 flex-col border-r border-slate-200 bg-white p-4 md:flex dark:border-slate-800 dark:bg-slate-950">
        <div className="mb-8 px-2">
          <Brand />
        </div>
        <NavContent />
      </aside>
    </>
  );
}
