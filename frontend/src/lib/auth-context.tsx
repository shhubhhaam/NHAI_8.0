"use client";

import type { Session } from "@supabase/supabase-js";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import { getSupabaseBrowserClient } from "./supabase/client";
import type { SupabaseClient } from "@supabase/supabase-js";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://127.0.0.1:8000";

export type AppRole = "reviewer" | "admin";

export interface AuthenticatedUser {
  user_id: string;
  email: string;
  role: AppRole;
}

interface AuthContextValue {
  session: Session | null;
  principal: AuthenticatedUser | null;
  loading: boolean;
  authError: string | null;
  signIn: (email: string, password: string, selectedRole: AppRole) => Promise<void>;
  signUp: (email: string, password: string) => Promise<{ emailConfirmationRequired: boolean }>;
  signOut: () => Promise<void>;
}

class RoleNotAssignedError extends Error {}

const ROLE_NOT_ASSIGNED_DETAIL =
  "Your account has not been assigned an application role.";

const AuthContext = createContext<AuthContextValue>({
  session: null,
  principal: null,
  loading: true,
  authError: null,
  signIn: async () => {
    throw new Error("Authentication is not ready.");
  },
  signUp: async () => {
    throw new Error("Authentication is not ready.");
  },
  signOut: async () => {
    throw new Error("Authentication is not ready.");
  },
});

async function loadPrincipal(session: Session): Promise<AuthenticatedUser> {
  const response = await fetch(`${API_BASE}/api/auth/me`, {
    headers: { Authorization: `Bearer ${session.access_token}` },
    cache: "no-store",
  });
  const result: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail =
      typeof result === "object" && result !== null && "detail" in result
        ? String(result.detail)
        : "Could not verify the account role.";
    if (response.status === 403 && detail === ROLE_NOT_ASSIGNED_DETAIL) {
      throw new RoleNotAssignedError(detail);
    }
    throw new Error(detail);
  }
  if (
    typeof result !== "object" ||
    result === null ||
    !("user_id" in result) ||
    typeof result.user_id !== "string" ||
    !("email" in result) ||
    typeof result.email !== "string" ||
    !("role" in result) ||
    (result.role !== "reviewer" && result.role !== "admin")
  ) {
    throw new Error("The API returned an invalid account profile.");
  }
  return {
    user_id: result.user_id,
    email: result.email,
    role: result.role,
  };
}

async function registerReviewer(session: Session): Promise<void> {
  const response = await fetch(`${API_BASE}/api/auth/register`, {
    method: "POST",
    headers: { Authorization: `Bearer ${session.access_token}` },
    cache: "no-store",
  });
  if (response.ok || response.status === 409) return;

  const result: unknown = await response.json().catch(() => null);
  const detail =
    typeof result === "object" && result !== null && "detail" in result
      ? String(result.detail)
      : "Could not assign reviewer access.";
  throw new Error(detail);
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [principal, setPrincipal] = useState<AuthenticatedUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [authError, setAuthError] = useState<string | null>(null);
  const authRequestId = useRef(0);

  useEffect(() => {
    let active = true;
    let client: SupabaseClient;
    try {
      client = getSupabaseBrowserClient();
    } catch (error) {
      setAuthError(error instanceof Error ? error.message : "Supabase Auth is not configured.");
      setLoading(false);
      return;
    }

    const syncSession = async (nextSession: Session | null) => {
      const currentRequestId = ++authRequestId.current;
      if (!active) return;
      setSession(nextSession);
      setAuthError(null);
      if (!nextSession) {
        setPrincipal(null);
        setLoading(false);
        return;
      }

      setLoading(true);
      try {
        const nextPrincipal = await loadPrincipal(nextSession);
        if (active && currentRequestId === authRequestId.current) setPrincipal(nextPrincipal);
      } catch (error) {
        if (active && currentRequestId === authRequestId.current) {
          setPrincipal(null);
          setAuthError(error instanceof Error ? error.message : "Could not verify the account.");
        }
      } finally {
        if (active && currentRequestId === authRequestId.current) setLoading(false);
      }
    };

    const {
      data: { subscription },
    } = client.auth.onAuthStateChange((_event, nextSession) => {
      void syncSession(nextSession);
    });
    void client.auth.getSession().then(({ data, error }) => {
      if (error) {
        setAuthError(error.message);
        setLoading(false);
        return;
      }
      void syncSession(data.session);
    });

    return () => {
      active = false;
      subscription.unsubscribe();
    };
  }, []);

  const signIn = useCallback(
    async (email: string, password: string, selectedRole: AppRole) => {
      const client = getSupabaseBrowserClient();
      const { data, error } = await client.auth.signInWithPassword({ email, password });
      if (error) throw new Error(error.message);
      if (!data.session) throw new Error("Supabase did not return an authenticated session.");

      try {
        let nextPrincipal: AuthenticatedUser;
        try {
          nextPrincipal = await loadPrincipal(data.session);
        } catch (profileError) {
          if (
            !(profileError instanceof RoleNotAssignedError) ||
            selectedRole !== "reviewer"
          ) {
            throw profileError;
          }
          await registerReviewer(data.session);
          nextPrincipal = await loadPrincipal(data.session);
        }
        if (nextPrincipal.role !== selectedRole) {
          throw new Error(
            `This account is registered as ${nextPrincipal.role}. Select that account type to continue.`,
          );
        }
        authRequestId.current += 1;
        setSession(data.session);
        setPrincipal(nextPrincipal);
        setAuthError(null);
      } catch (error) {
        const { error: signOutError } = await client.auth.signOut();
        if (signOutError) {
          const detail = error instanceof Error ? error.message : "Could not verify the account.";
          throw new Error(`${detail} Could not safely end the session: ${signOutError.message}`);
        }
        throw error;
      }
    },
    [],
  );

  const signUp = useCallback(async (email: string, password: string) => {
    const client = getSupabaseBrowserClient();
    const { data, error } = await client.auth.signUp({
      email,
      password,
      options: {
        emailRedirectTo: `${window.location.origin}/login`,
      },
    });
    if (error) throw new Error(error.message);
    if (!data.user) throw new Error("Supabase did not return the new account.");
    if (!data.session) return { emailConfirmationRequired: true };

    try {
      await registerReviewer(data.session);
      const nextPrincipal = await loadPrincipal(data.session);
      if (nextPrincipal.role !== "reviewer") {
        throw new Error("This account already has a different assigned role.");
      }
      authRequestId.current += 1;
      setSession(data.session);
      setPrincipal(nextPrincipal);
      setAuthError(null);
      return { emailConfirmationRequired: false };
    } catch (registrationError) {
      const detail =
        registrationError instanceof Error
          ? registrationError.message
          : "Could not activate reviewer access.";
      const { error: signOutError } = await client.auth.signOut();
      if (signOutError) {
        throw new Error(
          `Your account was created, but reviewer access could not be activated: ${detail}. Could not safely end the session: ${signOutError.message}`,
        );
      }
      throw new Error(
        `Your account was created, but reviewer access could not be activated: ${detail}`,
      );
    }
  }, []);

  const signOut = useCallback(async () => {
    const { error } = await getSupabaseBrowserClient().auth.signOut();
    if (error) throw new Error(error.message);
    setSession(null);
    setPrincipal(null);
  }, []);

  const value = useMemo(
    () => ({ session, principal, loading, authError, signIn, signUp, signOut }),
    [session, principal, loading, authError, signIn, signUp, signOut],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  return useContext(AuthContext);
}
