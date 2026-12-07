"use client";

import { type FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";

import { useAuth } from "@/lib/auth-context";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://127.0.0.1:8000";

type PeerRole = "reviewer" | "admin";
type QualificationStatus = "PENDING" | "VERIFIED" | "REJECTED";
type AssignmentStatus =
  | "ASSIGNED"
  | "IN_PROGRESS"
  | "SUBMITTED"
  | "CONFLICT_REPORTED";
type ChecklistStatus =
  | "PENDING"
  | "PASS"
  | "REVIEW"
  | "NOT PROVIDED"
  | "NOT VERIFIABLE"
  | "NOT APPLICABLE";

interface ReviewerProfile {
  user_id: string;
  email: string;
  rank_or_equivalent: string;
  retired_government_officer: boolean;
  highway_bridge_experience_years: number;
  qualification_status: QualificationStatus;
  qualification_review_notes: string | null;
  qualification_reviewed_at: string | null;
}

interface Assignment {
  id: string;
  submission_id: string;
  submission_code: string;
  submission_revision: string;
  project_code: string;
  project_name: string;
  reviewer_user_id: string;
  reviewer_email: string;
  status: AssignmentStatus;
  has_conflict_of_interest: boolean | null;
  involved_in_dpr_preparation: boolean | null;
  independence_declaration: string | null;
  declared_at: string | null;
  submitted_at: string | null;
  created_at: string;
}

interface ReviewDocument {
  id: string;
  filename: string;
  document_type: string;
  status: string;
  file_url: string;
}

interface ChecklistItem {
  id: string;
  check_id: string;
  check_name: string;
  guidance: string;
  status: ChecklistStatus;
  observation: string | null;
  evidence_reference: string | null;
  updated_at: string;
}

interface AssignmentDetail extends Assignment {
  items: ChecklistItem[];
  documents: ReviewDocument[];
}

interface Submission {
  id: string;
  submission_code: string;
  submission_revision: string;
  project_code: string;
  project_name: string;
  status: string;
}

interface PeerReviewWorkspaceProps {
  role: PeerRole;
}

const checklistStatuses: Exclude<ChecklistStatus, "PENDING">[] = [
  "PASS",
  "REVIEW",
  "NOT PROVIDED",
  "NOT VERIFIABLE",
  "NOT APPLICABLE",
];

async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const { data, error } = await getSupabaseBrowserClient().auth.getSession();
  if (error) throw new Error(error.message);
  if (!data.session?.access_token) throw new Error("Your session expired. Sign in again.");

  const headers = new Headers(init?.headers);
  headers.set("Authorization", `Bearer ${data.session.access_token}`);
  if (init?.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    cache: "no-store",
  });
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail =
      typeof payload === "object" && payload !== null && "detail" in payload
        ? String(payload.detail)
        : `Request failed (${response.status}).`;
    throw new Error(detail);
  }
  return payload as T;
}

async function apiBlob(path: string): Promise<Blob> {
  const { data, error } = await getSupabaseBrowserClient().auth.getSession();
  if (error) throw new Error(error.message);
  if (!data.session?.access_token) throw new Error("Your session expired. Sign in again.");
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { Authorization: `Bearer ${data.session.access_token}` },
    cache: "no-store",
  });
  if (!response.ok) {
    const payload: unknown = await response.json().catch(() => null);
    const detail =
      typeof payload === "object" && payload !== null && "detail" in payload
        ? String(payload.detail)
        : `Could not open source document (${response.status}).`;
    throw new Error(detail);
  }
  return response.blob();
}

function getErrorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong. Please try again.";
}

function statusLabel(status: string): string {
  return status.replaceAll("_", " ").toLowerCase().replace(/(^|\s)\S/g, (letter) => letter.toUpperCase());
}

