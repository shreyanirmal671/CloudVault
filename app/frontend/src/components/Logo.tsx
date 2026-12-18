export default function Logo() {
  return (
    <span className="logo">
      <svg viewBox="0 0 32 32" width="28" height="28" aria-hidden="true">
        <rect width="32" height="32" rx="7" fill="var(--accent)" />
        <path d="M10 15v-3a6 6 0 0 1 12 0v3" fill="none" stroke="#fff" strokeWidth="2.5" />
        <rect x="8" y="15" width="16" height="11" rx="2.5" fill="#fff" />
      </svg>
      CloudVault
    </span>
  );
}
