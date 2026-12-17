import type { NextConfig } from "next";

// The browser may call only this site and the backend (NEXT_PUBLIC_API_URL,
// same default as lib/api.ts). The demo build never calls the backend.
const apiOrigin = (() => {
  if (process.env.NEXT_PUBLIC_DEMO_MODE === "true") return "";
  try {
    return new URL(process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").origin;
  } catch {
    return "";
  }
})();

// The layout inlines a tiny theme script and Next.js inlines its bootstrap
// scripts, so script-src needs 'unsafe-inline'; dev also needs 'unsafe-eval'.
const isDev = process.env.NODE_ENV !== "production";
const contentSecurityPolicy = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  `connect-src 'self'${apiOrigin ? ` ${apiOrigin}` : ""}`,
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Content-Security-Policy", value: contentSecurityPolicy },
];

const nextConfig: NextConfig = {
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
  turbopack: {
    root: __dirname,
  },
  // Always inline the demo flag (default "false") so a normal build can drop
  // the demo client and its fixtures as dead code. Only "true" enables it.
  env: {
    NEXT_PUBLIC_DEMO_MODE: process.env.NEXT_PUBLIC_DEMO_MODE === "true" ? "true" : "false",
  },
};

export default nextConfig;
