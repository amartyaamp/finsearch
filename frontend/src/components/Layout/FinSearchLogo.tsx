// ============================================================
// src/components/Layout/FinSearchLogo.tsx
// Echo Wave brand mark — solid indigo query waveform paired
// with a dashed emerald matched historical wave.
// ============================================================

interface Props {
  size?: number;
}

export function FinSearchLogo({ size = 30 }: Props) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="finsearch-nav-bg" x1="0" y1="0" x2="32" y2="32" gradientUnits="userSpaceOnUse">
          <stop stopColor="#1e293b" />
          <stop offset="1" stopColor="#0f172a" />
        </linearGradient>
      </defs>
      <rect
        width="32"
        height="32"
        rx="8"
        fill="url(#finsearch-nav-bg)"
        stroke="#334155"
        strokeWidth="1.2"
      />
      <path
        d="M5 21.5L10.5 16.5L15 19.5L21 11.5L26.5 14"
        stroke="#10b981"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeDasharray="2.5 2.5"
        opacity="0.9"
      />
      <path
        d="M5 18.5L10.5 13L15 16L21 8.5L26.5 11"
        stroke="#818cf8"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="21" cy="8.5" r="2.1" fill="#e0e7ff" />
    </svg>
  );
}
