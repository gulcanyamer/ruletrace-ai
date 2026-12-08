import type { NextConfig } from "next";

// The browser talks only to the Next.js server; /api/* is proxied to FastAPI.
// This avoids CORS in production and keeps the backend URL out of client code.
const backend = process.env.BACKEND_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  output: "standalone",
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
};

export default nextConfig;
