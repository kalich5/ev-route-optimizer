import type { NextConfig } from "next";

// Read at build time and serialized into the standalone server; "ev-api" is the compose service name.
const apiUrl = process.env.API_INTERNAL_URL ?? "http://ev-api:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  output: "standalone",
  async headers() {
    // The browser must always revalidate the service worker, or users stay on an old version.
    return [
      {
        source: "/sw.js",
        headers: [
          { key: "Cache-Control", value: "no-cache, no-store, must-revalidate" },
          { key: "Content-Type", value: "application/javascript; charset=utf-8" },
        ],
      },
    ];
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/:path*` }];
  },
};

export default nextConfig;
