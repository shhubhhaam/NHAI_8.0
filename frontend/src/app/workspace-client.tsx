"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  type ChangeEvent,
  type DragEvent,
  type FormEvent,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useAuth } from "../lib/auth-context";
import { getSupabaseBrowserClient } from "../lib/supabase/client";
import {
  getDocumentLoadNotice,
  getReviewEvidenceLocation,
  getReviewItemPreview,
  groupReviewItemsByDocument,
  mergeUploadedDocuments,
} from "./document-utils";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://127.0.0.1:8000";
const REVIEW_PAGE_SIZE = 50;

export type PageId =
  | "overview"
  | "projects"
  | "documents"
  | "review"
  | "verification"
  | "publishing"
  | "monitoring";
type TargetType = "FACT" | "TABLE" | "TEXT_BLOCK" | "GEOMETRY";
type Message = { kind: "success" | "error" | "info"; text: string };

interface Project {
  id: string;
  project_code: string;
  name: string;
  highway_number: string | null;
  state: string | null;
  description: string | null;
  created_at: string;
  updated_at: string;
}

interface Submission {
  id: string;
  project_id: string;
  submission_code: string;
  submission_revision: string;
  status: string;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

interface ProjectSubmission extends Submission {
  document_count: number;
}

interface DocumentCategory {
  code: string;
  label: string;
  sort_order: number;
}

interface SubmissionStatus {
  submission_id: string;
  project_id: string;
  submission_code: string;
  submission_revision: string;
  status: string;
  total_documents: number;
  duplicate_documents: number;
  unclassified_documents: number;
  documents_by_type: Record<string, number>;
  documents_by_status: Record<string, number>;
}

interface DocumentItem {
  id: string;
  project_id: string;
  submission_id: string;
  document_code: string;
  filename: string;
  document_type: string;
  classification_confidence: number | null;
  classification_method: string | null;
  file_hash: string;
  file_size: number;
  extension: string;
  mime_type: string;
  is_duplicate: boolean;
  duplicate_of_document_id: string | null;
  status: string;
  uploaded_at: string;
  created_at: string;
  updated_at: string;
}

interface UploadResult {
  submission_id: string;
  total_uploaded: number;
  duplicates_detected: number;
  documents: DocumentItem[];
}

interface ProjectDeleteResult {
  project_id: string;
  deleted_submissions: number;
  deleted_documents: number;
  deleted_files: number;
  cleanup_pending: boolean;
}

interface DocumentDeleteResult {
  document_id: string;
  filename: string;
  cleanup_pending: boolean;
}

interface SourceEvidence {
  id: string;
  document_id: string;
  page_number: number | null;
  sheet_name: string | null;
  table_number: number | null;
  row_index: number | null;
  column_index: number | null;
  cell_ref: string | null;
  bounding_box: number[] | null;
  raw_text: string | null;
  extraction_method: string;
  confidence: number;
}

interface ReviewItem {
  target_type: TargetType;
  item_id: string;
  document_id: string;
  document_code: string;
  filename: string;
  review_status: string;
  confidence: number;
  extraction_method: string;
  raw_payload: Record<string, unknown>;
  corrected_payload: Record<string, unknown> | null;
  evidence: SourceEvidence | null;
}

interface ReviewItemRef {
  target_type: TargetType;
  item_id: string;
}

interface ReviewDecision {
  id: string;
  decision: string;
  reviewer_id: string;
  reason: string | null;
  created_at: string;
}

interface ReviewItemDetail extends ReviewItem {
  history: ReviewDecision[];
}

interface VerificationFinding {
  id: string;
  check_id: string;
  check_name: string;
  status: string;
  severity: string;
  observation: string;
  expected_requirement: string;
  observed_value: string;
  expected_value: string;
  method: string;
  confidence: number;
  assumptions: string[];
  limitations: string[];
  recommended_action: string;
  requires_engineer_review: boolean;
  evidences: Array<{
    file_name: string;
    page: string | null;
    section_or_drawing: string | null;
    quote_or_data: string;
  }>;
}

interface VerificationCoverage {
  documents: number;
  pavement_records: number;
  chainage_sections: number;
  boq_items: number;
  published_data_available: boolean;
  submission_status: string;
}

interface VerificationSummary {
  submission_id: string;
  total_findings: number;
  action_required_count: number;
  outcome: string;
  pilot_note: string;
  coverage: VerificationCoverage;
  by_status: Record<string, number>;
  by_severity: Record<string, number>;
  run_at?: string | null;
  findings: VerificationFinding[];
}

interface VerificationReport {
  markdown_report: string;
  by_status: Record<string, number>;
  by_severity: Record<string, number>;
}

const VERIFICATION_STATUS_ORDER = [
  "FAIL",
  "REVIEW",
  "NOT PROVIDED",
  "NOT VERIFIABLE",
  "NOT APPLICABLE",
  "PASS",
] as const;

const VERIFICATION_SEVERITY_ORDER = ["Critical", "Major", "Minor", "Informational"] as const;

function verificationStatusTone(status: string): "pass" | "fail" | "review" | "missing" | "neutral" {
  const normalized = status.toUpperCase();
  if (normalized === "PASS") return "pass";
  if (normalized === "FAIL") return "fail";
  if (normalized === "REVIEW") return "review";
  if (normalized === "NOT PROVIDED" || normalized === "NOT VERIFIABLE" || normalized === "NOT APPLICABLE") {
    return "missing";
  }
  return "neutral";
}

function sortVerificationFindings(items: VerificationFinding[]): VerificationFinding[] {
  return [...items].sort((a, b) => {
    const statusDelta =
      VERIFICATION_STATUS_ORDER.indexOf(a.status as (typeof VERIFICATION_STATUS_ORDER)[number]) -
      VERIFICATION_STATUS_ORDER.indexOf(b.status as (typeof VERIFICATION_STATUS_ORDER)[number]);
    if (statusDelta !== 0) return statusDelta;
    const severityDelta =
      VERIFICATION_SEVERITY_ORDER.indexOf(a.severity as (typeof VERIFICATION_SEVERITY_ORDER)[number]) -
      VERIFICATION_SEVERITY_ORDER.indexOf(b.severity as (typeof VERIFICATION_SEVERITY_ORDER)[number]);
    if (severityDelta !== 0) return severityDelta;
    return a.check_id.localeCompare(b.check_id);
  });
}

function outcomeLabel(outcome: string): string {
  if (outcome === "CLEAR") return "All checked items clear";
  if (outcome === "NEEDS_ATTENTION") return "Action required";
  if (outcome === "INCOMPLETE") return "Incomplete / not fully verifiable";
  return humanize(outcome);
}

interface DocumentLoadResult {
  documentsError: string | null;
  statusError: string | null;
  loadedDocumentIds: string[] | null;
}

interface ExtractionBatchJob {
  id: string;
  document_id: string;
  document_code: string;
  filename: string;
  status: string;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
}

interface ExtractionBatchStatus {
  batch_id: string;
  submission_id: string;
  total_jobs: number;
  completed_jobs: number;
  failed_jobs: number;
  pending_jobs: number;
  running_jobs: number;
  jobs: ExtractionBatchJob[];
}

interface UploadProgress {
  stage: "uploading" | "processing" | "refreshing";
  fileCount: number;
  submissionId: string;
  percent: number | null;
}

const pages: Array<{ id: PageId; label: string; icon: string; path: string }> = [
  { id: "overview", label: "Overview", icon: "grid", path: "/" },
  { id: "projects", label: "Projects & submissions", icon: "project", path: "/projects" },
  { id: "documents", label: "Document register", icon: "document", path: "/documents" },
  { id: "review", label: "Review queue", icon: "review", path: "/review" },
  { id: "verification", label: "DPR verification", icon: "verify", path: "/verification" },
  { id: "publishing", label: "Publish & index", icon: "publish", path: "/publishing" },
  { id: "monitoring", label: "Reviewed DPR monitor", icon: "monitor", path: "/monitoring" },
];

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const { data, error } = await getSupabaseBrowserClient().auth.getSession();
  if (error) throw new Error(error.message);
  if (!data.session?.access_token) throw new Error("Your session expired. Sign in again.");
  const headers = new Headers(init?.headers);
  headers.set("Authorization", `Bearer ${data.session.access_token}`);
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  const responseText = await response.text();
  let payload: unknown = null;
  try {
    payload = responseText ? JSON.parse(responseText) : null;
  } catch {
    if (!response.ok && responseText && !responseText.trimStart().startsWith("<")) {
      payload = responseText;
    }
  }
  if (!response.ok) {
    const detail =
      typeof payload === "object" && payload !== null && "detail" in payload
        ? String(payload.detail)
        : typeof payload === "string" && payload.trim()
          ? payload.trim().slice(0, 300)
          : `Request failed (${response.status})`;
    throw new Error(detail);
  }
  return payload as T;
}

async function requestImageObjectUrl(path: string): Promise<string> {
  const { data, error } = await getSupabaseBrowserClient().auth.getSession();
  if (error) throw new Error(error.message);
  if (!data.session?.access_token) throw new Error("Your session expired. Sign in again.");
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { Authorization: `Bearer ${data.session.access_token}` },
    cache: "no-store",
  });
  if (!response.ok) throw new Error(`Could not load source page (${response.status}).`);
  return URL.createObjectURL(await response.blob());
}

function isUploadResult(payload: unknown): payload is UploadResult {
  return (
    typeof payload === "object" &&
    payload !== null &&
    "submission_id" in payload &&
    typeof payload.submission_id === "string" &&
    "total_uploaded" in payload &&
    typeof payload.total_uploaded === "number" &&
    "duplicates_detected" in payload &&
    typeof payload.duplicates_detected === "number" &&
    "documents" in payload &&
    Array.isArray(payload.documents)
  );
}

