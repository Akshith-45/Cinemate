import { useEffect, useRef, useState } from "react";
import { getTmdbImageUrl, searchPeople } from "../api/movieApi";

/**
 * Reusable debounced TMDB person autocomplete for Favourite Directors and Favourite Actors.
 * Stores real TMDB person IDs when selected from search results, prevents duplicates,
 * and supports keyboard navigation (ArrowDown / ArrowUp / Enter / Escape).
 */
export default function PersonAutocompleteField({
  label,
  role = "actor",
  placeholder = "Search...",
  selectedItems = [],
  onAdd,
  onRemove,
  quickSuggestions = [],
}) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const containerRef = useRef(null);

  useEffect(() => {
    const trimmed = query.trim();
    if (trimmed.length < 2) {
      setResults([]);
      setLoading(false);
      setError("");
      setOpen(false);
      return undefined;
    }

    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setLoading(true);
      setError("");
      setOpen(true);
      try {
        const res = await searchPeople({ query: trimmed, page: 1 }, { signal: controller.signal });
        if (controller.signal.aborted) return;
        const raw = res?.data?.results || res?.results || [];
        const preferredDept = role === "director" ? "Directing" : "Acting";
        const sorted = [...raw].sort((a, b) => {
          const aMatch = a?.known_for_department === preferredDept ? 1 : 0;
          const bMatch = b?.known_for_department === preferredDept ? 1 : 0;
          if (aMatch !== bMatch) return bMatch - aMatch;
          return Number(b?.popularity || 0) - Number(a?.popularity || 0);
        });
        setResults(sorted.slice(0, 8));
        setActiveIndex(-1);
      } catch (err) {
        if (controller.signal.aborted || err?.code === "REQUEST_ABORTED") return;
        setResults([]);
        setError(err?.message || "Unable to search people right now.");
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }, 300);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [query, role]);

  useEffect(() => {
    function handleOutsideClick(event) {
      if (containerRef.current && !containerRef.current.contains(event.target)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutsideClick);
    return () => document.removeEventListener("mousedown", handleOutsideClick);
  }, []);

  function isAlreadySelected(person) {
    const pidKey = person?.id ? `person:${person.id}` : "";
    const nameLower = String(person?.name || "").trim().toLowerCase();
    return selectedItems.some(
      (item) =>
        (pidKey && item.key === pidKey) ||
        String(item.label || "").trim().toLowerCase() === nameLower
    );
  }

  function handleSelectPerson(person) {
    if (!person?.name) return;
    if (!isAlreadySelected(person)) {
      onAdd({
        key: person.id ? `person:${person.id}` : person.name,
        id: person.id,
        label: person.name,
      });
    }
    setQuery("");
    setResults([]);
    setOpen(false);
    setActiveIndex(-1);
  }

  function handleKeyDown(event) {
    if (!open && event.key === "ArrowDown" && results.length > 0) {
      setOpen(true);
      setActiveIndex(0);
      event.preventDefault();
      return;
    }
    if (!open) return;

    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveIndex((prev) => (results.length === 0 ? -1 : (prev + 1) % results.length));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((prev) =>
        results.length === 0 ? -1 : (prev - 1 + results.length) % results.length
      );
    } else if (event.key === "Enter" && activeIndex >= 0 && results[activeIndex]) {
      event.preventDefault();
      handleSelectPerson(results[activeIndex]);
    } else if (event.key === "Escape") {
      setOpen(false);
      setActiveIndex(-1);
    }
  }

  return (
    <div className="stack-sm" ref={containerRef}>
      <div className="autocomplete-wrap">
        <div className="inline-add-row">
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onFocus={() => {
              if (query.trim().length >= 2) setOpen(true);
            }}
            onKeyDown={handleKeyDown}
            placeholder={placeholder}
            aria-label={label}
            aria-expanded={open}
            aria-autocomplete="list"
            role="combobox"
          />
        </div>

        {open && (
          <div className="autocomplete-dropdown" role="listbox" aria-label={`${label} suggestions`}>
            {loading && <div className="autocomplete-state muted">Searching TMDB...</div>}
            {!loading && error && <div className="autocomplete-state text-error">{error}</div>}
            {!loading && !error && results.length === 0 && (
              <div className="autocomplete-state muted">No matching people found for &ldquo;{query.trim()}&rdquo;.</div>
            )}
            {!loading &&
              !error &&
              results.map((person, idx) => {
                const img = getTmdbImageUrl(person.profile_path, "w92");
                const selected = isAlreadySelected(person);
                return (
                  <button
                    key={person.id || person.name}
                    type="button"
                    role="option"
                    aria-selected={idx === activeIndex}
                    className={`autocomplete-option ${idx === activeIndex ? "is-focused" : ""} ${selected ? "is-selected" : ""}`}
                    disabled={selected}
                    onClick={() => handleSelectPerson(person)}
                  >
                    {img ? (
                      <img src={img} alt={person.name} className="autocomplete-avatar" />
                    ) : (
                      <span className="autocomplete-avatar autocomplete-avatar-fallback">
                        {(person.name || "P")[0].toUpperCase()}
                      </span>
                    )}
                    <span className="autocomplete-meta">
                      <strong>{person.name}</strong>
                      <span className="muted" style={{ fontSize: "0.78rem" }}>
                        {person.known_for_department || "Film & TV"}
                        {selected ? " · Already added" : ""}
                      </span>
                    </span>
                  </button>
                );
              })}
          </div>
        )}
      </div>

      {quickSuggestions.length > 0 && (
        <div className="chip-row">
          {quickSuggestions.map((name) => {
            const active = selectedItems.some(
              (item) => String(item.label || "").toLowerCase() === name.toLowerCase()
            );
            return (
              <button
                key={name}
                type="button"
                className={`chip ${active ? "chip-active" : ""}`}
                onClick={() => {
                  if (active) {
                    const found = selectedItems.find(
                      (item) => String(item.label || "").toLowerCase() === name.toLowerCase()
                    );
                    if (found) onRemove(found);
                  } else {
                    onAdd({ key: name, label: name });
                  }
                }}
              >
                {name}
              </button>
            );
          })}
        </div>
      )}

      {selectedItems.length > 0 && (
        <div className="chip-row">
          {selectedItems.map((item) => (
            <span key={item.key || item.label} className="badge badge-removable">
              <span>{item.label}</span>
              <button
                type="button"
                className="chip-remove-btn"
                aria-label={`Remove ${item.label}`}
                onClick={() => onRemove(item)}
              >
                &times;
              </button>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
