"use client";

import { usePathname } from "next/navigation";
import { DEMO_MODE } from "@/lib/api";
import { AuthProvider } from "@/lib/auth-context";
import { ScrapeProvider, useScrapeStatus } from "@/lib/scrape-context";
import { Sidebar } from "@/components/sidebar";

function BackgroundScrapeBanner() {
  const { jobs, gigs } = useScrapeStatus();
  if (!jobs.running && !gigs.running) return null;
  const labels = [jobs.running && "Jobs", gigs.running && "Quick Gigs"].filter(Boolean).join(" + ");
  return (
    <div className="fixed bottom-4 right-4 z-50 flex items-center gap-2 rounded-lg border border-indigo-300 bg-indigo-50 px-4 py-2 text-sm text-indigo-800 shadow-lg dark:border-indigo-800 dark:bg-indigo-950 dark:text-indigo-200">
      <span className="h-2 w-2 animate-pulse rounded-full bg-indigo-500" />
      Scraping {labels}… feel free to keep browsing, it'll keep running.
    </div>
  );
}

function DemoBanner() {
  return (
    <div
      role="note"
      className="border-b border-amber-200 bg-amber-50 px-4 py-2 text-center text-xs text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200"
    >
      Demo with sample data. Scraping, AI generation and applying run only in the full local app.
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const isLogin = pathname === "/login";

  return (
    <AuthProvider>
      <ScrapeProvider>
        {DEMO_MODE && <DemoBanner />}
        {isLogin ? (
          children
        ) : (
          <div className="flex min-h-screen flex-col md:flex-row">
            <Sidebar />
            <main className="min-w-0 flex-1 p-4 md:p-6 lg:p-10">{children}</main>
            <BackgroundScrapeBanner />
          </div>
        )}
      </ScrapeProvider>
    </AuthProvider>
  );
}
