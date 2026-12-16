export default function MovieGridSkeleton({ count = 6 }) {
  return (
    <div className="movie-grid" aria-busy="true" aria-label="Loading movies">
      {Array.from({ length: count }).map((_, index) => (
        <div key={index} className="movie-card skeleton-card">
          <div className="movie-poster-wrap skeleton-block" />
          <div className="movie-card-body">
            <div className="skeleton-line skeleton-line-lg" />
            <div className="skeleton-line skeleton-line-sm" />
          </div>
        </div>
      ))}
    </div>
  );
}
