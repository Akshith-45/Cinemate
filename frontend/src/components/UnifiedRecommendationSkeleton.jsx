export default function UnifiedRecommendationSkeleton({ count = 6 }) {
  return (
    <div
      className="unified-rec-grid"
      aria-busy="true"
      aria-label="Recommendation placeholders"
      data-testid="unified-rec-skeleton"
    >
      {Array.from({ length: count }).map((_, index) => (
        <div key={index} className="movie-card intelligent-rec-card skeleton-card">
          <div className="movie-poster-wrap skeleton-block" />
          <div className="movie-card-body stack-xs">
            <div className="skeleton-pill" />
            <div className="skeleton-line skeleton-line-lg" />
            <div className="skeleton-line skeleton-line-sm" />
            <div className="skeleton-line skeleton-line-expl" />
          </div>
        </div>
      ))}
    </div>
  );
}
