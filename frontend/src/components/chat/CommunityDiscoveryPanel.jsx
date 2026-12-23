import { memo, useEffect, useState } from "react";
import {
  createCommunity,
  discoverCommunities,
  joinCommunity,
  requestCommunityMembership,
} from "../../api/communityApi";

function CommunityDiscoveryPanel({
  mode = "discover", // discover | create
  onBack,
  onCommunityJoinedOrCreated,
}) {
  const [query, setQuery] = useState("");
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [icon, setIcon] = useState("");
  const [visibility, setVisibility] = useState("public");
  const [creating, setCreating] = useState(false);

  const [privateIdInput, setPrivateIdInput] = useState("");
  const [requestMsg, setRequestMsg] = useState("");

  useEffect(() => {
    if (mode !== "discover") return undefined;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setLoading(true);
      setError("");
      try {
        const res = await discoverCommunities({ query: query.trim() }, { signal: controller.signal });
        if (!controller.signal.aborted) {
          setItems(res?.items || []);
        }
      } catch (err) {
        if (!controller.signal.aborted) setError(err?.message || "Failed to load communities.");
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }, 250);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [mode, query]);

  async function handleJoin(commId) {
    setError("");
    try {
      const res = await joinCommunity(commId);
      if (res?.community) {
        onCommunityJoinedOrCreated?.(res.community);
      }
    } catch (err) {
      setError(err?.message || "Unable to join community.");
    }
  }

  async function handlePrivateRequest(e) {
    e.preventDefault();
    const targetId = privateIdInput.trim();
    if (!targetId) return;
    setError("");
    setRequestMsg("");
    try {
      await requestCommunityMembership(targetId);
      setPrivateIdInput("");
      setRequestMsg("Membership request submitted.");
    } catch (err) {
      setError(err?.message || "Unable to request access.");
    }
  }

  async function handleCreate(e) {
    e.preventDefault();
    if (!name.trim() || creating) return;
    setCreating(true);
    setError("");
    try {
      const res = await createCommunity({
        name: name.trim(),
        description: description.trim(),
        icon: icon.trim(),
        visibility,
      });
      if (res?.community) {
        setName("");
        setDescription("");
        setIcon("");
        onCommunityJoinedOrCreated?.(res.community);
      }
    } catch (err) {
      setError(err?.message || "Failed to create community.");
    } finally {
      setCreating(false);
    }
  }

  if (mode === "create") {
    return (
      <section className="cm-chat-main" aria-label="Create community">
        <header className="cm-chat-header">
          <div className="cm-chat-header-left">
            {onBack && (
              <button
                type="button"
                className="button button-secondary cm-btn-compact"
                onClick={onBack}
                aria-label="Back to communities"
              >
                &larr; Back
              </button>
            )}
            <h2 className="cm-chat-header-title">Create Movie Community</h2>
          </div>
        </header>
        <div className="cm-messages-scroll">
          <form className="card stack" style={{ maxWidth: 480 }} onSubmit={handleCreate}>
            <label className="stack-xs">
              <span>Community Name</span>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g., Nolan Cinema Club"
                maxLength={80}
                required
              />
            </label>
            <label className="stack-xs">
              <span>Description</span>
              <textarea
                rows={3}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="What does this community discuss?"
                maxLength={500}
              />
            </label>
            <label className="stack-xs">
              <span>Icon (emoji or 2 letters)</span>
              <input
                type="text"
                value={icon}
                onChange={(e) => setIcon(e.target.value)}
                placeholder="🎬"
                maxLength={10}
              />
            </label>
            <label className="stack-xs">
              <span>Visibility</span>
              <select value={visibility} onChange={(e) => setVisibility(e.target.value)}>
                <option value="public">Public (anyone can discover &amp; join)</option>
                <option value="private">Private (invite or approval required)</option>
              </select>
            </label>
            {error && <span className="cm-inline-error">{error}</span>}
            <button type="submit" className="button" disabled={creating || !name.trim()}>
              {creating ? "Creating..." : "Create Community"}
            </button>
          </form>
        </div>
      </section>
    );
  }

  return (
    <section className="cm-chat-main" aria-label="Discover communities">
      <header className="cm-chat-header">
        <div className="cm-chat-header-left">
          {onBack && (
            <button
              type="button"
              className="button button-secondary cm-btn-compact"
              onClick={onBack}
              aria-label="Back to communities"
            >
              &larr; Back
            </button>
          )}
          <h2 className="cm-chat-header-title">Discover Communities</h2>
        </div>
      </header>
      <div className="cm-messages-scroll stack">
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search public communities..."
          aria-label="Search public communities"
        />

        <form className="cm-attach-link-row" onSubmit={handlePrivateRequest}>
          <input
            type="text"
            value={privateIdInput}
            onChange={(e) => setPrivateIdInput(e.target.value)}
            placeholder="Have a private community ID? Request access..."
            aria-label="Private community ID"
          />
          <button type="submit" className="button button-secondary cm-btn-compact">
            Request Access
          </button>
        </form>

        {requestMsg && <div className="alert">{requestMsg}</div>}
        {error && <div className="alert alert-error">{error}</div>}

        {loading ? (
          <p className="muted">Searching communities...</p>
        ) : items.length === 0 ? (
          <p className="muted">No public communities found.</p>
        ) : (
          <div className="cm-comm-discover-grid">
            {items.map((comm) => (
              <div key={comm.id} className="card stack-xs">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <strong>{comm.icon ? `${comm.icon} ` : ""}{comm.name}</strong>
                  <span className="muted" style={{ fontSize: "0.78rem" }}>{comm.member_count} members</span>
                </div>
                <p className="muted" style={{ margin: 0, fontSize: "0.86rem" }}>
                  {comm.description || "RAID movie community"}
                </p>
                <div>
                  {comm.is_member ? (
                    <button
                      type="button"
                      className="button button-secondary cm-btn-compact"
                      onClick={() => onCommunityJoinedOrCreated?.(comm)}
                    >
                      Open Community
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="button cm-btn-compact"
                      onClick={() => handleJoin(comm.id)}
                    >
                      Join Community
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}

export default memo(CommunityDiscoveryPanel);
