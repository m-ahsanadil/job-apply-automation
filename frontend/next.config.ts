import type { NextConfig } from "next";

const nextConfig: NextConfig = {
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
