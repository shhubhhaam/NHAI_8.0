"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { type AppRole, useAuth } from "../../lib/auth-context";

const accountTypes: Array<{ role: AppRole; title: string; description: string; icon: string }> = [
  {
    role: "reviewer",
    title: "DPR Reviewer",
    description: "Manage your submissions, upload documents, and review extracted records.",
    icon: "R",
  },
  {
    role: "admin",
    title: "Administrator",
    description: "Monitor reviewed DPR records across the workspace in read-only mode.",
    icon: "A",
  },
];

export default function LoginPage() {
  const { signIn, signUp, loading, authError } = useAuth();
  const router = useRouter();
  const [mode, setMode] = useState<"signin" | "register">("signin");
  const [selectedRole, setSelectedRole] = useState<AppRole>("reviewer");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [passwordConfirmation, setPasswordConfirmation] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setSuccess(null);
    setSubmitting(true);
    try {
      if (mode === "register") {
        if (password !== passwordConfirmation) {
          throw new Error("The passwords do not match.");
        }
        const result = await signUp(email.trim(), password);
        if (result.emailConfirmationRequired) {
          setSuccess(
            "Your reviewer account was created. Verify your email, then sign in as a reviewer to activate your access.",
          );
          setMode("signin");
          setPassword("");
          setPasswordConfirmation("");
          return;
        }
        router.replace("/");
        return;
      }

      await signIn(email.trim(), password, selectedRole);
      router.replace(selectedRole === "admin" ? "/monitoring" : "/");
    } catch (signInError) {
      setError(signInError instanceof Error ? signInError.message : "Sign-in failed. Try again.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="login-page">
      <section className="login-hero">
        <div className="login-brand">
          <span className="login-brand-mark">NH</span>
          <span><strong>NHAI DPR</strong><small>Review workspace</small></span>
        </div>
        <div className="login-hero-content">
          <span className="login-eyebrow">DOCUMENT CONTROL · HUMAN REVIEW</span>
          <h1>Make every DPR decision traceable.</h1>
          <p>One secure workspace for submission management, evidence-led review, and engineering verification.</p>
          <div className="login-hero-points">
            <div><span>01</span><p><strong>Private by design</strong><small>Reviewers only see their own DPRs.</small></p></div>
            <div><span>02</span><p><strong>Evidence stays close</strong><small>Inspect extracted records against source documents.</small></p></div>
            <div><span>03</span><p><strong>Clear accountability</strong><small>Every decision is associated with a verified account.</small></p></div>
          </div>
        </div>
        <div className="login-hero-footer"><span className="login-status-dot" /> Secure access · Role-verified accounts</div>
      </section>

      <section className="login-panel">
        <div className="login-card">
          <div className="login-card-heading">
            <span className="login-card-kicker">
              {mode === "signin" ? "WELCOME BACK" : "REVIEWER REGISTRATION"}
            </span>
            <h2>{mode === "signin" ? "Sign in to your workspace" : "Create a reviewer account"}</h2>
            <p>
              {mode === "signin"
                ? "Choose your account type, then enter your registered credentials."
                : "Create your account to manage and review your own DPR submissions."}
            </p>
          </div>

          <div className="login-mode-switch" role="tablist" aria-label="Account access">
            <button
              type="button"
              role="tab"
              aria-selected={mode === "signin"}
              disabled={submitting || loading}
              className={mode === "signin" ? "login-mode-active" : ""}
              onClick={() => {
                setMode("signin");
                setError(null);
                setSuccess(null);
              }}
            >
              Sign in
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "register"}
              disabled={submitting || loading}
              className={mode === "register" ? "login-mode-active" : ""}
              onClick={() => {
                setMode("register");
                setSelectedRole("reviewer");
                setError(null);
                setSuccess(null);
              }}
            >
              Create account
            </button>
          </div>

          <form onSubmit={(event) => void handleSubmit(event)}>
            {mode === "signin" ? (
              <fieldset className="account-type-select" disabled={submitting}>
                <legend>Account type</legend>
                <div className="account-type-options">
                  {accountTypes.map((account) => (
                    <button
                      className={`account-type-card${selectedRole === account.role ? " account-type-card-selected" : ""}`}
                      type="button"
                      key={account.role}
                      aria-pressed={selectedRole === account.role}
                      onClick={() => setSelectedRole(account.role)}
                    >
                      <span className="account-type-icon">{account.icon}</span>
                      <span className="account-type-copy"><strong>{account.title}</strong><small>{account.description}</small></span>
                      <span className="account-type-check" aria-hidden="true">{selectedRole === account.role ? "✓" : ""}</span>
                    </button>
                  ))}
                </div>
              </fieldset>
            ) : (
              <div className="registration-role-note">
                <strong>Reviewer access</strong>
                <span>New registrations are limited to reviewer accounts. Administrator access is provisioned separately.</span>
              </div>
            )}

            <label className="login-field">
              <span>Email address</span>
              <input
                type="email"
                name="email"
                autoComplete="username"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="name@organization.in"
              />
            </label>
            <label className="login-field">
              <span>Password</span>
              <input
                type="password"
                name="password"
                autoComplete={mode === "register" ? "new-password" : "current-password"}
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                placeholder="Enter your password"
              />
            </label>

            {mode === "register" && (
              <label className="login-field">
                <span>Confirm password</span>
                <input
                  type="password"
                  name="password-confirmation"
                  autoComplete="new-password"
                  required
                  value={passwordConfirmation}
                  onChange={(event) => setPasswordConfirmation(event.target.value)}
                  placeholder="Re-enter your password"
                />
              </label>
            )}

            {(error || authError) && (
              <div className="login-error" role="alert">
                {error ?? authError}
              </div>
            )}
            {success && <div className="login-success" role="status">{success}</div>}

            <button className="login-submit" type="submit" disabled={submitting || loading}>
              {submitting ? (
                <><span className="login-spinner" /> {mode === "register" ? "Creating account…" : "Verifying account…"}</>
              ) : mode === "register" ? "Create reviewer account" : "Continue securely"}
              {!submitting && <span aria-hidden="true">→</span>}
            </button>
          </form>

          <div className="login-card-footer">
            <span className="login-lock" aria-hidden="true">◇</span>
            <span>Your role is checked against your assigned account permissions after sign-in.</span>
          </div>
        </div>
        <p className="login-support">
          {mode === "register"
            ? "Administrator accounts are created by the workspace administrator."
            : "Need an administrator account? Contact your NHAI workspace administrator."}
        </p>
      </section>
    </main>
  );
}
