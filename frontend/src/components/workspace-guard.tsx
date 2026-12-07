"use client";

import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import { useAuth } from "../lib/auth-context";

export function WorkspaceGuard({ children }: { children: ReactNode }) {
  const { session, principal, loading, authError, signOut } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [signOutError, setSignOutError] = useState<string | null>(null);

  useEffect(() => {
    if (loading) return;
    if (!session) {
      router.replace("/login");
      return;
    }
    if (!principal) return;

    if (principal.role === "admin") {
      if (pathname === "/peer-review") {
        router.replace("/peer-review-admin");
      } else if (pathname === "/" || pathname === "/review" || pathname === "/publishing") {
        router.replace("/monitoring");
      }
    } else if (pathname === "/peer-review-admin") {
      router.replace("/peer-review");
    } else if (pathname === "/monitoring") {
      router.replace("/");
    }
  }, [loading, session, principal, pathname, router]);

  if (loading || !session) {
    return (
      <main className="auth-guard" aria-live="polite">
        <span className="spinner" />
        <p>{loading ? "Checking your secure session…" : "Redirecting to sign in…"}</p>
      </main>
    );
  }
  if (!principal) {
    return (
      <main className="auth-guard auth-guard-error" role="alert">
        <h1>Account access could not be verified</h1>
        <p>{authError ?? "Contact your administrator to check your assigned account role."}</p>
        {signOutError && <p role="alert">{signOutError}</p>}
        <button
          className="button button-secondary"
          onClick={() => {
            setSignOutError(null);
            void signOut().catch((error: unknown) => {
              setSignOutError(
                error instanceof Error ? error.message : "Could not sign out. Try again.",
              );
            });
          }}
        >
          Sign out
        </button>
      </main>
    );
  }
  if (
    (principal.role === "admin" &&
      ["/", "/review", "/publishing", "/peer-review"].includes(pathname)) ||
    (principal.role === "reviewer" &&
      ["/monitoring", "/peer-review-admin"].includes(pathname))
  ) {
    return (
      <main className="auth-guard" aria-live="polite">
        <span className="spinner" />
        <p>Opening your authorized workspace…</p>
      </main>
    );
  }
  return children;
}
