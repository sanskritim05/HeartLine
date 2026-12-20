import type { NextConfig } from "next";

// Every dashboard page shows live, per-nurse clinical data, so we use the
// standard dynamic rendering model (Cache Components off).
const nextConfig: NextConfig = {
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
