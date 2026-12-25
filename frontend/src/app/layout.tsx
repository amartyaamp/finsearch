import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'FinSearch — Historical Base-Rate & Pattern Explorer',
  description:
    'Explore historical price-and-volume analogues across 5 years of Nifty 50 & Bank Nifty history using Z-score normalization and FAISS similarity search. Historical base rates only — not financial advice.',
  keywords: ['NSE', 'Nifty 50', 'historical base rates', 'pattern search', 'FAISS', 'technical analysis'],
  openGraph: {
    title: 'FinSearch — Historical Base-Rate & Pattern Explorer',
    description:
      'Find historical price-and-volume setups across Nifty 50 that resemble the last 60 trading days — and inspect their historical base-rate outcomes.',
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
