import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  fetchPersonDetails,
  getTmdbImageUrl,
  searchPeople,
} from "../api/movieApi";
import MovieCard from "../components/MovieCard";

export default function PersonDetailPage() {
  const { personId } = useParams();
  const navigate = useNavigate();

  const [searchInput, setSearchInput] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [searchResults, setSearchResults] = useState([]);
  const [searchLoading, setSearchLoading] = useState(false);

  const [person, setPerson] = useState(null);
  const [loading, setLoading] = useState(Boolean(personId));
  const [error, setError] = useState("");
  const [activeTab, setActiveTab] = useState("known_for");

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQuery(searchInput.trim()), 300);
    return () => clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    if (!debouncedQuery) {
      setSearchResults([]);
      return;
    }
    const controller = new AbortController();
    setSearchLoading(true);
    searchPeople({ query: debouncedQuery, page: 1 }, { signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted) {
          setSearchResults(res?.data?.results || res?.results || []);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setSearchResults([]);
      })
      .finally(() => {
        if (!controller.signal.aborted) setSearchLoading(false);
      });
    return () => controller.abort();
  }, [debouncedQuery]);

  const loadPerson = useCallback(
    async (signal) => {
      if (!personId) {
        setPerson(null);
        setLoading(false);
        return;
      }
      setLoading(true);
      setError("");
      try {
        const res = await fetchPersonDetails(personId, {}, { signal });
        if (!signal?.aborted) {
          const payload = res?.data || res || null;
          setPerson(payload);
          const defaultTab =
            payload?.known_for_department === "Directing" && (payload?.directing_credits || []).length > 0
              ? "directing"
              : "known_for";
          setActiveTab(defaultTab);
        }
      } catch (err) {
        if (err?.name !== "AbortError" && !signal?.aborted) {
          setError(err?.message || "Unable to load person profile.");
        }
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [personId]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadPerson(controller.signal);
    return () => controller.abort();
  }, [loadPerson]);

  const profileImg = person?.profile_path ? getTmdbImageUrl(person.profile_path, "w500") : null;
  const knownFor = person?.known_for || [];
  const actingCredits = person?.acting_credits || [];
  const directingCredits = person?.directing_credits || [];
  const upcomingProjects = person?.upcoming_projects || [];

  const displayedCredits =
    activeTab === "upcoming"
      ? upcomingProjects
      : activeTab === "directing"
        ? directingCredits
        : activeTab === "acting"
          ? actingCredits
          : knownFor;

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <h1>Cast &amp; Filmmakers</h1>
          <p className="muted">
            Search actors and directors, explore biographies, and browse full filmographies.
          </p>
        </div>
        <input
          type="search"
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          placeholder="Search actors or directors..."
          aria-label="Search actors or directors"
          style={{ maxWidth: "320px", width: "100%" }}
        />
      </div>

      {debouncedQuery && (
        <section className="card stack-sm">
          <div className="section-header">
            <h2 style={{ margin: 0 }}>Search Results</h2>
            {searchLoading && <span className="muted">Searching...</span>}
          </div>
          {searchResults.length === 0 && !searchLoading ? (
            <p className="muted">No people found matching &ldquo;{debouncedQuery}&rdquo;.</p>
          ) : (
            <div className="people-search-grid">
              {searchResults.slice(0, 12).map((p) => {
                const img = getTmdbImageUrl(p.profile_path, "w185");
                return (
                  <button
                    key={p.id}
                    type="button"
                    className="card person-search-card"
                    onClick={() => {
                      setSearchInput("");
                      setDebouncedQuery("");
                      navigate(`/people/${p.id}`);
                    }}
                  >
                    {img ? (
                      <img src={img} alt={p.name} className="friend-avatar" />
                    ) : (
                      <div className="friend-avatar friend-avatar-fallback">
                        {(p.name || "P")[0].toUpperCase()}
                      </div>
                    )}
                    <div style={{ textAlign: "left" }}>
                      <strong>{p.name}</strong>
                      <div className="muted" style={{ fontSize: "0.8rem" }}>
                        {p.known_for_department || "Film & TV"}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </section>
      )}

      {!personId ? (
        <div className="card empty-state stack-sm">
          <p className="muted">
            Search for an actor or director above, or click any cast member or director on a{" "}
            <Link to="/" className="nav-link">
              movie detail page
            </Link>
            .
          </p>
        </div>
      ) : loading ? (
        <div className="card">
          <p className="muted">Loading person details...</p>
        </div>
      ) : error || !person ? (
        <div className="alert alert-error section-error" role="alert">
          <span>{error || "Person not found."}</span>
          <button type="button" className="button button-secondary" onClick={() => loadPerson()}>
            Retry
          </button>
        </div>
      ) : (
        <>
          <section className="card">
            <div className="collection-detail-hero">
              {profileImg ? (
                <img src={profileImg} alt={person.name} className="collection-detail-cover" />
              ) : (
                <div className="collection-detail-cover collection-cover-placeholder">No Photo</div>
              )}
              <div className="stack-sm">
                <div className="collection-card-top">
                  <h2 style={{ margin: 0, fontSize: "1.6rem" }}>{person.name}</h2>
                  {person.known_for_department && (
                    <span className="badge">{person.known_for_department}</span>
                  )}
                </div>
                {(person.birthday || person.place_of_birth) && (
                  <p className="muted" style={{ margin: 0, fontSize: "0.9rem" }}>
                    {person.birthday ? `Born ${person.birthday}` : ""}
                    {person.birthday && person.place_of_birth ? " · " : ""}
                    {person.place_of_birth || ""}
                  </p>
                )}
                <p className="overview-text">
                  {person.biography || "No biography is available for this person yet."}
                </p>
              </div>
            </div>
          </section>

          <section className="stack-sm">
            <div className="pill-row" role="tablist" aria-label="Filmography sections">
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "known_for"}
                className={`pill ${activeTab === "known_for" ? "pill-active" : ""}`}
                onClick={() => setActiveTab("known_for")}
              >
                Known For ({knownFor.length})
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "acting"}
                className={`pill ${activeTab === "acting" ? "pill-active" : ""}`}
                onClick={() => setActiveTab("acting")}
              >
                Acting ({actingCredits.length})
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "directing"}
                className={`pill ${activeTab === "directing" ? "pill-active" : ""}`}
                onClick={() => setActiveTab("directing")}
              >
                Directed ({directingCredits.length})
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "upcoming"}
                className={`pill ${activeTab === "upcoming" ? "pill-active" : ""}`}
                onClick={() => setActiveTab("upcoming")}
              >
                Upcoming ({upcomingProjects.length})
              </button>
            </div>

            {displayedCredits.length === 0 ? (
              <div className="card empty-state">
                <p className="muted">No credits found in this category.</p>
              </div>
            ) : (
              <div className="movie-grid">
                {displayedCredits.slice(0, 24).map((item) => (
                  <MovieCard
                    key={`${item.media_type || "movie"}:${item.id}`}
                    movie={item}
                    mediaType={item.media_type === "tv" ? "tv" : "movie"}
                  />
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
