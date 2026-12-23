import type { NextConfig } from "next";

// The browser talks only to the Next.js server; /api/* is proxied to FastAPI.
// This avoids CORS in production and keeps the backend URL out of client code.
const backend = process.env.BACKEND_URL ?? "http://localhost:8000";

const server: NextConfig = {
  output: "standalone",
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
};

// Single-container demo (deploy/Dockerfile): plain files in out/, served by FastAPI on the same origin.
const nextConfig: NextConfig = process.env.STATIC_EXPORT === "1" ? { output: "export" } : server;

export default nextConfig;
