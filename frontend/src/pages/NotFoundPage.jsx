import { Link } from "react-router-dom";

export default function NotFoundPage() {
  return (
    <div className="card">
      <h1>Page Not Found</h1>
      <p className="muted">The page you&apos;re looking for doesn&apos;t exist on RAID.</p>
      <Link to="/" className="button">
        Back to Discover
      </Link>
    </div>
  );
}
