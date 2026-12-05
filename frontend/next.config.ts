import type { NextConfig } from "next";

// The browser calls /api/* on the frontend; src/app/api/[...path]/route.ts forwards it to the FastAPI
// backend at BACKEND_URL (server-side only). On Vercel, set BACKEND_URL to the backend project's address.

const nextConfig: NextConfig = {
  // Docker uses the standalone server; Vercel builds its own output.
  ...(process.env.VERCEL ? {} : { output: "standalone" as const }),
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
