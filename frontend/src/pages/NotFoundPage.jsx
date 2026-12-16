import { Link } from "react-router-dom";

export default function NotFoundPage() {
  return (
    <div className="card">
      <h1>Page Not Found</h1>
      <p className="muted">The requested route does not exist in Stage 1.</p>
      <Link to="/" className="button">
        Back to Foundation Status
      </Link>
    </div>
  );
}