function uploadDocuments(
  formData: FormData,
  accessToken: string,
  onProgress: (percent: number) => void,
): Promise<UploadResult> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", `${API_BASE}/api/documents/upload`);
    request.setRequestHeader("Authorization", `Bearer ${accessToken}`);
    request.upload.addEventListener("progress", (event) => {
      if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100));
    });
    request.addEventListener("load", () => {
      let payload: unknown;
      try {
        payload = JSON.parse(request.responseText);
      } catch {
        payload = null;
      }
      if (request.status >= 200 && request.status < 300) {
        if (!isUploadResult(payload)) {
          reject(new Error("The server returned an invalid upload response."));
          return;
        }
        resolve(payload);
        return;
      }
      const detail =
        typeof payload === "object" && payload !== null && "detail" in payload
          ? String(payload.detail)
          : `Upload failed (${request.status})`;
      reject(new Error(detail));
    });
    request.addEventListener("error", () => reject(new Error("Network error while uploading. Check the API connection and try again.")));
    request.addEventListener("abort", () => reject(new Error("Upload was cancelled.")));
    request.send(formData);
  });
}
function itemKey(item: Pick<ReviewItem, "target_type" | "item_id">): string {
  return `${item.target_type}:${item.item_id}`;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : new Intl.DateTimeFormat("en-IN", {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

function humanize(value: string): string {
  return value
    .replaceAll("_", " ")
    .toLowerCase()
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function Icon({ name }: { name: string }) {
  const paths: Record<string, string> = {
    grid: "M3 3h7v7H3z M14 3h7v7h-7z M14 14h7v7h-7z M3 14h7v7H3z",
    project: "M3 7h18v13H3z M3 7l2-4h6l2 4 M13 11h4",
    document: "M6 3h8l4 4v14H6z M14 3v5h5 M9 13h6 M9 17h6",
    review: "M4 5h16 M4 10h10 M4 15h8 M16 15l2 2 4-5",
    verify: "M12 3l8 3v5c0 5-3.5 8.5-8 10-4.5-1.5-8-5-8-10V6z M8.5 11.5l2.2 2.2 4.8-5",
    publish: "M12 15V3 M7 8l5-5 5 5 M4 14v6h16v-6",
    chevron: "M9 18l6-6-6-6",
    menu: "M4 6h16 M4 12h16 M4 18h16",
  };
  return (
    <svg
      aria-hidden="true"
      className="icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={paths[name] ?? paths.document} />
    </svg>
  );
}

function Spinner({ small = false }: { small?: boolean }) {
  return <span aria-hidden="true" className={`spinner${small ? " spinner-small" : ""}`} />;
}

function ActionButton({
  children,
  loadingLabel,
  loading,
  variant = "primary",
  disabled,
  onClick,
  type = "button",
}: {
  children: React.ReactNode;
  loadingLabel: string;
  loading: boolean;
  variant?: "primary" | "secondary" | "success" | "danger" | "quiet";
  disabled?: boolean;
  onClick?: () => void;
  type?: "button" | "submit";
}) {
  return (
    <button
      className={`button button-${variant}`}
      type={type}
      disabled={disabled || loading}
      onClick={onClick}
    >
      {loading ? (
        <>
          <Spinner small />
          {loadingLabel}
        </>
      ) : (
        children
      )}
    </button>
  );
}

function StatusBadge({ value }: { value: string }) {
  const normalized = value.toLowerCase();
  const tone =
    /approved|complete|published|success|verified|accepted|^pass$|clear/.test(normalized)
      ? "green"
      : /fail|reject|critical|error|needs_attention|needs attention/.test(normalized)
        ? "red"
        : /pending|queue|warning|review|processing|running|major|incomplete|not provided|not verifiable/.test(
            normalized,
          )
          ? "amber"
          : /minor|informational|not applicable/.test(normalized)
            ? "neutral"
            : "neutral";
  return <span className={`badge badge-${tone}`}>{humanize(value)}</span>;
}

function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="empty-state">
      <span className="empty-state-mark">
        <Icon name="document" />
      </span>
      <h3>{title}</h3>
      <p>{description}</p>
      {action}
    </div>
  );
}

export default function NhaidprWorkspace({ initialPage }: { initialPage: PageId }) {
  const router = useRouter();
  const { principal, signOut } = useAuth();
  const activePage = initialPage;
  const isAdmin = principal?.role === "admin";
  const setActivePage = useCallback((page: PageId) => {
    const destination = pages.find((item) => item.id === page);
    if (destination) router.push(destination.path);
  }, [router]);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);
  const [message, setMessage] = useState<Message | null>(null);
  const [operation, setOperation] = useState<string | null>(null);

  const [projects, setProjects] = useState<Project[]>([]);
  const [projectsLoading, setProjectsLoading] = useState(true);
  const [projectSearch, setProjectSearch] = useState("");
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [projectSubmissions, setProjectSubmissions] = useState<ProjectSubmission[]>([]);
  const [projectSubmissionsLoading, setProjectSubmissionsLoading] = useState(false);
  const projectSubmissionsRequestId = useRef(0);
  const [editingProjectId, setEditingProjectId] = useState("");
  const [projectCode, setProjectCode] = useState("");
  const [projectName, setProjectName] = useState("");
  const [highwayNumber, setHighwayNumber] = useState("");
  const [projectState, setProjectState] = useState("");
  const [projectDescription, setProjectDescription] = useState("");

  const [submissionCode, setSubmissionCode] = useState("");
  const [submissionRevision, setSubmissionRevision] = useState("");
  const [submissionNotes, setSubmissionNotes] = useState("");
  const [submissionId, setSubmissionId] = useState("");
  const [submissionInfo, setSubmissionInfo] = useState<Submission | null>(null);
  const [submissionStatus, setSubmissionStatus] = useState<SubmissionStatus | null>(null);
  const [submissionStatusLoading, setSubmissionStatusLoading] = useState(false);

  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [documentsLoading, setDocumentsLoading] = useState(false);
  const documentsRequestId = useRef(0);
  const [extractionBatch, setExtractionBatch] = useState<ExtractionBatchStatus | null>(null);
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [uploadProgress, setUploadProgress] = useState<UploadProgress | null>(null);
  const [documentCategories, setDocumentCategories] = useState<DocumentCategory[]>([]);
  const [documentCategoriesLoading, setDocumentCategoriesLoading] = useState(true);
  const [isDragging, setIsDragging] = useState(false);
  const [documentSearch, setDocumentSearch] = useState("");
  const [documentTypeFilter, setDocumentTypeFilter] = useState("ALL");
  const [documentStatusFilter, setDocumentStatusFilter] = useState("ALL");
  const [selectedDocumentId, setSelectedDocumentId] = useState("");
  const [classificationType, setClassificationType] = useState("");

  const [items, setItems] = useState<ReviewItem[]>([]);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [detail, setDetail] = useState<ReviewItemDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [sourcePageUrl, setSourcePageUrl] = useState<string | null>(null);
  const [sourcePageError, setSourcePageError] = useState<string | null>(null);
  const [reviewLoading, setReviewLoading] = useState(false);
  const [reviewLoadingMore, setReviewLoadingMore] = useState(false);
  const [reviewHasMore, setReviewHasMore] = useState(false);
  const reviewRequestId = useRef(0);
  const [filterType, setFilterType] = useState<TargetType | "ALL">("FACT");
  const [reviewScope, setReviewScope] = useState<"current" | "all">("all");
  const [checkedKeys, setCheckedKeys] = useState<Set<string>>(new Set());
  const [bulkSelectedItems, setBulkSelectedItems] = useState<ReviewItemRef[]>([]);
  const [bulkSelectionMode, setBulkSelectionMode] = useState<"eligible" | "all" | null>(null);
  const [minConfidenceGate, setMinConfidenceGate] = useState(0.85);
  const [editValue, setEditValue] = useState("");
  const [editUnit, setEditUnit] = useState("");
  const [editReason, setEditReason] = useState("");

  const [publishSummary, setPublishSummary] = useState<Record<string, unknown> | null>(null);
  const [embedSummary, setEmbedSummary] = useState<Record<string, unknown> | null>(null);
  const [findings, setFindings] = useState<VerificationFinding[]>([]);
  const [verificationSummary, setVerificationSummary] = useState<VerificationSummary | null>(null);
  const [verificationFilter, setVerificationFilter] = useState<string>("ALL");
  const [expandedFindingIds, setExpandedFindingIds] = useState<string[]>([]);
  const [markdownReport, setMarkdownReport] = useState("");

  const currentProject = projects.find((project) => project.id === selectedProjectId) ?? null;
  const selectedItem = useMemo(
    () => items.find((item) => itemKey(item) === selectedKey) ?? null,
    [items, selectedKey],
  );
  const reviewGroups = useMemo(() => groupReviewItemsByDocument(items), [items]);
  const selectedReviewCount = new Set([
    ...checkedKeys,
    ...bulkSelectedItems.map(itemKey),
  ]).size;
  const selectedDocument =
    documents.find((document) => document.id === selectedDocumentId) ?? null;
  const sourceImagePath =
    detail?.evidence?.page_number && detail.filename.toLowerCase().endsWith(".pdf")
      ? `/api/documents/${detail.document_id}/pages/${detail.evidence.page_number}/image${
          detail.evidence.bounding_box?.length === 4
            ? `?highlight=${detail.evidence.bounding_box.join(",")}`
            : ""
        }`
      : null;
  const extractionBatchId = extractionBatch?.batch_id ?? "";
  const extractionBatchSubmissionId = extractionBatch?.submission_id ?? "";
  const pageTitle = pages.find((page) => page.id === activePage)?.label ?? "Overview";
  const visiblePages = pages.filter((page) =>
    isAdmin
      ? ["monitoring", "projects", "documents", "verification"].includes(page.id)
      : page.id !== "monitoring",
  );

  const runOperation = useCallback(
    async (key: string, action: () => Promise<void>) => {
      if (operation) return;
      setOperation(key);
      setMessage(null);
      try {
        await action();
      } catch (error) {
        setMessage({
          kind: "error",
          text: error instanceof Error ? error.message : "Something went wrong. Please try again.",
        });
      } finally {
        setOperation(null);
      }
    },
    [operation],
  );

  const loadProjects = useCallback(async () => {
    setProjectsLoading(true);
    try {
      const result = await requestJson<Project[]>("/api/projects");
      setProjects(result);
      setBackendOnline(true);
      setSelectedProjectId((current) =>
        current && result.some((project) => project.id === current)
          ? current
          : result[0]?.id ?? "",
      );
    } catch (error) {
      setBackendOnline(false);
      setMessage({
        kind: "error",
        text: error instanceof Error ? error.message : "Could not connect to the API.",
      });
    } finally {
      setProjectsLoading(false);
    }
  }, []);

  const loadProjectSubmissions = useCallback(async (projectId: string) => {
    const requestId = ++projectSubmissionsRequestId.current;
    if (!projectId) {
      setProjectSubmissions([]);
      setProjectSubmissionsLoading(false);
      return;
    }
    setProjectSubmissionsLoading(true);
    try {
      const result = await requestJson<ProjectSubmission[]>(
        `/api/projects/${encodeURIComponent(projectId)}/submissions`,
      );
      if (requestId !== projectSubmissionsRequestId.current) return;
      setProjectSubmissions(result);
    } catch (error) {
      if (requestId !== projectSubmissionsRequestId.current) return;
      setProjectSubmissions([]);
      setMessage({
        kind: "error",
        text: error instanceof Error ? error.message : "Could not load this project's submissions.",
      });
    } finally {
      if (requestId === projectSubmissionsRequestId.current) {
        setProjectSubmissionsLoading(false);
      }
    }
  }, []);

  const loadDocumentCategories = useCallback(async () => {
    setDocumentCategoriesLoading(true);
    try {
      const result = await requestJson<DocumentCategory[]>("/api/documents/categories");
      setDocumentCategories(result);
    } catch (error) {
      setMessage({
        kind: "error",
        text: error instanceof Error ? error.message : "Could not load document categories.",
      });
    } finally {
      setDocumentCategoriesLoading(false);
    }
  }, []);

  const loadDocuments = useCallback(async (id: string): Promise<DocumentLoadResult> => {
    const requestId = ++documentsRequestId.current;
    if (!id.trim()) {
      const error = "Enter a submission ID to load its documents.";
      setMessage({ kind: "info", text: error });
      setDocumentsLoading(false);
      setSubmissionStatusLoading(false);
      return { documentsError: error, statusError: null, loadedDocumentIds: null };
    }
    setDocumentsLoading(true);
    setSubmissionStatusLoading(true);
    setSubmissionStatus(null);
    setMessage(null);
    const normalizedId = id.trim();
    let documentCount = 0;
    let loadedDocumentIds: string[] | null = null;

    try {
      const documentResult = await requestJson<DocumentItem[]>(
        `/api/documents/submission/${encodeURIComponent(normalizedId)}`,
      );
      if (requestId !== documentsRequestId.current) {
        return { documentsError: null, statusError: null, loadedDocumentIds: null };
      }
      documentCount = documentResult.length;
      loadedDocumentIds = documentResult.map((document) => document.id);
      setDocuments(documentResult);
      setSubmissionId(normalizedId);
      window.localStorage.setItem("nhai-dpr-active-submission-id", normalizedId);
      setSubmissionInfo((current) => (current?.id === normalizedId ? current : null));
      setSelectedDocumentId((current) =>
        current && documentResult.some((document) => document.id === current)
          ? current
          : documentResult[0]?.id ?? "",
      );
      setDocumentsLoading(false);
    } catch (error) {
      if (requestId !== documentsRequestId.current) {
        return { documentsError: null, statusError: null, loadedDocumentIds: null };
      }
      const reason = error instanceof Error ? error.message : "Unable to load this submission.";
      setMessage({ kind: "error", text: reason });
      setDocumentsLoading(false);
      setSubmissionStatusLoading(false);
      return { documentsError: reason, statusError: null, loadedDocumentIds: null };
    }

    try {
      const statusResult = await requestJson<SubmissionStatus>(
        `/api/submissions/${encodeURIComponent(normalizedId)}/status`,
      );
      if (requestId !== documentsRequestId.current) {
        return { documentsError: null, statusError: null, loadedDocumentIds: null };
      }
      setSubmissionStatus(statusResult);
      setSelectedProjectId(statusResult.project_id);
      setMessage(
        getDocumentLoadNotice(
          documentCount,
          statusResult.submission_code,
          statusResult.submission_revision,
        ),
      );
      return {
        documentsError: null,
        statusError: null,
        loadedDocumentIds,
      };
    } catch (error) {
      if (requestId !== documentsRequestId.current) {
        return { documentsError: null, statusError: null, loadedDocumentIds: null };
      }
      const reason = error instanceof Error ? error.message : "Unable to load the submission summary.";
      setSubmissionStatus(null);
      setMessage({
        kind: "info",
        text: `Documents loaded, but the submission summary could not be loaded: ${reason}`,
      });
      return {
        documentsError: null,
        statusError: reason,
        loadedDocumentIds,
      };
    } finally {
      if (requestId === documentsRequestId.current) {
        setSubmissionStatusLoading(false);
      }
    }
  }, []);

  const loadPending = useCallback(async () => {
    const requestId = ++reviewRequestId.current;
    setReviewLoading(true);
    setReviewLoadingMore(false);
    setCheckedKeys(new Set());
    setBulkSelectedItems([]);
    setBulkSelectionMode(null);
    try {
      if (activePage === "review" && reviewScope === "current" && !submissionId.trim()) {
        setItems([]);
        setCheckedKeys(new Set());
        setBulkSelectedItems([]);
        setBulkSelectionMode(null);
        setSelectedKey(null);
        setReviewHasMore(false);
        return;
      }
      const params = new URLSearchParams();
      if (activePage !== "monitoring" && filterType !== "ALL") {
        params.set("target_type", filterType);
      }
      if (activePage !== "monitoring" && reviewScope === "current" && submissionId.trim()) {
        params.set("submission_id", submissionId.trim());
      }
      if (activePage !== "monitoring") {
        params.set("limit", String(REVIEW_PAGE_SIZE + 1));
        params.set("offset", "0");
      }
      const query = params.toString() ? `?${params.toString()}` : "";
      const endpoint = activePage === "monitoring" ? "/api/reviews/monitor" : "/api/reviews/pending";
      const result = await requestJson<ReviewItem[]>(`${endpoint}${query}`);
      if (requestId !== reviewRequestId.current) return;
      const visibleItems =
        activePage === "monitoring" ? result : result.slice(0, REVIEW_PAGE_SIZE);
      setItems(visibleItems);
      setReviewHasMore(activePage === "review" && result.length > REVIEW_PAGE_SIZE);
      setCheckedKeys(new Set());
      setBulkSelectedItems([]);
      setBulkSelectionMode(null);
      setSelectedKey((current) =>
        current && visibleItems.some((item) => itemKey(item) === current)
          ? current
          : visibleItems[0]
            ? itemKey(visibleItems[0])
            : null,
      );
    } catch (error) {
      if (requestId !== reviewRequestId.current) return;
      setItems([]);
      setCheckedKeys(new Set());
      setBulkSelectedItems([]);
      setBulkSelectionMode(null);
      setSelectedKey(null);
      setReviewHasMore(false);
      setMessage({
        kind: "error",
        text: error instanceof Error ? error.message : "Could not load the review queue.",
      });
    } finally {
      if (requestId === reviewRequestId.current) setReviewLoading(false);
    }
  }, [activePage, filterType, reviewScope, submissionId]);

  const loadMorePending = useCallback(async () => {
    if (!reviewHasMore || reviewLoading || reviewLoadingMore) return;
    const requestId = ++reviewRequestId.current;
    setReviewLoadingMore(true);
    try {
      const params = new URLSearchParams({
        limit: String(REVIEW_PAGE_SIZE + 1),
        offset: String(items.length),
      });
      if (filterType !== "ALL") params.set("target_type", filterType);
      if (reviewScope === "current" && submissionId.trim()) {
        params.set("submission_id", submissionId.trim());
      }
      const result = await requestJson<ReviewItem[]>(
        `/api/reviews/pending?${params.toString()}`,
      );
      if (requestId !== reviewRequestId.current) return;
      const nextItems = result.slice(0, REVIEW_PAGE_SIZE);
      setItems((current) => [...current, ...nextItems]);
      setReviewHasMore(result.length > REVIEW_PAGE_SIZE);
    } catch (error) {
      if (requestId !== reviewRequestId.current) return;
      setMessage({
        kind: "error",
        text: error instanceof Error ? error.message : "Could not load more review records.",
      });
    } finally {
      if (requestId === reviewRequestId.current) setReviewLoadingMore(false);
    }
  }, [
    filterType,
    items.length,
    reviewHasMore,
    reviewLoading,
    reviewLoadingMore,
    reviewScope,
    submissionId,
  ]);

  useEffect(() => {
    void loadProjects();
  }, [loadProjects]);

  useEffect(() => {
    void loadProjectSubmissions(selectedProjectId);
  }, [loadProjectSubmissions, selectedProjectId]);

  useEffect(() => {
    void loadDocumentCategories();
  }, [loadDocumentCategories]);

  useEffect(() => {
    const savedSubmissionId = window.localStorage.getItem("nhai-dpr-active-submission-id");
    if (savedSubmissionId) {
      setSubmissionId(savedSubmissionId);
      void loadDocuments(savedSubmissionId);
    }
  }, [loadDocuments]);

  useEffect(() => {
    const storedBatch = window.sessionStorage.getItem("nhai-dpr-extraction-batch");
    if (storedBatch) {
      try {
        const parsed: unknown = JSON.parse(storedBatch);
        if (
          typeof parsed === "object" &&
          parsed !== null &&
          "batch_id" in parsed &&
          typeof parsed.batch_id === "string" &&
          "submission_id" in parsed &&
          typeof parsed.submission_id === "string" &&
          "jobs" in parsed &&
          Array.isArray(parsed.jobs)
        ) {
          setExtractionBatch(parsed as ExtractionBatchStatus);
        } else {
          window.sessionStorage.removeItem("nhai-dpr-extraction-batch");
        }
      } catch {
        window.sessionStorage.removeItem("nhai-dpr-extraction-batch");
      }
    }
  }, []);

  useEffect(() => {
    if (activePage === "review" || activePage === "monitoring") void loadPending();
  }, [activePage, loadPending]);

  useEffect(() => {
    if (
      extractionBatch &&
      extractionBatch.pending_jobs + extractionBatch.running_jobs > 0
    ) {
      window.sessionStorage.setItem("nhai-dpr-extraction-batch", JSON.stringify(extractionBatch));
    } else {
      window.sessionStorage.removeItem("nhai-dpr-extraction-batch");
    }
  }, [extractionBatch]);

  useEffect(() => {
    if (!extractionBatchId || !extractionBatchSubmissionId) return;
    let active = true;
    let timer: number | undefined;

    const pollBatch = async () => {
      try {
        const status = await requestJson<ExtractionBatchStatus>(
          `/api/extraction/submissions/${encodeURIComponent(extractionBatchSubmissionId)}/batches/${encodeURIComponent(extractionBatchId)}`,
        );
        if (!active) return;
        setExtractionBatch(status);
        if (status.pending_jobs + status.running_jobs > 0) {
          timer = window.setTimeout(() => void pollBatch(), 1200);
          return;
        }

        await loadDocuments(status.submission_id);
        if (!active) return;
        if (status.completed_jobs > 0 && !isAdmin) {
          setReviewScope("current");
          setActivePage("review");
        }
        setMessage({
          kind: status.failed_jobs > 0 ? "info" : "success",
          text: status.failed_jobs > 0
            ? `Extraction finished: ${status.completed_jobs} completed and ${status.failed_jobs} failed. Failed files are listed in the document register; review completed results next.`
            : `Extraction completed for all ${status.completed_jobs} documents. The review queue is refreshed; review and approve records before publishing.`,
        });
        return;
      } catch (error) {
        if (!active) return;
        setMessage({
          kind: "error",
          text: error instanceof Error
            ? `Could not refresh extraction progress: ${error.message}`
            : "Could not refresh extraction progress.",
        });
        timer = window.setTimeout(() => void pollBatch(), 3000);
      }
    };

    timer = window.setTimeout(() => void pollBatch(), 500);
    return () => {
      active = false;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [extractionBatchId, extractionBatchSubmissionId, isAdmin, loadDocuments, setActivePage]);

  useEffect(() => {
    if (!selectedItem) {
      setDetail(null);
      setDetailLoading(false);
      return;
    }
    let active = true;
    setDetailLoading(true);
    requestJson<ReviewItemDetail>(
      `/api/reviews/${selectedItem.target_type}/${selectedItem.item_id}`,
    )
      .then((result) => {
        if (!active) return;
        setDetail(result);
        const value =
          result.target_type === "FACT"
            ? result.corrected_payload?.numeric_value ?? result.raw_payload.numeric_value ?? ""
            : result.target_type === "TEXT_BLOCK"
              ? result.corrected_payload?.text ?? result.raw_payload.text ?? ""
              : result.corrected_payload ?? result.raw_payload;
        const unit = result.corrected_payload?.unit ?? result.raw_payload.unit ?? "";
        setEditValue(
          result.target_type === "FACT" || result.target_type === "TEXT_BLOCK"
            ? String(value)
            : JSON.stringify(value, null, 2),
        );
        setEditUnit(String(unit));
        setEditReason("");
      })
      .catch((error: unknown) => {
        if (active) {
          setMessage({
            kind: "error",
            text: error instanceof Error ? error.message : "Could not load this review item.",
          });
        }
      })
      .finally(() => {
        if (active) setDetailLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedItem]);

  useEffect(() => {
    if (!sourceImagePath) {
      setSourcePageUrl(null);
      setSourcePageError(null);
      return;
    }

    let active = true;
    let objectUrl: string | null = null;
    setSourcePageUrl(null);
    setSourcePageError(null);
    void requestImageObjectUrl(sourceImagePath)
      .then((url) => {
        objectUrl = url;
        if (active) setSourcePageUrl(url);
        else URL.revokeObjectURL(url);
      })
      .catch((error: unknown) => {
        if (active) {
          setSourcePageError(error instanceof Error ? error.message : "Could not load source page.");
        }
      });

    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [sourceImagePath]);

  useEffect(() => {
    if (activePage !== "verification" || !submissionId.trim()) return;
    let active = true;
    const encodedId = encodeURIComponent(submissionId.trim());
    Promise.all([
      requestJson<VerificationSummary>(`/api/verification/submissions/${encodedId}/results`),
      requestJson<VerificationReport>(`/api/verification/submissions/${encodedId}/report`),
    ])
      .then(([result, report]) => {
        if (active) {
          setVerificationSummary(result);
          setFindings(sortVerificationFindings(result.findings));
          setVerificationFilter("ALL");
          setExpandedFindingIds([]);
          setMarkdownReport(report.markdown_report);
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setVerificationSummary(null);
          setFindings([]);
          setVerificationFilter("ALL");
          setExpandedFindingIds([]);
          setMarkdownReport("");
          setMessage({
            kind: "error",
            text: error instanceof Error ? `Could not load verification results: ${error.message}` : "Could not load verification results.",
          });
        }
      });
    return () => {
      active = false;
    };
  }, [activePage, submissionId]);

  useEffect(() => {
    if (!message) return;
    const timer = window.setTimeout(() => setMessage(null), 6500);
    return () => window.clearTimeout(timer);
  }, [message]);

  const filteredProjects = useMemo(() => {
    const query = projectSearch.trim().toLowerCase();
    return projects.filter((project) =>
      `${project.project_code} ${project.name} ${project.highway_number ?? ""} ${project.state ?? ""}`
        .toLowerCase()
        .includes(query),
    );
  }, [projectSearch, projects]);

  const filteredDocuments = useMemo(() => {
    const query = documentSearch.trim().toLowerCase();
    return documents.filter((document) => {
      const matchesQuery =
        !query ||
        `${document.filename} ${document.document_code} ${document.document_type}`
          .toLowerCase()
          .includes(query);
      const matchesType =
        documentTypeFilter === "ALL" || document.document_type === documentTypeFilter;
      const matchesStatus =
        documentStatusFilter === "ALL" || document.status === documentStatusFilter;
      return matchesQuery && matchesType && matchesStatus;
    });
  }, [documentSearch, documentStatusFilter, documentTypeFilter, documents]);

  const resetProjectForm = () => {
    setEditingProjectId("");
    setProjectCode("");
    setProjectName("");
    setHighwayNumber("");
    setProjectState("");
    setProjectDescription("");
  };

  const handleEditProject = (project: Project) => {
    setSelectedProjectId(project.id);
    setEditingProjectId(project.id);
    setProjectCode(project.project_code);
    setProjectName(project.name);
    setHighwayNumber(project.highway_number ?? "");
    setProjectState(project.state ?? "");
    setProjectDescription(project.description ?? "");
  };

  const handleSaveProject = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const editing = Boolean(editingProjectId);
    await runOperation(editing ? "update-project" : "create-project", async () => {
      const saved = await requestJson<Project>(
        editing ? `/api/projects/${encodeURIComponent(editingProjectId)}` : "/api/projects",
        {
          method: editing ? "PATCH" : "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            project_code: projectCode.trim(),
            name: projectName.trim(),
            highway_number: highwayNumber.trim() || null,
            state: projectState.trim() || null,
            description: projectDescription.trim() || null,
          }),
        },
      );
      setProjects((current) =>
        editing
          ? current.map((item) => (item.id === saved.id ? saved : item))
          : [saved, ...current.filter((item) => item.id !== saved.id)],
      );
      setSelectedProjectId(saved.id);
      setMessage({
        kind: "success",
        text: `Project ${saved.project_code} ${editing ? "updated" : "created"} successfully.`,
      });
      resetProjectForm();
    });
  };

  const handleDeleteProject = async (project: Project) => {
    const confirmed = window.confirm(
      `Permanently delete "${project.name}" (${project.project_code})? Its submissions, document records, and uploaded files will also be deleted.`,
    );
    if (!confirmed) return;

    await runOperation(`delete-project:${project.id}`, async () => {
      const result = await requestJson<ProjectDeleteResult>(
        `/api/projects/${encodeURIComponent(project.id)}`,
        { method: "DELETE" },
      );
      const remainingProjects = projects.filter((item) => item.id !== project.id);
      setProjects(remainingProjects);
      if (selectedProjectId === project.id) {
        setSelectedProjectId(remainingProjects[0]?.id ?? "");
        setProjectSubmissions([]);
        resetProjectForm();
      }

      const activeProjectId = submissionInfo?.project_id ?? submissionStatus?.project_id;
      if (activeProjectId === project.id || selectedProjectId === project.id) {
        documentsRequestId.current += 1;
        setSubmissionId("");
        setSubmissionInfo(null);
        setSubmissionStatus(null);
        setDocuments([]);
        setSelectedDocumentId("");
        window.localStorage.removeItem("nhai-dpr-active-submission-id");
      }

      setMessage({
        kind: result.cleanup_pending ? "info" : "success",
        text: result.cleanup_pending
          ? `Project deleted with ${result.deleted_submissions} submission(s) and ${result.deleted_documents} document record(s). Some stored files could not be removed; contact an administrator.`
          : `Project deleted with ${result.deleted_submissions} submission(s), ${result.deleted_documents} document(s), and ${result.deleted_files} stored file(s).`,
      });
    });
  };

  const handleCreateSubmission = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedProjectId) {
      setMessage({ kind: "info", text: "Select a project before creating a submission." });
      return;
    }
    await runOperation("create-submission", async () => {
      const created = await requestJson<Submission>("/api/submissions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          project_id: selectedProjectId,
          submission_code: submissionCode.trim(),
          submission_revision: submissionRevision.trim(),
          notes: submissionNotes.trim() || null,
        }),
      });
      setSubmissionInfo(created);
      setSubmissionId(created.id);
      window.localStorage.setItem("nhai-dpr-active-submission-id", created.id);
      setSubmissionStatus(null);
      setDocuments([]);
      setProjectSubmissions((current) => [
        {
          ...created,
          document_count: 0,
        },
        ...current.filter((item) => item.id !== created.id),
      ]);
      setMessage({
        kind: "success",
        text: `Submission ${created.submission_code} (${created.submission_revision}) created.`,
      });
      setSubmissionCode("");
      setSubmissionRevision("");
      setSubmissionNotes("");
      void loadDocuments(created.id);
    });
  };

  const handleLoadProjectSubmission = async (submission: ProjectSubmission) => {
    const result = await loadDocuments(submission.id);
    if (!result.documentsError) setActivePage("documents");
  };

  const handleFileSelection = (event: ChangeEvent<HTMLInputElement>) => {
    setSelectedFiles((current) => [
      ...current,
      ...Array.from(event.target.files ?? []).filter(
        (file) => !current.some((existing) => existing.name === file.name && existing.size === file.size),
      ),
    ]);
    event.target.value = "";
  };

  const handleDrop = (event: DragEvent<HTMLLabelElement>) => {
    event.preventDefault();
    setIsDragging(false);
    if (operation === "upload") return;
    const incoming = Array.from(event.dataTransfer.files);
    setSelectedFiles((current) => [
      ...current,
      ...incoming.filter(
        (file) => !current.some((existing) => existing.name === file.name && existing.size === file.size),
      ),
    ]);
  };

  const handleUpload = async () => {
    if (!submissionId.trim()) {
      setMessage({ kind: "info", text: "Create or enter a submission ID before uploading files." });
      return;
    }
    if (selectedFiles.length === 0) {
      setMessage({ kind: "info", text: "Choose at least one DPR document to upload." });
      return;
    }
    const filesToUpload = [...selectedFiles];
    const targetSubmissionId = submissionId.trim();
    await runOperation("upload", async () => {
      setUploadProgress({
        stage: "uploading",
        fileCount: filesToUpload.length,
        submissionId: targetSubmissionId,
        percent: null,
      });
      try {
        const formData = new FormData();
        formData.append("submission_id", targetSubmissionId);
        filesToUpload.forEach((file) => formData.append("files", file));
        const { data: sessionData, error: sessionError } =
          await getSupabaseBrowserClient().auth.getSession();
        if (sessionError) throw new Error(sessionError.message);
        if (!sessionData.session?.access_token) {
          throw new Error("Your session expired. Sign in again before uploading.");
        }
        const result = await uploadDocuments(formData, sessionData.session.access_token, (percent) => {
          setUploadProgress((current) =>
            current?.stage === "uploading"
              ? { ...current, stage: percent === 100 ? "processing" : "uploading", percent }
              : current,
          );
        });
        setUploadProgress({
          stage: "refreshing",
          fileCount: result.total_uploaded,
          submissionId: result.submission_id,
          percent: 100,
        });
        setSelectedFiles([]);
        setSubmissionId(result.submission_id);
        window.localStorage.setItem("nhai-dpr-active-submission-id", result.submission_id);
        setDocuments((current) =>
          mergeUploadedDocuments(current, result.submission_id, result.documents),
        );
        setProjectSubmissions((current) =>
          current.map((submission) =>
            submission.id === result.submission_id
              ? { ...submission, document_count: submission.document_count + result.total_uploaded }
              : submission,
          ),
        );
        setSelectedDocumentId(result.documents[0]?.id ?? "");
        setDocumentSearch("");
        setDocumentTypeFilter("ALL");
        setDocumentStatusFilter("ALL");

        const refresh = await loadDocuments(result.submission_id);
        if (refresh.documentsError) {
          setMessage({
            kind: "error",
            text: `${result.total_uploaded} file${result.total_uploaded === 1 ? "" : "s"} uploaded and shown from the upload response, but the register could not be refreshed: ${refresh.documentsError}`,
          });
        } else if (
          result.documents.some(
            (uploaded) => !refresh.loadedDocumentIds?.includes(uploaded.id),
          )
        ) {
          const missingCount = result.documents.filter(
            (uploaded) => !refresh.loadedDocumentIds?.includes(uploaded.id),
          ).length;
          setMessage({
            kind: "error",
            text: `The upload endpoint confirmed ${result.documents.length} file${result.documents.length === 1 ? "" : "s"}, but the refreshed register is missing ${missingCount}. The records may not be committed to the database used by this register; refresh and check the backend upload logs.`,
          });
        } else if (refresh.statusError) {
          setMessage({
            kind: "error",
            text: `${result.total_uploaded} file${result.total_uploaded === 1 ? "" : "s"} uploaded and shown; the submission summary could not be refreshed: ${refresh.statusError}`,
          });
        } else {
          setMessage({
            kind: "success",
            text: `${result.total_uploaded} file${result.total_uploaded === 1 ? "" : "s"} uploaded; ${result.duplicates_detected} duplicate${result.duplicates_detected === 1 ? "" : "s"} detected.`,
          });
        }
      } finally {
        setUploadProgress(null);
      }
    });
  };

  const handleDeleteDocument = async (document: DocumentItem) => {
    if (
      !window.confirm(
        `Permanently delete "${document.filename}" and its extracted/review data? This cannot be undone.`,
      )
    ) {
      return;
    }

    await runOperation(`delete-document:${document.id}`, async () => {
      const result = await requestJson<DocumentDeleteResult>(
        `/api/documents/${document.id}`,
        { method: "DELETE" },
      );
      setDocuments((current) =>
        current.filter((registered) => registered.id !== document.id),
      );
      setProjectSubmissions((current) =>
        current.map((submission) =>
          submission.id === document.submission_id
            ? { ...submission, document_count: Math.max(0, submission.document_count - 1) }
            : submission,
        ),
      );

      const refresh = await loadDocuments(submissionId);
      if (refresh.documentsError) {
        setMessage({
          kind: "error",
          text: `${result.filename} was deleted, but the register could not be refreshed: ${refresh.documentsError}`,
        });
      } else if (refresh.statusError) {
        setMessage({
          kind: "error",
          text: `${result.filename} was deleted, but the submission summary could not be refreshed: ${refresh.statusError}`,
        });
      } else {
        setMessage({
          kind: result.cleanup_pending ? "info" : "success",
          text: result.cleanup_pending
            ? `${result.filename} was removed from the register, but its stored file could not be deleted. Contact an administrator.`
            : `${result.filename} and its extracted/review data were deleted.`,
        });
      }
    });
  };

  const handleStartBatchExtraction = async () => {
    const activeSubmissionId = submissionId.trim();
    if (!activeSubmissionId) {
      setMessage({ kind: "info", text: "Load a submission before starting extraction." });
      return;
    }
    if (!documents.length) {
      setMessage({ kind: "info", text: "There are no documents in this submission to extract." });
      return;
    }
    if (
      documents.some((document) => document.status === "EXTRACTED") &&
      !window.confirm(
        "Some documents already have extraction results. Run a new extraction for every document? Previous results stay in history; the review queue will show the latest completed run.",
      )
    ) {
      return;
    }

    await runOperation("batch-extract", async () => {
      const batch = await requestJson<ExtractionBatchStatus>(
        `/api/extraction/submissions/${encodeURIComponent(activeSubmissionId)}/start`,
        { method: "POST" },
      );
      setExtractionBatch(batch);
      setMessage({
        kind: "info",
        text: `Queued extraction for ${batch.total_jobs} documents. Progress will update here; the review queue opens when extraction finishes.`,
      });
    });
  };

  const handleRunExtraction = async (document: DocumentItem) => {
    await runOperation(`extract:${document.id}`, async () => {
      const result = await requestJson<{ status: string; error_message?: string | null }>(
        `/api/extraction/${document.id}/start`,
        { method: "POST" },
      );
      const refresh = await loadDocuments(document.submission_id);
      if (refresh.documentsError) {
        setMessage({
          kind: "error",
          text: `Extraction was accepted for ${document.filename}, but the register could not refresh: ${refresh.documentsError}`,
        });
      } else if (result.status === "FAILED") {
        setMessage({
          kind: "error",
          text: `Extraction failed for ${document.filename}: ${result.error_message || "See backend logs for details."}`,
        });
      } else if (refresh.statusError) {
        setMessage({
          kind: "error",
          text: `Extraction was accepted for ${document.filename}; documents are refreshed, but the submission summary could not be loaded: ${refresh.statusError}`,
        });
      } else {
        setReviewScope("current");
        setActivePage("review");
        setMessage({ kind: "success", text: `Extraction completed for ${document.filename}. Review the extracted records before publishing.` });
      }
    });
  };

  const handleSaveClassification = async () => {
    if (!selectedDocument) return;
    await runOperation(`classify:${selectedDocument.id}`, async () => {
      const updated = await requestJson<DocumentItem>(
        `/api/documents/${selectedDocument.id}/classification`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ document_type: classificationType, confidence: 1.0 }),
        },
      );
      setDocuments((current) =>
        current.map((document) => (document.id === updated.id ? updated : document)),
      );
      setMessage({
        kind: "success",
        text: `Classification updated for ${updated.filename}.`,
      });
    });
  };

  const handleReviewAction = async (action: "approve" | "reject" | "reextract") => {
    if (!detail) return;
    await runOperation(`review:${action}`, async () => {
      await requestJson<ReviewItemDetail>(
        `/api/reviews/${detail.target_type}/${detail.item_id}/${action}`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            reason: editReason.trim() || `${action} via Review UI`,
          }),
        },
      );
      const decision = {
        approve: "approved",
        reject: "rejected",
        reextract: "flagged for re-extraction",
      }[action];
      setMessage({
        kind: action === "reextract" ? "info" : "success",
        text:
          action === "reextract"
            ? `${detail.target_type} ${decision}. Start a new extraction from the Document Register when ready.`
            : `${detail.target_type} ${decision} successfully.`,
      });
      setSelectedKey(null);
      await loadPending();
    });
  };

  const handleSaveCorrection = async () => {
    if (!detail) return;
    if (!editReason.trim()) {
      setMessage({
        kind: "info",
        text: "Enter a reason before saving a correction.",
      });
      return;
    }
    let correctedPayload: Record<string, unknown>;
    if (detail.target_type === "FACT") {
      const numericValue = editValue.trim() === "" ? null : Number(editValue);
      if (numericValue !== null && !Number.isFinite(numericValue)) {
        setMessage({ kind: "error", text: "Enter a valid numeric value for this fact." });
        return;
      }
      correctedPayload = { numeric_value: numericValue, unit: editUnit.trim() || null };
    } else if (detail.target_type === "TEXT_BLOCK") {
      correctedPayload = { text: editValue };
    } else {
      try {
        const parsed: unknown = JSON.parse(editValue);
        if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
          setMessage({ kind: "error", text: "Corrected value must be a JSON object." });
          return;
        }
        correctedPayload = parsed as Record<string, unknown>;
      } catch {
        setMessage({ kind: "error", text: "Corrected JSON is invalid. Check the formatting and try again." });
        return;
      }
    }
    await runOperation("save-correction", async () => {
      const updated = await requestJson<ReviewItemDetail>(
        `/api/reviews/${detail.target_type}/${detail.item_id}`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            corrected_payload: correctedPayload,
            reason: editReason.trim(),
          }),
        },
      );
      setDetail(updated);
      setMessage({ kind: "success", text: "Correction saved to the review audit trail." });
      await loadPending();
    });
  };

  const handleSelectHighConfidenceFacts = async () => {
    if (!submissionId.trim()) {
      setMessage({ kind: "info", text: "Load a submission before selecting its facts." });
      return;
    }
    if (reviewScope !== "current" || filterType !== "FACT") {
      setMessage({
        kind: "info",
        text: "Choose Facts and Current submission before selecting eligible records.",
      });
      return;
    }

    await runOperation("select-high-confidence", async () => {
      const params = new URLSearchParams({
        target_type: "FACT",
        submission_id: submissionId.trim(),
        min_confidence: String(minConfidenceGate),
      });
      const eligibleRefs = await requestJson<ReviewItemRef[]>(
        `/api/reviews/pending/refs?${params.toString()}`,
      );
      setBulkSelectedItems(eligibleRefs);
      setCheckedKeys(new Set(eligibleRefs.map(itemKey)));
      setBulkSelectionMode("eligible");
      setMessage({
        kind: "success",
        text: `Selected ${eligibleRefs.length} pending fact(s) at or above ${Math.round(minConfidenceGate * 100)}% confidence. Check the selection, then confirm batch approval.`,
      });
    });
  };

  const handleSelectAllPending = async () => {
    if (reviewLoading || operation !== null) return;
    await runOperation("select-all-pending", async () => {
      const params = new URLSearchParams();
      if (filterType !== "ALL") params.set("target_type", filterType);
      if (reviewScope === "current" && submissionId.trim()) {
        params.set("submission_id", submissionId.trim());
      }
      const query = params.toString();
      const pendingRefs = await requestJson<ReviewItemRef[]>(
        `/api/reviews/pending/refs${query ? `?${query}` : ""}`,
      );
      setBulkSelectedItems(pendingRefs);
      setCheckedKeys(new Set(pendingRefs.map(itemKey)));
      setBulkSelectionMode(pendingRefs.length ? "all" : null);
      setMessage({
        kind: pendingRefs.length ? "success" : "info",
        text: pendingRefs.length
          ? `Selected all ${pendingRefs.length} pending record(s) in the current queue scope.`
          : "No pending records were found in the current queue scope.",
      });
    });
  };

  const clearBulkSelection = () => {
    setCheckedKeys(new Set());
    setBulkSelectedItems([]);
    setBulkSelectionMode(null);
  };

  const handleBatchApprove = async () => {
    if (reviewLoading || operation !== null) return;
    const selectedItems = new Map<string, ReviewItemRef>();
    for (const item of items) {
      if (checkedKeys.has(itemKey(item))) {
        selectedItems.set(itemKey(item), {
          target_type: item.target_type,
          item_id: item.item_id,
        });
      }
    }
    for (const item of bulkSelectedItems) {
      if (checkedKeys.has(itemKey(item))) selectedItems.set(itemKey(item), item);
    }
    const selected = [...selectedItems.values()].map((item) => ({
      target_type: item.target_type,
      item_id: item.item_id,
    }));
    if (!selected.length) return;
    const minConfidence = bulkSelectionMode === "all" ? 0 : minConfidenceGate;
    if (
      !window.confirm(
        bulkSelectionMode === "all"
          ? `Approve all ${selected.length} selected pending record(s), including records below the confidence threshold? Review the source evidence before continuing.`
          : `Approve ${selected.length} selected record(s)? Records below ${Math.round(minConfidence * 100)}% confidence will be skipped. Confidence is not a substitute for source review; continue only if these records are suitable for approval.`,
      )
    ) {
      return;
    }
    await runOperation("batch-approve", async () => {
      const result = await requestJson<{
        approved_count: number;
        skipped_count: number;
        skipped: Array<{ target_type: TargetType; item_id: string; reason: string }>;
      }>(
        "/api/reviews/batch-approve",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            min_confidence: minConfidence,
            reason:
              bulkSelectionMode === "all"
                ? "Bulk approval of all pending records in the selected queue scope."
                : `Batch approval with minimum confidence ${minConfidence.toFixed(2)}.`,
            items: selected,
          }),
        },
      );
      const skippedReasons = [
        ...new Set(result.skipped.map((item) => `${item.target_type}: ${item.reason}`)),
      ];
      const skippedDetails = result.skipped_count
        ? ` ${result.skipped_count} skipped: ${skippedReasons.slice(0, 3).join("; ")}${
            skippedReasons.length > 3 ? "; more skipped records have the same or additional reasons." : ""
          }`
        : "";
      setMessage({
        kind: result.skipped_count ? "info" : "success",
        text: `Batch review complete: ${result.approved_count} approved, ${result.skipped_count} skipped.${skippedDetails}`,
      });
      setSelectedKey(null);
      await loadPending();
    });
  };

  const handlePublish = async () => {
    if (!submissionId.trim()) {
      setMessage({ kind: "info", text: "Load or create a submission before publishing." });
      return;
    }
    await runOperation("publish", async () => {
      const result = await requestJson<Record<string, unknown>>(
        `/api/submissions/${encodeURIComponent(submissionId.trim())}/publish`,
        { method: "POST" },
      );
      setPublishSummary(result);
      setMessage({ kind: "success", text: "Stage 2 publication completed." });
    });
  };

  const handleIndexEmbeddings = async () => {
    if (!submissionId.trim()) {
      setMessage({ kind: "info", text: "Load or create a submission before indexing." });
      return;
    }
    await runOperation("index-embeddings", async () => {
      const result = await requestJson<Record<string, unknown>>(
        `/api/knowledge/submissions/${encodeURIComponent(submissionId.trim())}/index-embeddings`,
        { method: "POST" },
      );
      setEmbedSummary(result);
      setMessage({ kind: "success", text: "Embedding indexing completed." });
    });
  };

  const filteredFindings = useMemo(() => {
    if (verificationFilter === "ALL") return findings;
    if (verificationFilter === "ACTION") {
      return findings.filter((finding) => ["FAIL", "REVIEW", "NOT PROVIDED"].includes(finding.status));
    }
    return findings.filter((finding) => finding.status === verificationFilter);
  }, [findings, verificationFilter]);

  const toggleFindingExpanded = (findingId: string) => {
    setExpandedFindingIds((current) =>
      current.includes(findingId) ? current.filter((id) => id !== findingId) : [...current, findingId],
    );
  };

  const handleRunVerification = async () => {
    if (!submissionId.trim()) {
      setMessage({ kind: "info", text: "Load or create a submission before running verification." });
      return;
    }
    await runOperation("verification", async () => {
      const result = await requestJson<VerificationSummary>(
        `/api/verification/submissions/${encodeURIComponent(submissionId.trim())}/run`,
        { method: "POST" },
      );
      setVerificationSummary(result);
      setFindings(sortVerificationFindings(result.findings));
      setVerificationFilter("ALL");
      setExpandedFindingIds(
        result.findings
          .filter((finding) => ["FAIL", "REVIEW", "NOT PROVIDED"].includes(finding.status))
          .map((finding) => finding.id),
      );
      const report = await requestJson<VerificationReport>(
        `/api/verification/submissions/${encodeURIComponent(submissionId.trim())}/report`,
      );
      setMarkdownReport(report.markdown_report);
      const actionText =
        result.action_required_count > 0
          ? `${result.action_required_count} need attention`
          : "no blocking issues";
      setMessage({
        kind: result.outcome === "NEEDS_ATTENTION" ? "error" : "success",
        text: `Verification ${outcomeLabel(result.outcome).toLowerCase()} · ${result.total_findings} checks · ${actionText}.`,
      });
    });
  };

  const pageMetrics = [
    { label: "Registered projects", value: projectsLoading ? "…" : String(projects.length), note: "From the project register" },
    { label: "Submission documents", value: submissionStatus ? String(submissionStatus.total_documents) : "—", note: submissionStatus ? `${submissionStatus.submission_code} · ${submissionStatus.submission_revision}` : "Load a submission to view" },
    { label: "Unclassified", value: submissionStatus ? String(submissionStatus.unclassified_documents) : "—", note: "Current submission" },
    { label: "Verification findings", value: verificationSummary ? String(verificationSummary.total_findings) : "—", note: verificationSummary ? "Latest saved verification results" : "Run verification to populate" },
  ];

  const handleDocumentSearch = (event: ChangeEvent<HTMLInputElement>) => {
    setDocumentSearch(event.target.value);
  };

  return (
    <div className={`app-shell${sidebarCollapsed ? " sidebar-collapsed" : ""}`}>
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">NH</div>
          <div className="brand-copy">
            <strong>NHAI DPR</strong>
            <span>Review workspace</span>
          </div>
          <button
            className="icon-button sidebar-toggle"
            aria-label={sidebarCollapsed ? "Expand navigation" : "Collapse navigation"}
            title={sidebarCollapsed ? "Expand navigation" : "Collapse navigation"}
            onClick={() => setSidebarCollapsed((collapsed) => !collapsed)}
          >
            <Icon name="menu" />
          </button>
        </div>

        <div className="sidebar-section-label">WORKSPACE</div>
        <nav className="main-nav" aria-label="Main navigation">
          {visiblePages.map((page) => (
            <Link
              href={page.path}
              key={page.id}
              className={`nav-item${activePage === page.id ? " nav-item-active" : ""}`}
              title={sidebarCollapsed ? page.label : undefined}
              aria-current={activePage === page.id ? "page" : undefined}
            >
              <Icon name={page.icon} />
              <span>{page.label}</span>
              {page.id === "review" && items.length > 0 && !isAdmin && (
                <span className="nav-count">{items.length}</span>
              )}
            </Link>
          ))}
          <Link
            href={isAdmin ? "/peer-review-admin" : "/peer-review"}
            className="nav-item"
            title={sidebarCollapsed ? "Independent peer review" : undefined}
          >
            <span className="icon nav-text-icon" aria-hidden="true">PR</span>
            <span>Independent peer review</span>
          </Link>
        </nav>

        <div className="sidebar-context">
          <span className={`connection-dot ${backendOnline ? "online" : backendOnline === false ? "offline" : ""}`} />
          <div>
            <strong>{backendOnline ? "API connected" : backendOnline === false ? "API unavailable" : "Connecting"}</strong>
            <span>{API_BASE}</span>
          </div>
        </div>
        <div className="profile-block">
          <div className="profile-avatar">{principal?.email.slice(0, 1).toUpperCase() || "?"}</div>
          <div className="profile-copy">
            <strong>{principal?.email ?? "Account"}</strong>
            <span>{isAdmin ? "Administrator · read only" : "Verified reviewer"}</span>
          </div>
        </div>
        <button
          className="sign-out-button"
          onClick={() =>
            void runOperation("sign-out", async () => {
              await signOut();
              window.sessionStorage.removeItem("nhai-dpr-extraction-batch");
            })
          }
          disabled={operation !== null}
        >
          Sign out
        </button>
      </aside>

      <div className="workspace">
        <header className="topbar">
          <div className="topbar-title">
            <div className="breadcrumbs">Workspace <Icon name="chevron" /> {pageTitle}</div>
            <h1>{pageTitle}</h1>
          </div>
          <div className="topbar-tools">
            <label className="top-search">
              <span className="search-icon" aria-hidden="true">⌕</span>
              <input
                value={documentSearch}
                onChange={handleDocumentSearch}
                onFocus={() => setActivePage("documents")}
                placeholder="Search documents in submission"
                aria-label="Search documents in active submission"
              />
              <kbd>⌘ K</kbd>
            </label>
            <span className={`api-pill ${backendOnline ? "api-pill-online" : backendOnline === false ? "api-pill-offline" : ""}`}>
              <span className="connection-dot" />
              {backendOnline ? "Connected" : backendOnline === false ? "Offline" : "Connecting"}
            </span>
            <span className={`role-pill${isAdmin ? " role-pill-admin" : ""}`}>
              {isAdmin ? "ADMIN · READ ONLY" : "REVIEWER"}
            </span>
          </div>
        </header>

        <main className="content">
          {message && (
            <div className={`notice notice-${message.kind}`} role={message.kind === "error" ? "alert" : "status"}>
              <span>{message.kind === "success" ? "✓" : message.kind === "error" ? "!" : "i"}</span>
              <p>{message.text}</p>
              <button className="notice-dismiss" aria-label="Dismiss notification" onClick={() => setMessage(null)}>×</button>
            </div>
          )}

          <div className="context-strip">
            <div>
              <span className="eyebrow">ACTIVE PROJECT</span>
              <strong>{currentProject ? `${currentProject.project_code} · ${currentProject.name}` : "No project selected"}</strong>
            </div>
            <div className="context-divider" />
            <div className="submission-context">
              <span className="eyebrow">ACTIVE SUBMISSION</span>
              <strong>
                {submissionInfo
                  ? `${submissionInfo.submission_code} · ${submissionInfo.submission_revision}`
                  : submissionStatus
                    ? `${submissionStatus.submission_code} · ${submissionStatus.submission_revision}`
                    : submissionId
                      ? `${submissionId.slice(0, 8)}…`
                      : "Not loaded"}
              </strong>
            </div>
            {submissionStatus && <StatusBadge value={submissionStatus.status} />}
          </div>

          {activePage === "overview" && (
            <section className="page-section">
              <div className="page-intro">
                <div>
                  <span className="eyebrow">ENGINEERING DOCUMENT CONTROL</span>
                  <h2>DPR review at a glance</h2>
                  <p>Track registered projects and the current submission’s document and verification status.</p>
                </div>
                <ActionButton
                  loading={operation === "refresh-projects"}
                  loadingLabel="Refreshing…"
                  variant="secondary"
                  onClick={() => void runOperation("refresh-projects", loadProjects)}
                >
                  Refresh workspace
                </ActionButton>
              </div>

              <div className="metric-grid">
                {pageMetrics.map((metric, index) => (
                  <article className="metric-card" key={metric.label}>
                    <span className={`metric-icon metric-icon-${index}`}><Icon name={["project", "document", "review", "verify"][index]} /></span>
                    <div className="metric-value">{metric.value}</div>
                    <div className="metric-label">{metric.label}</div>
                    <div className="metric-note">{metric.note}</div>
                  </article>
                ))}
              </div>

              <div className="overview-grid">
                <section className="panel">
                  <div className="panel-heading">
                    <div>
                      <span className="eyebrow">PROJECT REGISTER</span>
                      <h3>Projects</h3>
                    </div>
                    <button className="text-button" onClick={() => setActivePage("projects")}>View projects <Icon name="chevron" /></button>
                  </div>
                  {projectsLoading ? (
                    <div className="skeleton-list" aria-label="Loading projects">
                      <span /><span /><span />
                    </div>
                  ) : projects.length === 0 ? (
                    <EmptyState title="No projects registered" description={isAdmin ? "No project records are available to monitor." : "Create a project to start organizing DPR submissions."} action={!isAdmin && <button className="button button-primary" onClick={() => setActivePage("projects")}>Create a project</button>} />
                  ) : (
                    <div className="compact-list">
                      {projects.slice(0, 5).map((project) => (
                        <button
                          className="compact-row"
                          key={project.id}
                          onClick={() => {
                            setSelectedProjectId(project.id);
                            setActivePage("projects");
                          }}
                        >
                          <span className="project-symbol"><Icon name="project" /></span>
                          <span className="compact-main"><strong>{project.name}</strong><small>{project.project_code}{project.highway_number ? ` · NH ${project.highway_number}` : ""}</small></span>
                          <span className="compact-meta">{project.state || "State not set"} <Icon name="chevron" /></span>
                        </button>
                      ))}
                    </div>
                  )}
                </section>

                <section className="panel submission-panel">
                  <div className="panel-heading">
                    <div>
                      <span className="eyebrow">CURRENT WORK ITEM</span>
                      <h3>Submission status</h3>
                    </div>
                    <span className="panel-icon"><Icon name="document" /></span>
                  </div>
                  {submissionStatusLoading && !submissionStatus ? (
                    <div className="detail-loading"><Spinner /><strong>Loading submission status…</strong><span>Getting the latest document and processing counts.</span></div>
                  ) : submissionStatus ? (
                    <>
                      <div className="submission-title">
                        <strong>{submissionStatus.submission_code}</strong>
                        <StatusBadge value={submissionStatus.status} />
                      </div>
                      <p className="muted-copy">Revision {submissionStatus.submission_revision} · {submissionStatus.total_documents} documents registered</p>
                      <div className="status-progress">
                        <div><span>Classification coverage</span><strong>{submissionStatus.total_documents ? `${Math.round(((submissionStatus.total_documents - submissionStatus.unclassified_documents) / submissionStatus.total_documents) * 100)}%` : "—"}</strong></div>
                        <div className="progress-track"><span style={{ width: `${submissionStatus.total_documents ? ((submissionStatus.total_documents - submissionStatus.unclassified_documents) / submissionStatus.total_documents) * 100 : 0}%` }} /></div>
                      </div>
                      <button className="button button-secondary full-width" onClick={() => setActivePage("documents")}>Open document register <Icon name="chevron" /></button>
                    </>
                  ) : (
                    <EmptyState title="No submission loaded" description="Create or load a submission to see its real processing status." action={<button className="button button-secondary" onClick={() => setActivePage("projects")}>Manage submissions</button>} />
                  )}
                </section>
              </div>

              <section className="workflow-note">
                <div className="workflow-note-icon"><Icon name="verify" /></div>
                <div><strong>Human oversight remains central</strong><p>AI-extracted information is presented for review. Verification results are decision support, not an official engineering approval.</p></div>
              </section>
            </section>
          )}

          {activePage === "projects" && (
            <section className="page-section">
              <div className="page-intro">
                <div><span className="eyebrow">{isAdmin ? "WORKSPACE MONITORING" : "PROJECT & SUBMISSION CONTROL"}</span><h2>{isAdmin ? "Project overview" : "Manage projects"}</h2><p>{isAdmin ? "Browse project and submission records. Administrator access is read-only." : "Review project details, manage submission revisions, and open their document registers."}</p></div>
                <ActionButton
                  loading={operation === "refresh-projects"}
                  loadingLabel="Refreshing…"
                  variant="secondary"
                  onClick={() => void runOperation("refresh-projects", async () => {
                    await loadProjects();
                    if (selectedProjectId) await loadProjectSubmissions(selectedProjectId);
                  })}
                >
                  Refresh projects
                </ActionButton>
              </div>

              <div className={`management-grid${isAdmin ? " management-grid-readonly" : ""}`}>
                <section className="panel">
                  <div className="panel-heading"><div><span className="eyebrow">PROJECT REGISTER</span><h3>Projects <span className="heading-count">{projects.length}</span></h3></div><label className="inline-search"><span aria-hidden="true">⌕</span><input value={projectSearch} onChange={(event) => setProjectSearch(event.target.value)} placeholder="Find a project" /></label></div>
                  {projectsLoading ? <div className="skeleton-list"><span /><span /><span /></div> : filteredProjects.length === 0 ? <EmptyState title={projects.length ? "No matching projects" : "No projects yet"} description={projects.length ? "Try another project name, code, highway number, or state." : isAdmin ? "No project records are available to monitor." : "Create the first project to begin a DPR workflow."} /> : (
                    <div className="project-list">
                      {filteredProjects.map((project) => (
                        <div className="project-list-item" key={project.id}>
                          <button className={`project-card${selectedProjectId === project.id ? " project-card-selected" : ""}`} onClick={() => setSelectedProjectId(project.id)}>
                            <span className="project-symbol"><Icon name="project" /></span>
                            <span className="project-card-main"><strong>{project.name}</strong><small>{project.project_code}{project.highway_number ? ` · ${project.highway_number}` : ""}</small><small>{project.state || "State not specified"}</small>{project.description && <small className="project-description">{project.description}</small>}</span>
                            {selectedProjectId === project.id && <span className="selected-mark">Selected</span>}
                          </button>
                          {!isAdmin && <div className="project-card-actions">
                            <button className="button button-quiet" onClick={() => handleEditProject(project)} aria-label={`Edit ${project.name}`}>Edit</button>
                            <button className="button button-danger" onClick={() => void handleDeleteProject(project)} disabled={operation !== null} aria-label={`Delete ${project.name}`}>Delete</button>
                          </div>}
                        </div>
                      ))}
                    </div>
                  )}
                </section>

                {!isAdmin && <div className="form-column">
                  <section className="panel">
                    <div className="panel-heading"><div><span className="eyebrow">{editingProjectId ? "PROJECT DETAILS" : "PROJECT SETUP"}</span><h3>{editingProjectId ? "Edit project" : "Create project"}</h3></div>{editingProjectId && <button className="text-button" onClick={resetProjectForm}>Cancel edit</button>}</div>
                    <form className="form-stack" onSubmit={(event) => void handleSaveProject(event)}>
                      <label className="field"><span>Project name <b>*</b></span><input required maxLength={255} value={projectName} onChange={(event) => setProjectName(event.target.value)} placeholder="Project name" /></label>
                      <div className="field-row">
                        <label className="field"><span>Project code <b>*</b></span><input required maxLength={64} value={projectCode} onChange={(event) => setProjectCode(event.target.value)} placeholder="Project code" /></label>
                        <label className="field"><span>Highway number</span><input maxLength={64} value={highwayNumber} onChange={(event) => setHighwayNumber(event.target.value)} placeholder="Highway number" /></label>
                      </div>
                      <label className="field"><span>State</span><input maxLength={128} value={projectState} onChange={(event) => setProjectState(event.target.value)} placeholder="State or territory" /></label>
                      <label className="field"><span>Description</span><textarea rows={3} value={projectDescription} onChange={(event) => setProjectDescription(event.target.value)} placeholder="Project description" /></label>
                      <ActionButton type="submit" loading={operation === (editingProjectId ? "update-project" : "create-project")} loadingLabel={editingProjectId ? "Saving changes…" : "Creating project…"}>{editingProjectId ? "Save project" : "Create project"}</ActionButton>
                    </form>
                  </section>

                  <section className="panel">
                    <div className="panel-heading"><div><span className="eyebrow">REVISION CONTROL</span><h3>Create submission</h3></div></div>
                    <form className="form-stack" onSubmit={(event) => void handleCreateSubmission(event)}>
                      <label className="field"><span>Project <b>*</b></span><select required value={selectedProjectId} onChange={(event) => setSelectedProjectId(event.target.value)}><option value="">Select a project</option>{projects.map((project) => <option key={project.id} value={project.id}>{project.project_code} · {project.name}</option>)}</select></label>
                      <div className="field-row">
                        <label className="field"><span>Submission code <b>*</b></span><input required maxLength={64} value={submissionCode} onChange={(event) => setSubmissionCode(event.target.value)} placeholder="Submission code" /></label>
                        <label className="field"><span>Revision <b>*</b></span><input required maxLength={32} value={submissionRevision} onChange={(event) => setSubmissionRevision(event.target.value)} placeholder="Revision" /></label>
                      </div>
                      <label className="field"><span>Notes</span><textarea rows={2} value={submissionNotes} onChange={(event) => setSubmissionNotes(event.target.value)} placeholder="Optional submission notes" /></label>
                      <ActionButton type="submit" loading={operation === "create-submission"} loadingLabel="Creating submission…" disabled={!projects.length}>Create submission</ActionButton>
                    </form>
                  </section>
                </div>}
              </div>

              <section className="panel project-submissions-panel">
                <div className="panel-heading">
                  <div><span className="eyebrow">PROJECT WORK HISTORY</span><h3>{currentProject ? `Submissions · ${currentProject.name}` : "Project submissions"}</h3></div>
                  {projectSubmissionsLoading && <span className="register-sync"><Spinner small /> Loading submissions…</span>}
                </div>
                {!selectedProjectId ? (
                  <EmptyState title="Select a project" description="Choose a project to see its submissions and document counts." />
                ) : projectSubmissionsLoading ? (
                  <div className="table-skeleton" aria-label="Loading project submissions"><span /><span /><span /></div>
                ) : projectSubmissions.length === 0 ? (
                  <EmptyState title="No submissions yet" description={isAdmin ? "This project has no submissions to monitor." : "Create the first submission revision for this project."} />
                ) : (
                  <div className="table-scroll">
                    <table className="data-table">
                      <thead><tr><th>Submission</th><th>Status</th><th>Documents</th><th>Created</th><th>Action</th></tr></thead>
                      <tbody>
                        {projectSubmissions.map((submission) => (
                          <tr key={submission.id}>
                            <td><strong>{submission.submission_code} · {submission.submission_revision}</strong><small className="submission-id">{submission.id}</small></td>
                            <td><StatusBadge value={submission.status} /></td>
                            <td>{submission.document_count}</td>
                            <td className="nowrap">{formatDate(submission.created_at)}</td>
                            <td><ActionButton loading={documentsLoading && submissionId === submission.id} loadingLabel="Loading…" variant="secondary" onClick={() => void handleLoadProjectSubmission(submission)}>Open register</ActionButton></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>

              {!isAdmin && <details className="manual-submission-load">
                <summary>Load a submission by ID</summary>
                <div className="load-form">
                  <label className="field"><span>Submission ID</span><input value={submissionId} onChange={(event) => setSubmissionId(event.target.value)} placeholder="Submission UUID" /></label>
                  <ActionButton loading={documentsLoading} loadingLabel="Loading…" variant="secondary" onClick={() => void loadDocuments(submissionId)}>Load submission</ActionButton>
                </div>
              </details>}
            </section>
          )}

          {activePage === "documents" && (
            <section className="page-section">
              <div className="page-intro">
                <div><span className="eyebrow">{isAdmin ? "READ-ONLY MONITORING" : "DOCUMENT MANAGEMENT"}</span><h2>Document register</h2><p>{isAdmin ? "Inspect submission documents and processing status. Administrator access is read-only." : "Upload and organize documents for the active DPR submission."}</p></div>
                <div className="intro-actions">
                  <span className="register-count">{documents.length} document{documents.length === 1 ? "" : "s"}</span>
                  {!isAdmin && <ActionButton
                    loading={operation === "batch-extract" || Boolean(
                      extractionBatch &&
                      extractionBatch.pending_jobs + extractionBatch.running_jobs > 0,
                    )}
                    loadingLabel="Extracting submission…"
                    variant="primary"
                    disabled={
                      !submissionId ||
                      !documents.length ||
                      documentsLoading ||
                      Boolean(
                        extractionBatch &&
                        extractionBatch.pending_jobs + extractionBatch.running_jobs > 0,
                      )
                    }
                    onClick={() => void handleStartBatchExtraction()}
                  >
                    Extract all documents
                  </ActionButton>}
                  <ActionButton loading={documentsLoading} loadingLabel="Refreshing…" variant="secondary" onClick={() => void loadDocuments(submissionId)} disabled={!submissionId}>Refresh register</ActionButton>
                </div>
              </div>

              {extractionBatch && (
                <section className="panel extraction-batch-panel" aria-live="polite">
                  <div className="extraction-batch-heading">
                    <span className="upload-progress-spinner">
                      {extractionBatch.pending_jobs + extractionBatch.running_jobs > 0
                        ? <Spinner />
                        : <span className="batch-complete-mark" aria-hidden="true">✓</span>}
                    </span>
                    <div className="upload-progress-copy">
                      <strong>
                        {extractionBatch.pending_jobs + extractionBatch.running_jobs > 0
                          ? `Extracting documents · ${extractionBatch.completed_jobs + extractionBatch.failed_jobs} of ${extractionBatch.total_jobs} finished`
                          : `Batch finished · ${extractionBatch.completed_jobs} completed, ${extractionBatch.failed_jobs} failed`}
                      </strong>
                      <span>
                        {extractionBatch.pending_jobs + extractionBatch.running_jobs > 0
                          ? `${extractionBatch.running_jobs} running · ${extractionBatch.pending_jobs} waiting`
                          : "Completed results are now available in the review queue. Failed documents remain in the register for retry."}
                      </span>
                    </div>
                    <span className="badge badge-blue">
                      {extractionBatch.pending_jobs + extractionBatch.running_jobs > 0 ? "Processing" : "Finished"}
                    </span>
                  </div>
                  <div
                    className="extraction-batch-track"
                    role="progressbar"
                    aria-label="Submission extraction progress"
                    aria-valuemin={0}
                    aria-valuemax={extractionBatch.total_jobs}
                    aria-valuenow={extractionBatch.completed_jobs + extractionBatch.failed_jobs}
                  >
                    <span
                      style={{
                        width: `${extractionBatch.total_jobs
                          ? ((extractionBatch.completed_jobs + extractionBatch.failed_jobs) /
                              extractionBatch.total_jobs) *
                            100
                          : 0}%`,
                      }}
                    />
                  </div>
                  <details className="extraction-batch-details">
                    <summary>View per-document results</summary>
                    <ul>
                      {extractionBatch.jobs.map((job) => (
                        <li key={job.id}>
                          <span>{job.document_code} · {job.filename}</span>
                          <StatusBadge value={job.status} />
                          {job.error_message && <small>{job.error_message}</small>}
                        </li>
                      ))}
                    </ul>
                  </details>
                </section>
              )}

              {!isAdmin && <section className="panel upload-panel">
                <div className="panel-heading"><div><span className="eyebrow">SUBMISSION UPLOAD</span><h3>Add DPR documents</h3><p className="panel-subtitle">Files will be added to the active submission; duplicates are identified by the server.</p></div><span className="panel-icon"><Icon name="publish" /></span></div>
                {!submissionId && <div className="inline-warning"><strong>Submission required</strong><span>Create or load a submission before uploading.</span><button className="text-button" onClick={() => setActivePage("projects")}>Choose submission <Icon name="chevron" /></button></div>}
                <label
                  className={`dropzone${isDragging ? " dropzone-active" : ""}${operation === "upload" ? " dropzone-disabled" : ""}`}
                  onDragOver={(event) => { event.preventDefault(); if (operation !== "upload") setIsDragging(true); }}
                  onDragLeave={() => setIsDragging(false)}
                  onDrop={handleDrop}
                >
                  <input type="file" multiple disabled={operation === "upload"} onChange={handleFileSelection} />
                  <span className="upload-symbol"><Icon name="publish" /></span>
                  <strong>Drag files here, or <span>browse to upload</span></strong>
                  <small>Select multiple files. Server-side validation and duplicate detection will be shown after upload.</small>
                </label>
                {uploadProgress && (
                  <div className="upload-progress-panel" role="status" aria-live="polite" aria-busy="true">
                    <span className="upload-progress-spinner"><Spinner /></span>
                    <div className="upload-progress-copy">
                      <strong>
                        {uploadProgress.stage === "uploading"
                          ? `Transferring ${uploadProgress.fileCount} document${uploadProgress.fileCount === 1 ? "" : "s"}${uploadProgress.percent === null ? "…" : ` · ${uploadProgress.percent}%`}`
                          : uploadProgress.stage === "processing"
                            ? "Files sent · waiting for server confirmation…"
                            : "Upload confirmed · refreshing document register…"}
                      </strong>
                      <span>
                        {uploadProgress.stage === "uploading"
                          ? `Uploading to submission ${uploadProgress.submissionId.slice(0, 8)}…`
                          : uploadProgress.stage === "processing"
                            ? "The transfer is complete; the server is registering and classifying the files."
                            : "The server saved the files; the document register is being synchronized."}
                      </span>
                    </div>
                    <span className="badge badge-blue">
                      {uploadProgress.stage === "uploading"
                        ? "Uploading"
                        : uploadProgress.stage === "processing"
                          ? "Processing"
                          : "Updating"}
                    </span>
                    <div className="upload-progress-track" aria-hidden="true">
                      <span
                        className={uploadProgress.percent === null ? "is-indeterminate" : ""}
                        style={uploadProgress.percent === null ? undefined : { width: `${uploadProgress.percent}%` }}
                      />
                    </div>
                  </div>
                )}
                {selectedFiles.length > 0 && (
                  <div className="file-selection">
                    <div className="file-selection-heading"><strong>Ready to upload <span className="heading-count">{selectedFiles.length}</span></strong><button className="text-button" disabled={operation === "upload"} onClick={() => setSelectedFiles([])}>Clear all</button></div>
                    <ul className="selected-file-list">
                      {selectedFiles.map((file, index) => (
                        <li key={`${file.name}:${file.size}:${index}`}>
                          <span className="file-type-mark">{file.name.split(".").pop()?.slice(0, 4).toUpperCase() || "FILE"}</span>
                          <span className="file-name"><strong>{file.name}</strong><small>{formatBytes(file.size)}</small></span>
                          <span className="badge badge-neutral">Waiting</span>
                          <button className="remove-file" aria-label={`Remove ${file.name}`} disabled={operation === "upload"} onClick={() => setSelectedFiles((current) => current.filter((_, fileIndex) => fileIndex !== index))}>×</button>
                        </li>
                      ))}
                    </ul>
                    <div className="upload-footer"><span className="muted-copy">Transfer progress is shown while files are sent; server registration continues afterward.</span><ActionButton loading={operation === "upload"} loadingLabel="Uploading documents…" onClick={() => void handleUpload()} disabled={!submissionId}>Upload documents</ActionButton></div>
                  </div>
                )}
              </section>}

              <section className="panel register-panel">
                <div className="panel-heading"><div><span className="eyebrow">ACTIVE SUBMISSION</span><h3>Registered documents</h3>{documentsLoading && documents.length > 0 && <span className="register-sync"><Spinner small /> Syncing latest status…</span>}</div><div className="register-toolbar">
                  <label className="inline-search"><span aria-hidden="true">⌕</span><input value={documentSearch} onChange={handleDocumentSearch} placeholder="Search name or code" /></label>
                  <select value={documentTypeFilter} onChange={(event) => setDocumentTypeFilter(event.target.value)} aria-label="Filter by document category"><option value="ALL">All categories</option>{documentCategories.map((category) => <option value={category.code} key={category.code}>{category.label}</option>)}</select>
                  <select value={documentStatusFilter} onChange={(event) => setDocumentStatusFilter(event.target.value)} aria-label="Filter by processing status"><option value="ALL">All statuses</option>{Array.from(new Set(documents.map((document) => document.status))).map((status) => <option value={status} key={status}>{humanize(status)}</option>)}</select>
                </div></div>
                {documentsLoading && documents.length === 0 ? (
                  <div className="table-skeleton" aria-label="Loading document register"><span /><span /><span /><span /></div>
                ) : filteredDocuments.length === 0 ? (
                  <EmptyState
                    title={documents.length ? "No documents match these filters" : "No documents in this submission"}
                    description={
                      documents.length
                        ? "Adjust the search or filters to see more results."
                        : submissionStatus
                          ? `No documents are registered for ${submissionStatus.submission_code} (${submissionStatus.submission_revision}). Upload files here or open a submission with a non-zero document count.`
                          : "No documents are registered for this submission. Upload files here or choose another submission from project management."
                    }
                    action={!documents.length && (
                      <button className="text-button" onClick={() => setActivePage("projects")}>
                        View project submissions <Icon name="chevron" />
                      </button>
                    )}
                  />
                ) : (
                  <div className="table-scroll">
                    <table className="data-table">
                      <thead><tr><th>Document</th><th>Category</th><th>Classification</th><th>Processing</th><th>Size</th><th>Uploaded</th><th>{isAdmin ? "Details" : "Actions"}</th></tr></thead>
                      <tbody>
                        {filteredDocuments.map((document) => (
                          <tr key={document.id} className={selectedDocumentId === document.id ? "row-selected" : ""}>
                            <td><button className="document-cell" onClick={() => { setSelectedDocumentId(document.id); setClassificationType(document.document_type); }}><span className="file-type-mark">{document.extension.replace(".", "").slice(0, 4).toUpperCase()}</span><span><strong>{document.filename}</strong><small>{document.document_code}{document.is_duplicate ? " · Duplicate detected" : ""}</small></span></button></td>
                            <td><span className="table-category">{documentCategories.find((category) => category.code === document.document_type)?.label ?? humanize(document.document_type)}</span></td>
                            <td>{document.classification_method === "MANUAL" ? <span className="badge badge-blue">Human updated</span> : <span className="muted-copy">{document.classification_confidence !== null ? `${Math.round(document.classification_confidence * 100)}% model confidence` : "Not reported"}</span>}</td>
                            <td><StatusBadge value={document.status} /></td>
                            <td className="nowrap">{formatBytes(document.file_size)}</td>
                            <td className="nowrap">{formatDate(document.uploaded_at)}</td>
                            <td>
                              {!isAdmin && <div className="document-actions">
                                <ActionButton
                                  loading={operation === `extract:${document.id}`}
                                  loadingLabel="Starting…"
                                  variant="quiet"
                                  disabled={operation !== null}
                                  onClick={() => void handleRunExtraction(document)}
                                >
                                  Run extraction
                                </ActionButton>
                                <ActionButton
                                  loading={operation === `delete-document:${document.id}`}
                                  loadingLabel="Deleting…"
                                  variant="danger"
                                  disabled={operation !== null}
                                  onClick={() => void handleDeleteDocument(document)}
                                >
                                  Delete
                                </ActionButton>
                              </div>}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                {selectedDocument && (
                  <div className="document-details">
                    <div className="details-heading"><div><span className="eyebrow">DOCUMENT DETAILS</span><h4>{selectedDocument.filename}</h4><small>{selectedDocument.document_code} · {selectedDocument.mime_type} · {formatBytes(selectedDocument.file_size)}</small></div><button className="icon-button" aria-label="Close document details" onClick={() => setSelectedDocumentId("")}>×</button></div>
                    {selectedDocument.is_duplicate && <div className="inline-warning"><strong>Duplicate detected</strong><span>{selectedDocument.duplicate_of_document_id ? `Matching document: ${selectedDocument.duplicate_of_document_id}` : "The backend marked this document as a duplicate."}</span></div>}
                    {!isAdmin && <div className="classification-form">
                      <label className="field"><span>Document category</span><select value={classificationType || selectedDocument.document_type} onChange={(event) => setClassificationType(event.target.value)} disabled={documentCategoriesLoading || documentCategories.length === 0}>{documentCategories.map((category) => <option value={category.code} key={category.code}>{category.label}</option>)}</select></label>
                      <span className="classification-note">Saving this value records a manual classification. Model confidence and reviewer rationale are not supplied by this endpoint.</span>
                      <ActionButton loading={operation === `classify:${selectedDocument.id}`} loadingLabel="Saving classification…" variant="secondary" onClick={() => void handleSaveClassification()}>Save classification</ActionButton>
                    </div>}
                  </div>
                )}
              </section>
            </section>
          )}

          {(activePage === "review" || activePage === "monitoring") && (
            <section className="page-section review-page">
              <div className="page-intro">
                <div><span className="eyebrow">{isAdmin ? "READ-ONLY WORKSPACE MONITOR" : "HUMAN REVIEW WORKFLOW"}</span><h2>{isAdmin ? "Reviewed DPR records" : "Review extracted DPR data"}</h2><p>{isAdmin ? "Monitor decisions across all DPRs. Administrators can inspect records and audit history but cannot make changes." : "Check extracted values against their source before they feed downstream DPR workflows."}</p></div>
                <div className="review-top-actions"><ActionButton loading={reviewLoading} loadingLabel="Refreshing…" variant="secondary" onClick={() => void loadPending()}>{isAdmin ? "Refresh records" : "Refresh queue"}</ActionButton></div>
              </div>
              {!isAdmin && <div className="review-guidance panel">
                <strong>How to review</strong>
                <span><b>1.</b> Select a record and compare it with the source evidence.</span>
                <span><b>2.</b> Correct it with a reason, or approve or reject it.</span>
                <span><b>3.</b> Approved facts and geometry can be published; approved text blocks are indexed. Review table-derived facts individually.</span>
              </div>}
              {!isAdmin && <div className="review-toolbar panel">
                <div className="review-filter"><span className="toolbar-label">Filter queue</span><select aria-label="Filter by record type" value={filterType} disabled={operation !== null} onChange={(event) => setFilterType(event.target.value as TargetType | "ALL")}><option value="FACT">Facts · recommended</option><option value="ALL">All record types</option><option value="TABLE">Tables</option><option value="TEXT_BLOCK">Text blocks</option><option value="GEOMETRY">Geometry</option></select><select aria-label="Submission scope" value={reviewScope} disabled={operation !== null} onChange={(event) => setReviewScope(event.target.value === "all" ? "all" : "current")}><option value="all">All my submissions</option><option value="current">Current submission</option></select><span className="queue-count">{reviewLoading ? "Loading…" : `${items.length} loaded${reviewHasMore ? " · more available" : ""}`}</span></div>
                <div className="batch-controls">
                  <label className="confidence-input">
                    <span>Minimum confidence</span>
                    <input
                      type="number"
                      step="0.05"
                      min="0"
                      max="1"
                      value={minConfidenceGate}
                      disabled={operation !== null}
                      onChange={(event) => setMinConfidenceGate(Number(event.target.value))}
                    />
                  </label>
                  <span className="bulk-review-hint">
                    Bulk selection is limited to facts in the current submission.
                  </span>
                  <ActionButton
                    loading={operation === "select-high-confidence"}
                    loadingLabel="Finding facts…"
                    variant="secondary"
                    disabled={
                      operation !== null ||
                      reviewLoading ||
                      filterType !== "FACT" ||
                      reviewScope !== "current" ||
                      !submissionId.trim()
                    }
                    onClick={() => void handleSelectHighConfidenceFacts()}
                  >
                    Select eligible facts
                  </ActionButton>
                  <ActionButton
                    loading={operation === "batch-approve"}
                    loadingLabel="Approving…"
                    variant="success"
                    disabled={!selectedReviewCount || reviewLoading || operation !== null}
                    onClick={() => void handleBatchApprove()}
                  >
                    Batch approve ({selectedReviewCount})
                  </ActionButton>
                </div>
              </div>}
              <div className="review-workspace">
                <aside className="review-queue panel">
                  <div className="review-queue-heading">
                    <strong>{isAdmin ? "Reviewed records" : "Pending records"}</strong>
                    {!isAdmin && items.length > 0 && (
                      <button
                        className="queue-select-all"
                        type="button"
                        disabled={reviewLoading || operation !== null}
                        onClick={() =>
                          bulkSelectionMode === "all" &&
                          bulkSelectedItems.length > 0 &&
                          bulkSelectedItems.every((item) => checkedKeys.has(itemKey(item)))
                            ? clearBulkSelection()
                            : void handleSelectAllPending()
                        }
                      >
                        {bulkSelectionMode === "all" &&
                        bulkSelectedItems.length > 0 &&
                        bulkSelectedItems.every((item) => checkedKeys.has(itemKey(item)))
                          ? "Clear selection"
                          : operation === "select-all-pending"
                            ? "Selecting…"
                            : "Select all"}
                      </button>
                    )}
                    <span>{items.length}{reviewHasMore ? "+" : ""}</span>
                  </div>
                  {reviewLoading ? <div className="skeleton-list"><span /><span /><span /><span /></div> : items.length === 0 ? (
                    <EmptyState
                      title={
                        isAdmin
                          ? "No reviewed records yet"
                          : filterType === "FACT"
                            ? "No pending facts in this view"
                            : "No pending review records"
                      }
                      description={
                        isAdmin
                          ? "Reviewed records from all submissions will appear here as reviewers complete decisions."
                          : reviewScope === "current" && submissionId.trim()
                          ? "Uploaded documents appear here only after extraction creates reviewable records. Run extraction from the document register, or switch to all your submissions."
                          : reviewScope === "current"
                            ? "No active submission is selected. Choose all your submissions or load one from the project workspace."
                            : filterType !== "ALL"
                              ? "Try All record types to inspect tables, text blocks, and geometry, or upload documents and run extraction from the document register."
                              : "No extracted records are awaiting review. Upload documents and run extraction from the document register to create review items."
                      }
                      action={
                        !isAdmin && (
                          <div className="review-empty-actions">
                            {filterType !== "ALL" && <button className="text-button" onClick={() => setFilterType("ALL")}>Show all record types <Icon name="chevron" /></button>}
                            <button className="text-button" onClick={() => setActivePage("documents")}>Open document register <Icon name="chevron" /></button>
                          </div>
                        )
                      }
                    />
                  ) : (
                    <div className="queue-list">
                      {reviewGroups.map((group) => (
                        <section className="queue-document-group" key={group.document_id}>
                          <div className="queue-document-heading">
                            <div><strong>{group.document_code}</strong><span>{group.filename}</span></div>
                            <small>{group.items.length} loaded</small>
                          </div>
                          {group.items.map((item) => {
                            const key = itemKey(item);
                            const preview = getReviewItemPreview(item.target_type, item.raw_payload);
                            return (
                              <article key={key} className={`queue-item${selectedKey === key ? " queue-item-active" : ""}`}>
                                {!isAdmin && (
                                  <label
                                    className="queue-check"
                                    aria-label={`Select ${humanize(item.target_type)} ${preview}`}
                                  >
                                    <input
                                      type="checkbox"
                                      checked={checkedKeys.has(key)}
                                      disabled={operation !== null}
                                      onChange={(event) => {
                                        setCheckedKeys((current) => {
                                          const next = new Set(current);
                                          if (event.target.checked) next.add(key);
                                          else next.delete(key);
                                          return next;
                                        });
                                        if (!event.target.checked) {
                                          setBulkSelectedItems((current) =>
                                            current.filter((selected) => itemKey(selected) !== key),
                                          );
                                        }
                                      }}
                                    />
                                  </label>
                                )}
                                <button className="queue-item-button" onClick={() => setSelectedKey(key)}>
                                  <span className="queue-item-top"><span>{humanize(item.target_type)}</span><strong className={item.confidence >= 0.85 ? "confidence-high" : "confidence-low"}>{Math.round(item.confidence * 100)}%</strong></span>
                                  <strong className="queue-item-preview">{preview}</strong>
                                  <small>{humanize(item.review_status)} · {getReviewEvidenceLocation(item.evidence)}</small>
                                </button>
                              </article>
                            );
                          })}
                        </section>
                      ))}
                      {reviewHasMore && <ActionButton loading={reviewLoadingMore} loadingLabel="Loading more…" variant="quiet" disabled={operation !== null} onClick={() => void loadMorePending()}>Load 50 more records</ActionButton>}
                    </div>
                  )}
                </aside>
                <section className="evidence-panel panel">
                  {!selectedItem ? <EmptyState title="Select a record" description={isAdmin ? "Choose a reviewed record to inspect its source evidence and audit history." : "Choose a pending record to inspect its extracted value and supporting source."} /> : detailLoading ? <div className="detail-loading"><Spinner /><strong>Loading source evidence…</strong><span>Retrieving the selected review record.</span></div> : detail ? (
                    <>
                      <div className="panel-heading evidence-heading"><div><span className="eyebrow">SOURCE EVIDENCE</span><h3>{detail.filename}</h3><p>{detail.evidence?.page_number ? `Page ${detail.evidence.page_number}` : "Page not provided"}{detail.evidence?.sheet_name ? ` · ${detail.evidence.sheet_name}` : ""}{detail.evidence?.cell_ref ? ` · Cell ${detail.evidence.cell_ref}` : ""}</p></div><StatusBadge value={detail.review_status} /></div>
                      {sourceImagePath ? (
                        <div className="source-image-wrap">
                          {sourcePageUrl ? (
                            <img src={sourcePageUrl} alt={`Source page ${detail.evidence?.page_number} from ${detail.filename}`} />
                          ) : sourcePageError ? (
                            <div className="source-page-error" role="alert">{sourcePageError}</div>
                          ) : (
                            <div className="source-page-loading"><Spinner /><span>Loading source page…</span></div>
                          )}
                        </div>
                      ) : (
                        <pre className="evidence-text">{detail.evidence?.raw_text || JSON.stringify(detail.raw_payload, null, 2)}</pre>
                      )}
                      <div className="evidence-meta"><span>Extraction method <strong>{humanize(detail.extraction_method)}</strong></span><span>Source confidence <strong>{Math.round(detail.confidence * 100)}%</strong></span></div>
                    </>
                  ) : <EmptyState title="Evidence unavailable" description="The selected record could not be loaded." />}
                </section>
                <section className="correction-panel panel">
                  {!detail ? <EmptyState title={isAdmin ? "Record details" : "Review details"} description={isAdmin ? "Select a record to inspect the extracted value and its review audit history." : "Select a record to compare its extracted value with the source, make a correction, approve, reject, or flag it for re-extraction."} /> : (
                    <>
                      <div className="panel-heading"><div><span className="eyebrow">{isAdmin ? "READ-ONLY RECORD" : "REVIEW DECISION"}</span><h3>Extracted record</h3></div></div>
                      <pre className="payload-preview">{JSON.stringify(detail.raw_payload, null, 2)}</pre>
                      {!isAdmin && <div className="form-stack correction-form">
                        <label className="field"><span>Corrected value</span>{detail.target_type === "FACT" ? <input value={editValue} onChange={(event) => setEditValue(event.target.value)} placeholder="Numeric value" /> : <textarea rows={detail.target_type === "TEXT_BLOCK" ? 4 : 7} value={editValue} onChange={(event) => setEditValue(event.target.value)} spellCheck={detail.target_type === "TEXT_BLOCK"} />}</label>
                        {detail.target_type === "FACT" && <label className="field"><span>Unit</span><input value={editUnit} onChange={(event) => setEditUnit(event.target.value)} placeholder="e.g. mm" /></label>}
                        <label className="field"><span>Reviewer rationale <b>*</b></span><textarea rows={2} value={editReason} onChange={(event) => setEditReason(event.target.value)} placeholder="Explain the correction or decision" /></label>
                        <ActionButton loading={operation === "save-correction"} loadingLabel="Saving correction…" variant="secondary" onClick={() => void handleSaveCorrection()}>Save correction</ActionButton>
                      </div>}
                      {!isAdmin && <div className="decision-actions">
                        <ActionButton loading={operation === "review:approve"} loadingLabel="Approving…" variant="success" onClick={() => void handleReviewAction("approve")}>Approve</ActionButton>
                        <ActionButton loading={operation === "review:reject"} loadingLabel="Rejecting…" variant="danger" onClick={() => void handleReviewAction("reject")}>Reject</ActionButton>
                        <ActionButton loading={operation === "review:reextract"} loadingLabel="Flagging…" variant="quiet" onClick={() => void handleReviewAction("reextract")}>Flag for re-extraction</ActionButton>
                      </div>}
                      <div className="history-block"><h4>Decision history <span>{detail.history.length}</span></h4>{detail.history.length === 0 ? <p>No review decisions recorded yet.</p> : detail.history.map((entry) => <div className="history-item" key={entry.id}><strong>{humanize(entry.decision)}</strong><span>{entry.reviewer_id} · {formatDate(entry.created_at)}</span>{entry.reason && <small>{entry.reason}</small>}</div>)}</div>
                    </>
                  )}
                </section>
              </div>
            </section>
          )}

          {activePage === "verification" && (
            <section className="page-section">
              <div className="page-intro">
                <div>
                  <span className="eyebrow">ENGINEERING DECISION SUPPORT</span>
                  <h2>DPR verification</h2>
                  <p>Rule-based pilot checks over registered documents and published engineering data. Results stay the same until the submission data changes.</p>
                </div>
                <ActionButton
                  loading={operation === "verification"}
                  loadingLabel="Running verification…"
                  onClick={() => void handleRunVerification()}
                  disabled={!submissionId}
                >
                  Run verification
                </ActionButton>
              </div>

              {!submissionId && (
                <div className="inline-warning">
                  <strong>Submission required</strong>
                  <span>Load or create a submission before running verification.</span>
                  <button className="text-button" onClick={() => setActivePage("projects")}>
                    Manage submissions <Icon name="chevron" />
                  </button>
                </div>
              )}

              {submissionId && submissionStatus && submissionStatus.status !== "PUBLISHED" && (
                <div className="inline-warning verification-publish-banner">
                  <strong>Publish recommended</strong>
                  <span>
                    Submission status is {humanize(submissionStatus.status)}. Completeness/quality checks still run, but pavement, BOQ, and cross-document checks need Stage 2 publish.
                  </span>
                  <button className="text-button" onClick={() => setActivePage("publishing")}>
                    Go to publish <Icon name="chevron" />
                  </button>
                </div>
              )}

              {verificationSummary && (
                <div className={`verification-scorecard panel outcome-${verificationSummary.outcome.toLowerCase()}`}>
                  <div className="verification-scorecard-main">
                    <span className="eyebrow">LATEST OUTCOME</span>
                    <strong>{outcomeLabel(verificationSummary.outcome)}</strong>
                    <p>
                      {verificationSummary.total_findings} checks · {verificationSummary.action_required_count} need attention
                      {verificationSummary.run_at ? ` · ran ${new Date(verificationSummary.run_at).toLocaleString()}` : ""}
                    </p>
                    <small>{verificationSummary.pilot_note}</small>
                  </div>
                  <div className="verification-coverage">
                    <div><span>Documents</span><strong>{verificationSummary.coverage.documents}</strong></div>
                    <div><span>Pavement</span><strong>{verificationSummary.coverage.pavement_records}</strong></div>
                    <div><span>Chainage</span><strong>{verificationSummary.coverage.chainage_sections}</strong></div>
                    <div><span>BOQ items</span><strong>{verificationSummary.coverage.boq_items}</strong></div>
                  </div>
                  <div className="verification-status-pills">
                    {(["FAIL", "REVIEW", "NOT PROVIDED", "NOT VERIFIABLE", "PASS"] as const).map((status) => {
                      const count = verificationSummary.by_status[status] ?? 0;
                      if (!count) return null;
                      return (
                        <button
                          key={status}
                          type="button"
                          className={`verification-status-pill tone-${verificationStatusTone(status)} ${verificationFilter === status ? "active" : ""}`}
                          onClick={() => setVerificationFilter(status)}
                        >
                          <StatusBadge value={status} />
                          <strong>{count}</strong>
                        </button>
                      );
                    })}
                    <button
                      type="button"
                      className={`verification-status-pill tone-neutral ${verificationFilter === "ALL" ? "active" : ""}`}
                      onClick={() => setVerificationFilter("ALL")}
                    >
                      <span>All</span>
                      <strong>{verificationSummary.total_findings}</strong>
                    </button>
                    <button
                      type="button"
                      className={`verification-status-pill tone-fail ${verificationFilter === "ACTION" ? "active" : ""}`}
                      onClick={() => setVerificationFilter("ACTION")}
                    >
                      <span>Needs action</span>
                      <strong>{verificationSummary.action_required_count}</strong>
                    </button>
                  </div>
                </div>
              )}

              {findings.length === 0 ? (
                <section className="panel">
                  <EmptyState
                    title={verificationSummary ? "No findings returned" : "No verification results yet"}
                    description={
                      verificationSummary
                        ? "The latest run returned no findings."
                        : "Run verification after upload → extract → approve → publish. Findings are sorted with failures first."
                    }
                  />
                </section>
              ) : (
                <div className="findings-list">
                  {filteredFindings.length === 0 && (
                    <section className="panel">
                      <EmptyState
                        title="No findings in this filter"
                        description="Choose All or another status pill to see more checks."
                        action={
                          <button className="button button-secondary" onClick={() => setVerificationFilter("ALL")}>
                            Show all checks
                          </button>
                        }
                      />
                    </section>
                  )}
                  {filteredFindings.map((finding) => {
                    const tone = verificationStatusTone(finding.status);
                    const expanded = expandedFindingIds.includes(finding.id);
                    return (
                      <article className={`finding-card panel finding-tone-${tone}`} key={finding.id}>
                        <div className="finding-heading">
                          <div>
                            <span className="eyebrow">{finding.check_id} · {finding.method}</span>
                            <h3>{finding.check_name}</h3>
                          </div>
                          <div className="finding-badges">
                            <StatusBadge value={finding.severity} />
                            <StatusBadge value={finding.status} />
                          </div>
                        </div>
                        <p className="finding-observation">{finding.observation}</p>
                        <div className="comparison-grid">
                          <div className={`comparison-observed tone-${tone}`}>
                            <span>Observed</span>
                            <strong>{finding.observed_value || "Not provided"}</strong>
                          </div>
                          <div>
                            <span>Expected</span>
                            <strong>{finding.expected_value || "Not provided"}</strong>
                          </div>
                        </div>
                        {finding.expected_requirement && (
                          <div className="requirement-note">
                            <strong>Requirement</strong>
                            <p>{finding.expected_requirement}</p>
                          </div>
                        )}
                        <div className="finding-action-strip">
                          <div>
                            <strong>Recommended action</strong>
                            <p>{finding.recommended_action}</p>
                          </div>
                          <span>
                            {finding.requires_engineer_review ? "Engineer review required" : "No engineer review flagged"}
                            {" · "}
                            {Math.round(finding.confidence * 100)}% confidence
                          </span>
                        </div>
                        {(finding.assumptions.length > 0 || finding.limitations.length > 0 || finding.evidences.length > 0) && (
                          <div className="finding-details">
                            <button
                              type="button"
                              className="text-button finding-details-toggle"
                              onClick={() => toggleFindingExpanded(finding.id)}
                            >
                              {expanded ? "Hide details" : "Show assumptions, limitations & evidence"}
                              <Icon name="chevron" />
                            </button>
                            {expanded && (
                              <div className="finding-details-body">
                                {finding.assumptions.length > 0 && (
                                  <div className="finding-meta-block">
                                    <strong>Assumptions</strong>
                                    <ul>{finding.assumptions.map((item) => <li key={item}>{item}</li>)}</ul>
                                  </div>
                                )}
                                {finding.limitations.length > 0 && (
                                  <div className="finding-meta-block">
                                    <strong>Limitations</strong>
                                    <ul>{finding.limitations.map((item) => <li key={item}>{item}</li>)}</ul>
                                  </div>
                                )}
                                {finding.evidences.length > 0 && (
                                  <div className="finding-evidence">
                                    <strong>Supporting evidence</strong>
                                    {finding.evidences.map((evidence, index) => (
                                      <blockquote key={`${evidence.file_name}-${index}`}>
                                        <p>“{evidence.quote_or_data}”</p>
                                        <cite>
                                          {evidence.file_name}
                                          {evidence.page ? ` · Page ${evidence.page}` : ""}
                                          {evidence.section_or_drawing ? ` · ${evidence.section_or_drawing}` : ""}
                                        </cite>
                                      </blockquote>
                                    ))}
                                  </div>
                                )}
                              </div>
                            )}
                          </div>
                        )}
                      </article>
                    );
                  })}
                </div>
              )}

              {markdownReport && (
                <section className="panel report-panel">
                  <div className="panel-heading">
                    <div>
                      <span className="eyebrow">GENERATED REPORT</span>
                      <h3>Verification report</h3>
                    </div>
                    <button
                      className="button button-secondary"
                      onClick={() => {
                        const blob = new Blob([markdownReport], { type: "text/markdown;charset=utf-8" });
                        const url = URL.createObjectURL(blob);
                        const anchor = document.createElement("a");
                        anchor.href = url;
                        anchor.download = "dpr-verification-report.md";
                        anchor.click();
                        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
                        setMessage({ kind: "success", text: "Verification report download started." });
                      }}
                    >
                      Download Markdown
                    </button>
                  </div>
                  <pre className="markdown-report">{markdownReport}</pre>
                </section>
              )}
              <p className="disclaimer">Verification results are decision support for qualified reviewers and do not constitute an official engineering approval.</p>
            </section>
          )}

          {activePage === "publishing" && (
            <section className="page-section">
              <div className="page-intro"><div><span className="eyebrow">STAGE 2 WORKFLOW</span><h2>Publish & index</h2><p>Publish approved records and index eligible submission content using the available backend actions.</p></div></div>
              {!submissionId && <div className="inline-warning"><strong>Submission required</strong><span>Create or load a submission before continuing.</span><button className="text-button" onClick={() => setActivePage("projects")}>Manage submissions <Icon name="chevron" /></button></div>}
              <div className="publishing-grid">
                <section className="panel publish-action-card"><span className="large-action-icon"><Icon name="publish" /></span><span className="eyebrow">STAGE 2</span><h3>Publish approved records</h3><p>Send the submission’s approved records through the backend publication workflow. The returned summary will appear here.</p><ActionButton loading={operation === "publish"} loadingLabel="Publishing records…" variant="success" onClick={() => void handlePublish()} disabled={!submissionId}>Publish submission</ActionButton>{publishSummary && <div className="result-block"><strong>Publication response</strong><pre>{JSON.stringify(publishSummary, null, 2)}</pre></div>}</section>
                <section className="panel publish-action-card"><span className="large-action-icon blue"><Icon name="document" /></span><span className="eyebrow">KNOWLEDGE INDEX</span><h3>Generate selective embeddings</h3><p>Index eligible content for retrieval. The backend determines which content is included and reports the result.</p><ActionButton loading={operation === "index-embeddings"} loadingLabel="Indexing content…" onClick={() => void handleIndexEmbeddings()} disabled={!submissionId}>Generate embeddings</ActionButton>{embedSummary && <div className="result-block"><strong>Indexing response</strong><pre>{JSON.stringify(embedSummary, null, 2)}</pre></div>}</section>
              </div>
              <div className="workflow-note"><div className="workflow-note-icon"><Icon name="review" /></div><div><strong>Publication follows human review</strong><p>Only proceed when the intended submission records have been reviewed. The UI displays the backend response and does not infer approval or publication status.</p></div></div>
            </section>
          )}
        </main>
      </div>
    </div>
  );
}
