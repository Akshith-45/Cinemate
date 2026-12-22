import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { fetchPreferences } from "../api/preferenceApi";
import { checkUsernameAvailability, updateOwnProfile } from "../api/userApi";
import PreferenceEditor from "../components/PreferenceEditor";
import { useAuth } from "../context/AuthContext";
import { resolvePreferredCountry } from "../utils/regionConfig";

const USERNAME_PATTERN = /^[A-Za-z0-9_]{3,20}$/;

export default function OnboardingPage() {
  const { user, setAuthenticatedUser } = useAuth();
  const navigate = useNavigate();

  const [username, setUsername] = useState(user?.username || "");
  const [displayName, setDisplayName] = useState(user?.display_name || "");
  const [preferredLanguage, setPreferredLanguage] = useState(user?.preferred_language || "en");
  const [preferredCountry, setPreferredCountry] = useState(resolvePreferredCountry(user));

  const [step, setStep] = useState(user?.onboarding_completed ? 2 : 1);
  const [availability, setAvailability] = useState({ status: "idle", message: "" });
  const [submitting, setSubmitting] = useState(false);
  const [fieldErrors, setFieldErrors] = useState({});
  const [generalError, setGeneralError] = useState("");

  useEffect(() => {
    if (!user?.onboarding_completed) return undefined;
    const controller = new AbortController();
    fetchPreferences({ signal: controller.signal })
      .then((prefs) => {
        if (!controller.signal.aborted && prefs?.has_explicit_preferences) {
          navigate("/", { replace: true });
        }
      })
      .catch(() => {
        // Keep step 2 available if check fails
      });
    return () => controller.abort();
  }, [user?.onboarding_completed, navigate]);

  useEffect(() => {
    const trimmed = username.trim();
    if (!trimmed) {
      setAvailability({ status: "idle", message: "" });
      return undefined;
    }

    if (!USERNAME_PATTERN.test(trimmed)) {
      setAvailability({
        status: "invalid",
        message: "Use 3–20 letters, numbers, or underscores with no spaces.",
      });
      return undefined;
    }

    setAvailability({ status: "checking", message: "Checking availability..." });
    const timer = window.setTimeout(async () => {
      try {
        const res = await checkUsernameAvailability(trimmed);
        if (res.data.available) {
          setAvailability({ status: "available", message: `@${res.data.username} is available.` });
        } else {
          setAvailability({ status: "taken", message: `@${res.data.username} is already taken.` });
        }
      } catch (err) {
        setAvailability({
          status: "invalid",
          message: err.errors?.username || err.message,
        });
      }
    }, 350);

    return () => window.clearTimeout(timer);
  }, [username]);

  async function handleSubmit(event) {
    event.preventDefault();
    setFieldErrors({});
    setGeneralError("");
    setSubmitting(true);

    try {
      const response = await updateOwnProfile({
        username: username.trim(),
        display_name: displayName.trim(),
        preferred_language: preferredLanguage.trim(),
        preferred_country: preferredCountry.trim().toUpperCase(),
      });
      setAuthenticatedUser(response.data.user);
      setStep(2);
    } catch (err) {
      setFieldErrors(err.errors || {});
      setGeneralError(err.message || "Could not complete onboarding.");
    } finally {
      setSubmitting(false);
    }
  }

  if (step === 2) {
    return (
      <div className="auth-wrapper">
        <PreferenceEditor
          mode="onboarding"
          onSaved={() => navigate("/", { replace: true })}
          onSkip={() => navigate("/", { replace: true })}
        />
      </div>
    );
  }

  return (
    <div className="auth-wrapper">
      <section className="card stack">
        <div>
          <h1>Complete Your Profile</h1>
          <p className="muted">
            Step 1 of 2 &mdash; Choose a unique CineMate username and regional preferences.
          </p>
        </div>

        {generalError && (
          <div className="alert alert-error" role="alert">
            {generalError}
          </div>
        )}

        <form className="stack" onSubmit={handleSubmit}>
          <label className="field">
            <span>Username</span>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="cinephile_99"
              minLength={3}
              maxLength={20}
              required
            />
            {availability.message && (
              <small
                className={
                  availability.status === "available"
                    ? "text-ok"
                    : availability.status === "checking"
                      ? "muted"
                      : "text-error"
                }
              >
                {availability.message}
              </small>
            )}
            {fieldErrors.username && <small className="text-error">{fieldErrors.username}</small>}
          </label>

          <label className="field">
            <span>Display Name</span>
            <input
              type="text"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              maxLength={50}
              required
            />
            {fieldErrors.display_name && (
              <small className="text-error">{fieldErrors.display_name}</small>
            )}
          </label>

          <div className="grid-2">
            <label className="field">
              <span>Preferred Language (ISO)</span>
              <input
                type="text"
                value={preferredLanguage}
                onChange={(e) => setPreferredLanguage(e.target.value)}
                maxLength={5}
                required
              />
              {fieldErrors.preferred_language && (
                <small className="text-error">{fieldErrors.preferred_language}</small>
              )}
            </label>

            <label className="field">
              <span>Preferred Country (ISO)</span>
              <input
                type="text"
                value={preferredCountry}
                onChange={(e) => setPreferredCountry(e.target.value)}
                maxLength={2}
                required
              />
              {fieldErrors.preferred_country && (
                <small className="text-error">{fieldErrors.preferred_country}</small>
              )}
            </label>
          </div>

          <button type="submit" className="button" disabled={submitting}>
            {submitting ? "Saving..." : "Continue to Movie Preferences"}
          </button>
        </form>
      </section>
    </div>
  );
}
