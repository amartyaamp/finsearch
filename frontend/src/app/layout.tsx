import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'FinSearch — Reverse Search for Stock Charts',
  description:
    'Time-series similarity search engine for stock charts: retrieve the closest historical 60-day price & volume windows across Nifty 50 and inspect how they played out.',
  keywords: ['time series similarity search', 'FAISS', 'stock chart search', 'NSE', 'Nifty 50', 'quantitative finance'],
  openGraph: {
    title: 'FinSearch — Reverse Search for Stock Charts',
    description:
      'Retrieve historical stock chart windows that match today using C++ FAISS vector search.',
    type: 'website',
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link
          href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600;700&display=swap"
          rel="stylesheet"
        />
      </head>
      <body>{children}</body>
    </html>
  );
}
