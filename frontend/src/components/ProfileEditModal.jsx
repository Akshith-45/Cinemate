import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import {
  checkUsernameAvailability,
  deleteProfilePicture,
  updateOwnProfile,
  updatePrivacySettings,
  updateUsername,
  uploadProfilePicture,
} from "../api/userApi";
import { useAuth } from "../context/AuthContext";
import { useOptionalToast } from "../context/ToastContext";
import { resolvePreferredCountry } from "../utils/regionConfig";
import { lockModalScroll } from "../utils/modalScrollLock";
import UserAvatar from "./UserAvatar";

const ALLOWED_IMAGE_TYPES = new Set(["image/jpeg", "image/png", "image/webp"]);
const MAX_IMAGE_BYTES = 5 * 1024 * 1024;
const USERNAME_PATTERN = /^[A-Za-z0-9_]{3,20}$/;

export default function ProfileEditModal({ open, onClose }) {
  const { user, setAuthenticatedUser } = useAuth();
  const { toastSuccess, toastError } = useOptionalToast();

  const [displayName, setDisplayName] = useState(user?.display_name || "");
  const [bio, setBio] = useState(user?.bio || "");
  const [preferredLanguage, setPreferredLanguage] = useState(user?.preferred_language || "en");
  const [preferredCountry, setPreferredCountry] = useState(resolvePreferredCountry(user));

  const [username, setUsername] = useState(user?.username || "");
  const [usernameStatus, setUsernameStatus] = useState({ state: "idle", message: "" });

  const [privacy, setPrivacy] = useState(
    user?.privacy_settings || {
      profile_visibility: "public",
      show_watchlist: true,
      show_reviews: true,
      show_gist: true,
      allow_recommendations: true,
    }
  );

  const [savingProfile, setSavingProfile] = useState(false);
  const [savingUsername, setSavingUsername] = useState(false);
  const [savingPrivacy, setSavingPrivacy] = useState(false);
  const [uploadingImage, setUploadingImage] = useState(false);
  const [feedback, setFeedback] = useState({ type: "", message: "", errors: {} });

  useEffect(() => {
    if (!open || !user) return;
    setDisplayName(user.display_name || "");
    setBio(user.bio || "");
    setPreferredLanguage(user.preferred_language || "en");
    setPreferredCountry(resolvePreferredCountry(user));
    setUsername(user.username || "");
    setPrivacy(
      user.privacy_settings || {
        profile_visibility: "public",
        show_watchlist: true,
        show_reviews: true,
        show_gist: true,
        allow_recommendations: true,
      }
    );
    setFeedback({ type: "", message: "", errors: {} });
  }, [open, user]);

  useEffect(() => {
    if (!open) return undefined;
    const trimmed = username.trim();
    if (!trimmed || trimmed === user?.username) {
      setUsernameStatus({ state: "idle", message: "" });
      return undefined;
    }

    if (!USERNAME_PATTERN.test(trimmed)) {
      setUsernameStatus({
        state: "invalid",
        message: "3–20 letters, numbers, or underscores only.",
      });
      return undefined;
    }

    setUsernameStatus({ state: "checking", message: "Checking availability..." });
    const timer = window.setTimeout(async () => {
      try {
        const res = await checkUsernameAvailability(trimmed);
        setUsernameStatus({
          state: res.data.available ? "available" : "taken",
          message: res.data.available
            ? `@${res.data.username} is available.`
            : `@${res.data.username} is already taken.`,
        });
      } catch (err) {
        setUsernameStatus({
          state: "invalid",
          message: err.errors?.username || err.message,
        });
      }
    }, 350);

    return () => window.clearTimeout(timer);
  }, [open, username, user?.username]);

  useEffect(() => {
    if (!open) return undefined;
    const unlockScroll = lockModalScroll();
    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        onClose?.();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      unlockScroll();
    };
  }, [open, onClose]);

  if (!open) return null;

  async function handleProfileSave(event) {
    event.preventDefault();
    setSavingProfile(true);
    setFeedback({ type: "", message: "", errors: {} });
    try {
      const res = await updateOwnProfile({
        display_name: displayName,
        bio,
        preferred_language: preferredLanguage,
        preferred_country: preferredCountry,
      });
      setAuthenticatedUser(res.data.user);
      setFeedback({ type: "success", message: "Profile updated.", errors: {} });
      toastSuccess("Profile updated!");
    } catch (err) {
      const msg = err.message || "Unable to update profile.";
      setFeedback({ type: "error", message: msg, errors: err.errors || {} });
      toastError(msg);
    } finally {
      setSavingProfile(false);
    }
  }

  async function handleUsernameSave(event) {
    event.preventDefault();
    setSavingUsername(true);
    setFeedback({ type: "", message: "", errors: {} });
    try {
      const res = await updateUsername(username.trim());
      setAuthenticatedUser(res.data.user);
      setFeedback({ type: "success", message: "Username updated.", errors: {} });
      toastSuccess("Username updated!");
    } catch (err) {
      const msg = err.message || "Unable to update username.";
      setFeedback({ type: "error", message: msg, errors: err.errors || {} });
      toastError(msg);
    } finally {
      setSavingUsername(false);
    }
  }

  async function handlePrivacySave(event) {
    event.preventDefault();
    setSavingPrivacy(true);
    setFeedback({ type: "", message: "", errors: {} });
    try {
      const res = await updatePrivacySettings(privacy);
      setAuthenticatedUser(res.data.user);
      setFeedback({ type: "success", message: "Privacy settings updated.", errors: {} });
      toastSuccess("Privacy settings updated!");
    } catch (err) {
      const msg = err.message || "Unable to update privacy settings.";
      setFeedback({ type: "error", message: msg, errors: err.errors || {} });
      toastError(msg);
    } finally {
      setSavingPrivacy(false);
    }
  }

  async function handleImageSelected(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;

    if (!ALLOWED_IMAGE_TYPES.has(file.type)) {
      setFeedback({
        type: "error",
        message: "Unsupported file type. Select a JPEG, PNG, or WEBP image.",
        errors: {},
      });
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      setFeedback({
        type: "error",
        message: "Image exceeds the 5 MB upload limit.",
        errors: {},
      });
      return;
    }

    setUploadingImage(true);
    setFeedback({ type: "", message: "", errors: {} });
    try {
      const res = await uploadProfilePicture(file);
      setAuthenticatedUser(res.data.user);
      setFeedback({ type: "success", message: "Profile picture uploaded.", errors: {} });
    } catch (err) {
      setFeedback({ type: "error", message: err.message, errors: err.errors || {} });
    } finally {
      setUploadingImage(false);
    }
  }

  async function handleDeletePicture() {
    setUploadingImage(true);
    setFeedback({ type: "", message: "", errors: {} });
    try {
      const res = await deleteProfilePicture();
      setAuthenticatedUser(res.data.user);
      setFeedback({ type: "success", message: "Profile picture removed.", errors: {} });
    } catch (err) {
      setFeedback({ type: "error", message: err.message, errors: err.errors || {} });
    } finally {
      setUploadingImage(false);
    }
  }

  const modalContent = (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="Edit profile"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose?.();
        }
      }}
    >
      <div className="modal-panel modal-panel-lg card stack profile-edit-modal">
        <div className="section-header profile-edit-modal-header">
          <div>
            <h2>Edit Profile</h2>
            <small className="muted">
              Signed in as <code>{user?.email}</code>
            </small>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close">
            &times;
          </button>
        </div>

        <div className="profile-edit-modal-body stack">
          {feedback.message && (
            <div
              className={`alert ${feedback.type === "error" ? "alert-error" : "alert-ok"}`}
              role="alert"
            >
              {feedback.message}
            </div>
          )}

          <div className="avatar-row">
            <UserAvatar
              user={user}
              className="avatar-preview"
              fallbackClassName="avatar-placeholder"
              alt={user?.display_name || "Profile picture"}
            />
            <div className="stack-sm">
              <label className="button">
                {uploadingImage ? "Uploading..." : "Upload Picture"}
                <input
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  onChange={handleImageSelected}
                  disabled={uploadingImage}
                  hidden
                />
              </label>
              {user?.profile_picture_url && (
                <button
                  type="button"
                  className="button button-secondary"
                  onClick={handleDeletePicture}
                  disabled={uploadingImage}
                >
                  Remove Picture
                </button>
              )}
            </div>
          </div>

          <form className="stack-sm" onSubmit={handleUsernameSave}>
            <label className="field">
              <span>Username</span>
              <div className="comment-compose-row">
                <input
                  type="text"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  minLength={3}
                  maxLength={20}
                  required
                />
                <button type="submit" className="button button-secondary" disabled={savingUsername}>
                  {savingUsername ? "Saving..." : "Update"}
                </button>
              </div>
              {usernameStatus.message && (
                <small
                  className={
                    usernameStatus.state === "available"
                      ? "text-ok"
                      : usernameStatus.state === "checking"
                        ? "muted"
                        : "text-error"
                  }
                >
                  {usernameStatus.message}
                </small>
              )}
              {feedback.errors.username && (
                <small className="text-error">{feedback.errors.username}</small>
              )}
            </label>
          </form>

          <form className="stack-sm" onSubmit={handleProfileSave}>
            <label className="field">
              <span>Display Name</span>
              <input
                type="text"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                maxLength={50}
                required
              />
              {feedback.errors.display_name && (
                <small className="text-error">{feedback.errors.display_name}</small>
              )}
            </label>

            <label className="field">
              <span>Bio</span>
              <textarea
                rows={3}
                value={bio}
                onChange={(e) => setBio(e.target.value)}
                maxLength={250}
              />
              {feedback.errors.bio && <small className="text-error">{feedback.errors.bio}</small>}
            </label>

            <div className="grid-2">
              <label className="field">
                <span>Language</span>
                <input
                  type="text"
                  value={preferredLanguage}
                  onChange={(e) => setPreferredLanguage(e.target.value)}
                  maxLength={5}
                />
              </label>
              <label className="field">
                <span>Country</span>
                <input
                  type="text"
                  value={preferredCountry}
                  onChange={(e) => setPreferredCountry(e.target.value)}
                  maxLength={2}
                />
              </label>
            </div>

            <button type="submit" className="button" disabled={savingProfile}>
              {savingProfile ? "Saving..." : "Save Profile"}
            </button>
          </form>

          <form className="stack-sm" onSubmit={handlePrivacySave}>
            <h3>Privacy Settings</h3>
            <label className="field">
              <span>Profile Visibility</span>
              <select
                value={privacy.profile_visibility}
                onChange={(e) =>
                  setPrivacy((prev) => ({ ...prev, profile_visibility: e.target.value }))
                }
              >
                <option value="public">Public</option>
                <option value="followers">Followers Only</option>
                <option value="private">Private</option>
              </select>
            </label>

            <label className="checkbox-field">
              <input
                type="checkbox"
                checked={Boolean(privacy.show_reviews)}
                onChange={(e) =>
                  setPrivacy((prev) => ({ ...prev, show_reviews: e.target.checked }))
                }
              />
              <span>Show reviews on profile</span>
            </label>

            <label className="checkbox-field">
              <input
                type="checkbox"
                checked={Boolean(privacy.show_watchlist)}
                onChange={(e) =>
                  setPrivacy((prev) => ({ ...prev, show_watchlist: e.target.checked }))
                }
              />
              <span>Show watchlist on profile</span>
            </label>

            <label className="checkbox-field">
              <input
                type="checkbox"
                checked={Boolean(privacy.show_gist ?? true)}
                onChange={(e) =>
                  setPrivacy((prev) => ({ ...prev, show_gist: e.target.checked }))
                }
              />
              <span>Show Cinematic Gist on profile</span>
            </label>

            <button type="submit" className="button button-secondary" disabled={savingPrivacy}>
              {savingPrivacy ? "Saving..." : "Save Privacy"}
            </button>
          </form>
        </div>
      </div>
    </div>
  );

  return typeof document !== "undefined" ? createPortal(modalContent, document.body) : modalContent;
}
