"use client";

export default function Error({
  reset,
}: {
  reset: () => void;
}) {
  return (
    <main role="alert">
      <p className="eyebrow">Operational dashboard</p>
      <h1>Signals are unavailable</h1>
      <p className="muted">
        The backend did not return dashboard data. No trading action was taken.
      </p>
      <button type="button" onClick={reset}>Try again</button>
    </main>
  );
}
