export function Arrow({ label }: { label: string }) {
  return (
    <svg className="arrow" viewBox="0 0 24 24" role="img" aria-label={label}>
      <path d="M5 12h14M13 6l6 6-6 6" />
    </svg>
  );
}
