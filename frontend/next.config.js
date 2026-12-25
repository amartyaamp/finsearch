/** @type {import('next').NextConfig} */
const nextConfig = {
  // Docker uses standalone output; Vercel uses its native Next.js runtime
  output: process.env.VERCEL ? undefined : 'standalone',
};

module.exports = nextConfig;