export default function PeerReviewWorkspace({ role }: PeerReviewWorkspaceProps) {
  const { principal, signOut } = useAuth();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [profile, setProfile] = useState<ReviewerProfile | null>(null);
  const [rank, setRank] = useState("");
  const [retired, setRetired] = useState("");
  const [experience, setExperience] = useState("");
  const [profiles, setProfiles] = useState<ReviewerProfile[]>([]);
  const [qualificationNotes, setQualificationNotes] = useState("");
  const [qualificationReviewerId, setQualificationReviewerId] = useState("");

  const [assignments, setAssignments] = useState<Assignment[]>([]);
  const [selectedAssignmentId, setSelectedAssignmentId] = useState("");
  const [assignmentDetail, setAssignmentDetail] = useState<AssignmentDetail | null>(null);
  const [assignmentLoading, setAssignmentLoading] = useState(false);
  const assignmentDetailCache = useRef(new Map<string, AssignmentDetail>());
  const initialLoadStarted = useRef(false);
  const [detailRefreshKey, setDetailRefreshKey] = useState(0);
  const [submissions, setSubmissions] = useState<Submission[]>([]);
  const [selectedSubmissionId, setSelectedSubmissionId] = useState("");
  const [selectedReviewerId, setSelectedReviewerId] = useState("");

  const [conflict, setConflict] = useState("");
  const [involved, setInvolved] = useState("");
  const [declaration, setDeclaration] = useState("");
  const [preview, setPreview] = useState<{ filename: string; url: string; isPdf: boolean } | null>(
    null,
  );

  const verifiedProfiles = useMemo(
    () => profiles.filter((item) => item.qualification_status === "VERIFIED"),
    [profiles],
  );

  const setCachedAssignmentDetail = useCallback((detail: AssignmentDetail) => {
    assignmentDetailCache.current.set(detail.id, detail);
    setAssignmentDetail(detail);
  }, []);

  const run = useCallback(async (key: string, action: () => Promise<void>) => {
    setBusy(key);
    setError(null);
    setNotice(null);
    try {
      await action();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setBusy(null);
    }
  }, []);

  const loadReviewerData = useCallback(async () => {
    const [nextProfile, nextAssignments] = await Promise.all([
      apiRequest<ReviewerProfile | null>("/api/peer-reviews/profile"),
      apiRequest<Assignment[]>("/api/peer-reviews/assignments"),
    ]);
    setProfile(nextProfile);
    if (nextProfile) {
      setRank(nextProfile.rank_or_equivalent);
      setRetired(String(nextProfile.retired_government_officer));
      setExperience(String(nextProfile.highway_bridge_experience_years));
    }
    setAssignments(nextAssignments);
    setSelectedAssignmentId((current) =>
      current && nextAssignments.some((item) => item.id === current)
        ? current
        : nextAssignments[0]?.id ?? "",
    );
  }, []);

  const loadAdminData = useCallback(async () => {
    const [nextProfiles, nextSubmissions, nextAssignments] = await Promise.all([
      apiRequest<ReviewerProfile[]>("/api/peer-reviews/reviewers"),
      apiRequest<Submission[]>("/api/peer-reviews/submissions"),
      apiRequest<Assignment[]>("/api/peer-reviews/assignments"),
    ]);
    setProfiles(nextProfiles);
    setSubmissions(nextSubmissions);
    setAssignments(nextAssignments);
    setSelectedSubmissionId((current) =>
      current && nextSubmissions.some((item) => item.id === current)
        ? current
        : nextSubmissions[0]?.id ?? "",
    );
    setSelectedReviewerId((current) =>
      current && nextProfiles.some((item) => item.user_id === current)
        ? current
        : nextProfiles.find((item) => item.qualification_status === "VERIFIED")?.user_id ?? "",
    );
    setSelectedAssignmentId((current) =>
      current && nextAssignments.some((item) => item.id === current)
        ? current
        : nextAssignments[0]?.id ?? "",
    );
  }, []);

  const reload = useCallback(async () => {
    if (role === "reviewer") await loadReviewerData();
    else await loadAdminData();
    assignmentDetailCache.current.clear();
    setDetailRefreshKey((current) => current + 1);
  }, [loadAdminData, loadReviewerData, role]);

  useEffect(() => {
    if (initialLoadStarted.current) return;
    initialLoadStarted.current = true;
    void run("initial", reload);
  }, [reload, run]);

  useEffect(() => {
    if (!selectedAssignmentId) {
      setAssignmentDetail(null);
      setAssignmentLoading(false);
      return;
    }
    const cachedDetail = assignmentDetailCache.current.get(selectedAssignmentId);
    if (cachedDetail) {
      setAssignmentDetail(cachedDetail);
      setAssignmentLoading(false);
      return;
    }
    let active = true;
    setAssignmentDetail(null);
    setAssignmentLoading(true);
    void apiRequest<AssignmentDetail>(
      `/api/peer-reviews/assignments/${selectedAssignmentId}`,
    )
      .then((detail) => {
        if (active) setCachedAssignmentDetail(detail);
      })
      .catch((loadError: unknown) => {
        if (active) setError(getErrorMessage(loadError));
      })
      .finally(() => {
        if (active) setAssignmentLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedAssignmentId, detailRefreshKey, setCachedAssignmentDetail]);

  useEffect(() => {
    return () => {
      if (preview) URL.revokeObjectURL(preview.url);
    };
  }, [preview]);

  async function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await run("profile", async () => {
      const saved = await apiRequest<ReviewerProfile>("/api/peer-reviews/profile", {
        method: "PUT",
        body: JSON.stringify({
          rank_or_equivalent: rank.trim(),
          retired_government_officer: retired === "true",
          highway_bridge_experience_years: Number(experience),
        }),
      });
      setProfile(saved);
      setNotice("Qualification profile submitted. An administrator must verify it before assignments can be made.");
    });
  }

  async function declareIndependence(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!assignmentDetail) return;
    await run("declaration", async () => {
      const detail = await apiRequest<AssignmentDetail>(
        `/api/peer-reviews/assignments/${assignmentDetail.id}/declaration`,
        {
          method: "POST",
          body: JSON.stringify({
            has_conflict_of_interest: conflict === "true",
            involved_in_dpr_preparation: involved === "true",
            independence_declaration: declaration.trim(),
          }),
        },
      );
      setCachedAssignmentDetail(detail);
      setAssignments((current) =>
        current.map((item) => (item.id === detail.id ? detail : item)),
      );
      setNotice(
        detail.status === "CONFLICT_REPORTED"
          ? "Conflict recorded. This assignment is locked for your protection; contact the administrator."
          : "Independence declaration recorded. Source documents and checklist are now available.",
      );
    });
  }

  async function saveChecklistItem(
    item: ChecklistItem,
    form: HTMLFormElement,
  ) {
    if (!assignmentDetail) return;
    const data = new FormData(form);
    const outcome = String(data.get("status"));
    const evidenceReference = String(data.get("evidence_reference") ?? "").trim();
    if ((outcome === "PASS" || outcome === "REVIEW") && !evidenceReference) {
      setError("PASS and REVIEW findings require a source evidence reference.");
      return;
    }
    await run(`item-${item.id}`, async () => {
      const detail = await apiRequest<AssignmentDetail>(
        `/api/peer-reviews/assignments/${assignmentDetail.id}/items/${item.id}`,
        {
          method: "PATCH",
          body: JSON.stringify({
            status: outcome,
            observation: String(data.get("observation") ?? "").trim(),
            evidence_reference: evidenceReference || null,
          }),
        },
      );
      setCachedAssignmentDetail(detail);
      setNotice(`${item.check_id} saved.`);
    });
  }

  async function submitReview() {
    if (!assignmentDetail) return;
    if (!window.confirm("Submit this peer review? You will not be able to edit it afterward.")) {
      return;
    }
    await run("submit", async () => {
      const detail = await apiRequest<AssignmentDetail>(
        `/api/peer-reviews/assignments/${assignmentDetail.id}/submit`,
        { method: "POST" },
      );
      setCachedAssignmentDetail(detail);
      setAssignments((current) =>
        current.map((item) => (item.id === detail.id ? detail : item)),
      );
      setNotice("Peer review submitted and locked for further editing.");
    });
  }

  async function reviewQualification(
    reviewer: ReviewerProfile,
    status: "VERIFIED" | "REJECTED",
  ) {
    await run(`qualification-${reviewer.user_id}`, async () => {
      const updated = await apiRequest<ReviewerProfile>(
        `/api/peer-reviews/reviewers/${reviewer.user_id}/qualification`,
        {
          method: "PATCH",
          body: JSON.stringify({
            status,
            notes:
              qualificationReviewerId === reviewer.user_id
                ? qualificationNotes.trim() || null
                : null,
          }),
        },
      );
      setProfiles((current) =>
        current.map((item) => (item.user_id === updated.user_id ? updated : item)),
      );
      setQualificationNotes("");
      setQualificationReviewerId("");
      setNotice(`Qualification ${status.toLowerCase()}.`);
    });
  }

  async function createAssignment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await run("assign", async () => {
      const created = await apiRequest<AssignmentDetail>("/api/peer-reviews/assignments", {
        method: "POST",
        body: JSON.stringify({
          submission_id: selectedSubmissionId,
          reviewer_user_id: selectedReviewerId,
        }),
      });
      setAssignments((current) => [created, ...current]);
      setCachedAssignmentDetail(created);
      setSelectedAssignmentId(created.id);
      setNotice("Peer-review assignment created.");
    });
  }

  async function openDocument(document: ReviewDocument) {
    if (!assignmentDetail) return;
    await run(`document-${document.id}`, async () => {
      const blob = await apiBlob(document.file_url);
      const url = URL.createObjectURL(blob);
      setPreview({
        filename: document.filename,
        url,
        isPdf: document.filename.toLowerCase().endsWith(".pdf"),
      });
    });
  }

  const completeItems =
    assignmentDetail?.items.filter((item) => item.status !== "PENDING").length ?? 0;
  const canEditChecklist =
    role === "reviewer" && assignmentDetail?.status === "IN_PROGRESS";
  const isLocked =
    assignmentDetail?.status === "SUBMITTED" ||
    assignmentDetail?.status === "CONFLICT_REPORTED";

  return (
    <main className="peer-review-page">
      <header className="peer-review-header">
        <Link className="peer-review-brand" href={role === "admin" ? "/monitoring" : "/"}>
          <span className="peer-review-brand-mark">NH</span>
          <span>
            <strong>NHAI DPR</strong>
            <small>Independent peer review</small>
          </span>
        </Link>
        <div className="peer-review-account">
          <span>{principal?.email}</span>
          <span className="peer-role-tag">{role === "admin" ? "Administrator" : "Peer reviewer"}</span>
          <button className="button button-quiet" onClick={() => void run("signout", signOut)}>
            Sign out
          </button>
        </div>
      </header>

      <div className="peer-review-content">
        <div className="peer-review-heading">
          <div>
            <span className="eyebrow">{role === "admin" ? "ADMINISTRATION" : "ASSIGNED DPR WORK"}</span>
            <h1>{role === "admin" ? "Peer-review administration" : "Independent peer review"}</h1>
            <p>
              {role === "admin"
                ? "Verify reviewer qualifications, assign eligible reviewers, and monitor submitted reviews."
                : "Review only DPRs assigned to you. Declare independence before opening source documents."}
            </p>
          </div>
          <button
            className="button button-secondary"
            disabled={busy !== null}
            onClick={() => void run("refresh", reload)}
          >
            {busy === "refresh" ? <span className="spinner-small" /> : null}
            Refresh
          </button>
        </div>

        {error && <div className="peer-alert peer-alert-error" role="alert">{error}</div>}
        {notice && <div className="peer-alert peer-alert-success" role="status">{notice}</div>}
        {busy === "initial" && (
          <div className="peer-loading" aria-live="polite">
            <span className="spinner" />
            <span>Loading peer-review workspace…</span>
          </div>
        )}
        {assignmentLoading && (
          <div className="panel peer-loading" aria-live="polite">
            <span className="spinner" />
            <span>Loading assignment details…</span>
          </div>
        )}

        {role === "reviewer" ? (
          <div className="peer-review-grid">
            <section className="panel peer-panel">
              <div className="panel-heading">
                <div>
                  <h2>Reviewer qualification</h2>
                  <p>Submit your professional details for administrator verification.</p>
                </div>
                {profile && <span className={`peer-status peer-status-${profile.qualification_status.toLowerCase()}`}>{statusLabel(profile.qualification_status)}</span>}
              </div>
              {profile?.qualification_review_notes && (
                <p className="peer-review-note">
                  Administrator note: {profile.qualification_review_notes}
                </p>
              )}
              <form className="peer-form" onSubmit={(event) => void saveProfile(event)}>
                <label>
                  Rank or equivalent
                  <input value={rank} onChange={(event) => setRank(event.target.value)} minLength={2} maxLength={128} required />
                </label>
                <label>
                  Retired government officer?
                  <select value={retired} onChange={(event) => setRetired(event.target.value)} required>
                    <option value="">Select</option>
                    <option value="true">Yes</option>
                    <option value="false">No</option>
                  </select>
                </label>
                <label>
                  Highway / bridge experience (years)
                  <input type="number" min="0" max="80" value={experience} onChange={(event) => setExperience(event.target.value)} required />
                </label>
                <p className="peer-helper">
                  Assignment eligibility requires administrator verification and at least 10 years of highway or bridge experience as a retired government officer.
                </p>
                <button className="button button-primary" disabled={busy !== null}>
                  {busy === "profile" ? <span className="spinner-small" /> : null}
                  {profile ? "Update profile for verification" : "Submit qualification"}
                </button>
              </form>
            </section>

            <section className="panel peer-panel peer-assignment-list">
              <div className="panel-heading">
                <div>
                  <h2>My assignments</h2>
                  <p>Open an assignment to declare independence and complete its checklist.</p>
                </div>
                <span className="peer-count">{assignments.length}</span>
              </div>
              {assignments.length === 0 ? (
                <div className="peer-empty">
                  <strong>No DPRs assigned yet</strong>
                  <span>An administrator will assign eligible submissions after verifying your qualification.</span>
                </div>
              ) : (
                <div className="peer-assignment-list-items">
                  {assignments.map((item) => (
                    <button
                      className={`peer-assignment-card${selectedAssignmentId === item.id ? " selected" : ""}`}
                      key={item.id}
                      onClick={() => setSelectedAssignmentId(item.id)}
                    >
                      <span>
                        <strong>{item.project_code} · {item.project_name}</strong>
                        <small>{item.submission_code} · {item.submission_revision}</small>
                      </span>
                      <span className={`peer-status peer-status-${item.status.toLowerCase()}`}>{statusLabel(item.status)}</span>
                    </button>
                  ))}
                </div>
              )}
            </section>

            {assignmentDetail && (
              <section className="panel peer-panel peer-work-panel">
                <div className="panel-heading">
                  <div>
                    <span className="eyebrow">{assignmentDetail.project_code} · {assignmentDetail.submission_code} · {assignmentDetail.submission_revision}</span>
                    <h2>{assignmentDetail.project_name}</h2>
                    <p>
                      {assignmentDetail.status === "SUBMITTED"
                        ? "This review has been submitted and is read-only."
                        : assignmentDetail.status === "CONFLICT_REPORTED"
                          ? "A conflict was reported. This assignment is locked; contact the administrator."
                          : "Use the source documents to assess every checklist area and record evidence."}
                    </p>
                  </div>
                  <span className={`peer-status peer-status-${assignmentDetail.status.toLowerCase()}`}>{statusLabel(assignmentDetail.status)}</span>
                </div>

                {assignmentDetail.status === "ASSIGNED" && (
                  <div className="peer-declaration-callout">
                    <strong>Step 1 · Confirm independence before viewing files</strong>
                    <p>Declare any conflict or involvement in preparing this DPR. A conflict report locks the assignment and must be resolved by an administrator.</p>
                    <form className="peer-form peer-declaration-form" onSubmit={(event) => void declareIndependence(event)}>
                      <label>
                        Conflict of interest?
                        <select value={conflict} onChange={(event) => setConflict(event.target.value)} required>
                          <option value="">Select</option>
                          <option value="false">No conflict</option>
                          <option value="true">Conflict exists</option>
                        </select>
                      </label>
                      <label>
                        Involved in preparing this DPR?
                        <select value={involved} onChange={(event) => setInvolved(event.target.value)} required>
                          <option value="">Select</option>
                          <option value="false">No</option>
                          <option value="true">Yes</option>
                        </select>
                      </label>
                      <label className="peer-full-width">
                        Independence declaration
                        <textarea value={declaration} onChange={(event) => setDeclaration(event.target.value)} minLength={20} maxLength={4000} rows={3} required placeholder="I confirm that I have reviewed the assignment and disclose..." />
                      </label>
                      <button className="button button-primary" disabled={busy !== null || declaration.trim().length < 20}>
                        {busy === "declaration" ? <span className="spinner-small" /> : null}
                        Record declaration
                      </button>
                    </form>
                  </div>
                )}

                {assignmentDetail.status !== "CONFLICT_REPORTED" && (
                  <>
                    <div className="peer-section-heading">
                      <div>
                        <h3>Source documents</h3>
                        <p>{assignmentDetail.status === "ASSIGNED" ? "Document access unlocks after a conflict-free declaration." : "Open a source and reference its page, section, drawing, or schedule in your findings."}</p>
                      </div>
                    </div>
                    <div className="peer-documents">
                      {assignmentDetail.documents.map((document) => (
                        <div className="peer-document-row" key={document.id}>
                          <span>
                            <strong>{document.filename}</strong>
                            <small>{document.document_type.replaceAll("_", " ")} · {statusLabel(document.status)}</small>
                          </span>
                          <button
                            className="button button-secondary"
                            disabled={assignmentDetail.status === "ASSIGNED" || busy !== null}
                            onClick={() => void openDocument(document)}
                          >
                            {busy === `document-${document.id}` ? <span className="spinner-small" /> : null}
                            Open source
                          </button>
                        </div>
                      ))}
                    </div>

                    <div className="peer-section-heading peer-checklist-heading">
                      <div>
                        <h3>Technical review checklist</h3>
                        <p>All {assignmentDetail.items.length} areas must be completed before sign-off. PASS and REVIEW findings require a source reference.</p>
                      </div>
                      <span className="peer-count">{completeItems}/{assignmentDetail.items.length}</span>
                    </div>
                    <div className="peer-checklist">
                      {assignmentDetail.items.map((item) => (
                        <form
                          className="peer-check-item"
                          key={item.id}
                          onSubmit={(event) => {
                            event.preventDefault();
                            void saveChecklistItem(item, event.currentTarget);
                          }}
                        >
                          <div className="peer-check-title">
                            <span className="peer-check-id">{item.check_id}</span>
                            <div>
                              <h4>{item.check_name}</h4>
                              <p>{item.guidance}</p>
                            </div>
                            <span className={`peer-status peer-status-${item.status.toLowerCase().replaceAll(" ", "-")}`}>{statusLabel(item.status)}</span>
                          </div>
                          <div className="peer-check-fields">
                            <label>
                              Finding
                              <select name="status" defaultValue={item.status === "PENDING" ? "" : item.status} required disabled={!canEditChecklist}>
                                <option value="" disabled>Select outcome</option>
                                {checklistStatuses.map((status) => <option value={status} key={status}>{statusLabel(status)}</option>)}
                              </select>
                            </label>
                            <label>
                              Observation
                              <textarea name="observation" defaultValue={item.observation ?? ""} rows={2} required disabled={!canEditChecklist} placeholder="Describe what the DPR shows, or what is missing." />
                            </label>
                            <label className="peer-full-width">
                              Evidence reference
                              <input name="evidence_reference" defaultValue={item.evidence_reference ?? ""} required={false} disabled={!canEditChecklist} placeholder="Document name and page / section / drawing reference" />
                            </label>
                            {canEditChecklist && (
                              <button className="button button-secondary" disabled={busy !== null}>
                                {busy === `item-${item.id}` ? <span className="spinner-small" /> : null}
                                Save finding
                              </button>
                            )}
                          </div>
                        </form>
                      ))}
                    </div>
                    {canEditChecklist && (
                      <div className="peer-submit-row">
                        <p>{completeItems < (assignmentDetail.items.length) ? `${assignmentDetail.items.length - completeItems} checklist item(s) still need a decision.` : "All checklist items are complete. Submission locks the review."}</p>
                        <button className="button button-primary" disabled={busy !== null || completeItems !== assignmentDetail.items.length} onClick={() => void submitReview()}>
                          {busy === "submit" ? <span className="spinner-small" /> : null}
                          Submit peer review
                        </button>
                      </div>
                    )}
                    {isLocked && assignmentDetail.status === "SUBMITTED" && (
                      <div className="peer-alert peer-alert-success">Submitted on {assignmentDetail.submitted_at ? new Date(assignmentDetail.submitted_at).toLocaleString() : "—"}. Checklist decisions are locked.</div>
                    )}
                  </>
                )}
              </section>
            )}
          </div>
        ) : (
          <div className="peer-review-grid peer-admin-grid">
            <section className="panel peer-panel">
              <div className="panel-heading">
                <div>
                  <h2>Reviewer qualifications</h2>
                  <p>Verify eligible profiles before assigning work. Rejections require a reason.</p>
                </div>
                <span className="peer-count">{profiles.length}</span>
              </div>
              {profiles.length === 0 ? (
                <div className="peer-empty">
                  <strong>No qualification profiles submitted</strong>
                  <span>Reviewer profiles will appear here after they submit their experience details.</span>
                </div>
              ) : (
                <div className="peer-profile-list">
                  {profiles.map((reviewer) => (
                    <article className="peer-profile-card" key={reviewer.user_id}>
                      <div className="peer-profile-heading">
                        <div>
                          <strong>{reviewer.email}</strong>
                          <small>{reviewer.rank_or_equivalent}</small>
                        </div>
                        <span className={`peer-status peer-status-${reviewer.qualification_status.toLowerCase()}`}>{statusLabel(reviewer.qualification_status)}</span>
                      </div>
                      <p>{reviewer.retired_government_officer ? "Retired government officer" : "Not marked as a retired government officer"} · {reviewer.highway_bridge_experience_years} years highway / bridge experience</p>
                      {reviewer.qualification_review_notes && <small className="peer-admin-note">Previous note: {reviewer.qualification_review_notes}</small>}
                      {reviewer.qualification_status !== "VERIFIED" && (
                        <div className="peer-qualification-actions">
                          <input aria-label={`Review note for ${reviewer.email}`} value={qualificationReviewerId === reviewer.user_id ? qualificationNotes : ""} onChange={(event) => { setQualificationReviewerId(reviewer.user_id); setQualificationNotes(event.target.value); }} placeholder="Optional verification note; required to reject" />
                          <button className="button button-primary" disabled={busy !== null || !reviewer.retired_government_officer || reviewer.highway_bridge_experience_years < 10} onClick={() => void reviewQualification(reviewer, "VERIFIED")}>
                            Verify
                          </button>
                          <button className="button button-danger" disabled={busy !== null || !qualificationNotes.trim() || qualificationReviewerId !== reviewer.user_id} onClick={() => void reviewQualification(reviewer, "REJECTED")}>
                            Reject
                          </button>
                        </div>
                      )}
                      {reviewer.qualification_status === "PENDING" && (!reviewer.retired_government_officer || reviewer.highway_bridge_experience_years < 10) && (
                        <small className="peer-inline-warning">Does not meet the minimum eligibility rule for verification.</small>
                      )}
                    </article>
                  ))}
                </div>
              )}
            </section>

            <section className="panel peer-panel">
              <div className="panel-heading">
                <div>
                  <h2>Assign a peer reviewer</h2>
                  <p>Only verified reviewers can be assigned. The API enforces the active-package limit and ownership exclusion.</p>
                </div>
              </div>
              <form className="peer-form" onSubmit={(event) => void createAssignment(event)}>
                <label>
                  DPR submission
                  <select value={selectedSubmissionId} onChange={(event) => setSelectedSubmissionId(event.target.value)} required>
                    {submissions.map((submission) => (
                      <option key={submission.id} value={submission.id}>
                        {submission.project_code} · {submission.submission_code} · {submission.submission_revision} ({statusLabel(submission.status)})
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Verified reviewer
                  <select value={selectedReviewerId} onChange={(event) => setSelectedReviewerId(event.target.value)} required>
                    {verifiedProfiles.map((reviewer) => <option key={reviewer.user_id} value={reviewer.user_id}>{reviewer.email} · {reviewer.rank_or_equivalent}</option>)}
                  </select>
                </label>
                <button className="button button-primary" disabled={busy !== null || !selectedSubmissionId || !verifiedProfiles.length}>
                  {busy === "assign" ? <span className="spinner-small" /> : null}
                  Create assignment
                </button>
                {!verifiedProfiles.length && <p className="peer-helper">Verify at least one eligible reviewer to enable assignments.</p>}
                {!submissions.length && <p className="peer-helper">No submissions are available to assign.</p>}
              </form>
            </section>

            <section className="panel peer-panel peer-admin-assignments">
              <div className="panel-heading">
                <div>
                  <h2>Assignment monitoring</h2>
                  <p>Submitted reviews are read-only to administrators. Reviewers retain responsibility for their findings.</p>
                </div>
                <span className="peer-count">{assignments.length}</span>
              </div>
              <div className="peer-assignment-list-items">
                {assignments.length === 0 ? (
                  <div className="peer-empty"><strong>No peer reviews assigned</strong></div>
                ) : assignments.map((assignment) => (
                  <button
                    className={`peer-assignment-card${selectedAssignmentId === assignment.id ? " selected" : ""}`}
                    key={assignment.id}
                    onClick={() => setSelectedAssignmentId(assignment.id)}
                  >
                    <span>
                      <strong>{assignment.project_code} · {assignment.project_name}</strong>
                      <small>{assignment.submission_code} · {assignment.submission_revision} · {assignment.reviewer_email}</small>
                    </span>
                    <span className={`peer-status peer-status-${assignment.status.toLowerCase()}`}>{statusLabel(assignment.status)}</span>
                  </button>
                ))}
              </div>
              {assignmentDetail && (
                <div className="peer-admin-detail">
                  <h3>{assignmentDetail.project_code} · {assignmentDetail.submission_code}</h3>
                  <p>Assigned to {assignmentDetail.reviewer_email}. {assignmentDetail.items.filter((item) => item.status !== "PENDING").length}/{assignmentDetail.items.length} checklist items complete.</p>
                  {assignmentDetail.independence_declaration && (
                    <details>
                      <summary>Independence declaration</summary>
                      <p>{assignmentDetail.independence_declaration}</p>
                    </details>
                  )}
                  {assignmentDetail.items.map((item) => (
                    <div className="peer-admin-check" key={item.id}>
                      <span><strong>{item.check_id} · {item.check_name}</strong><small>{item.observation || "No observation submitted"}</small></span>
                      <span className={`peer-status peer-status-${item.status.toLowerCase().replaceAll(" ", "-")}`}>{statusLabel(item.status)}</span>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>
        )}
      </div>

      {preview && (
        <div className="peer-modal-backdrop" role="presentation" onClick={() => setPreview(null)}>
          <section className="peer-preview-modal" role="dialog" aria-modal="true" aria-label={`Source document: ${preview.filename}`} onClick={(event) => event.stopPropagation()}>
            <header>
              <div><strong>{preview.filename}</strong><small>Assignment-scoped source document</small></div>
              <div className="peer-preview-actions">
                <a className="button button-secondary" href={preview.url} download={preview.filename}>Download</a>
                <button className="button button-quiet" onClick={() => setPreview(null)}>Close</button>
              </div>
            </header>
            {preview.isPdf ? (
              <iframe title={preview.filename} src={preview.url} />
            ) : (
              <div className="peer-preview-file">
                <strong>Preview is not available for this file type.</strong>
                <a className="button button-primary" href={preview.url} download={preview.filename}>Download source file</a>
              </div>
            )}
          </section>
        </div>
      )}
    </main>
  );
}
