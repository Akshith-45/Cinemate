import { createPortal } from "react-dom";

export default function AchievementUnlockModal({ badges = [], onClose }) {
  if (!badges || badges.length === 0) return null;

  const modalContent = (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="unlock-modal-title"
    >
      <div className="modal-panel card stack unlock-modal-panel">
        <div className="section-header">
          <h2 id="unlock-modal-title">
            {badges.length === 1 ? "Achievement Unlocked!" : `${badges.length} Achievements Unlocked!`}
          </h2>
          <button type="button" className="button button-secondary" onClick={onClose}>
            Dismiss
          </button>
        </div>

        <div className="stack-sm">
          {badges.map((badge) => (
            <div key={badge.achievement_id} className={`badge-card badge-tier-${badge.tier}`}>
              <div className="badge-icon-lg" aria-hidden="true">
                {badge.icon || "🏆"}
              </div>
              <div className="stack-xs">
                <div className="row-actions" style={{ alignItems: "center" }}>
                  <strong>{badge.name}</strong>
                  <span className={`badge tier-pill tier-${badge.tier}`}>{badge.tier}</span>
                  <span className="muted">+{badge.points} pts</span>
                </div>
                <p className="muted" style={{ margin: 0 }}>
                  {badge.description}
                </p>
              </div>
            </div>
          ))}
        </div>

        <div>
          <button type="button" className="button" onClick={onClose}>
            Awesome!
          </button>
        </div>
      </div>
    </div>
  );

  return typeof document !== "undefined" ? createPortal(modalContent, document.body) : modalContent;
}
