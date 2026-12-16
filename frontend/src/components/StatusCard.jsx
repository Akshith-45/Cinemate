export default function StatusCard({ title, state, children }) {
  const statusLabel = state.loading
    ? "Checking..."
    : state.error
      ? "Unavailable"
      : "Connected";

  const badgeClass = state.loading
    ? "badge-neutral"
    : state.error
      ? "badge-error"
      : "badge-ok";

  return (
    <section className="card">
      <div className="card-header">
        <h2>{title}</h2>
        <span className={`badge ${badgeClass}`}>{statusLabel}</span>
      </div>

      {state.loading && <p className="muted">Contacting backend endpoint...</p>}

      {!state.loading && state.error && (
        <div className="alert alert-error" role="alert">
          <strong>{state.error.code}:</strong> {state.error.message}
        </div>
      )}

      {!state.loading && !state.error && children}
    </section>
  );
}
