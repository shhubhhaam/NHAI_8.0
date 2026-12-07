export function mergeUploadedDocuments<T extends { id: string; submission_id: string }>(
  existing: T[],
  submissionId: string,
  uploaded: T[],
): T[] {
  const merged = new Map(
    existing
      .filter((document) => document.submission_id === submissionId)
      .map((document) => [document.id, document]),
  );
  uploaded.forEach((document) => merged.set(document.id, document));
  return Array.from(merged.values());
}

export function getDocumentLoadNotice(
  count: number,
  submissionCode: string,
  revision: string,
): { kind: "info" | "success"; text: string } {
  if (count === 0) {
    return {
      kind: "info",
      text: `No documents are registered for ${submissionCode} (${revision}). Choose a submission with documents or upload files to this one.`,
    };
  }

  return {
    kind: "success",
    text: `Loaded ${count} document${count === 1 ? "" : "s"} for ${submissionCode} (${revision}).`,
  };
}

export function getReviewItemPreview(
  targetType: string,
  payload: Record<string, unknown>,
): string {
  if (targetType === "FACT") {
    const name = typeof payload.parameter_name === "string" ? payload.parameter_name : "Fact";
    const value = typeof payload.raw_value === "string" ? payload.raw_value : "No value";
    return `${name}: ${value}`;
  }
  if (targetType === "TABLE") {
    const number = typeof payload.table_number === "number" ? payload.table_number : null;
    const rows = typeof payload.row_count === "number" ? payload.row_count : null;
    return `Table${number === null ? "" : ` ${number}`}${rows === null ? "" : ` · ${rows} rows`}`;
  }
  if (targetType === "TEXT_BLOCK") {
    const text = typeof payload.text === "string" ? payload.text.replace(/\s+/g, " ").trim() : "";
    return text ? `${text.slice(0, 100)}${text.length > 100 ? "…" : ""}` : "Text block";
  }
  if (targetType === "GEOMETRY") {
    return typeof payload.feature_name === "string" && payload.feature_name
      ? payload.feature_name
      : typeof payload.geometry_type === "string"
        ? payload.geometry_type
        : "Geometry";
  }
  return "Extracted record";
}

export interface ReviewQueueItem {
  document_id: string;
  document_code: string;
  filename: string;
}

export interface ReviewDocumentGroup<T extends ReviewQueueItem> {
  document_id: string;
  document_code: string;
  filename: string;
  items: T[];
}

export function groupReviewItemsByDocument<T extends ReviewQueueItem>(
  items: readonly T[],
): ReviewDocumentGroup<T>[] {
  const groups = new Map<string, ReviewDocumentGroup<T>>();
  for (const item of items) {
    let group = groups.get(item.document_id);
    if (!group) {
      group = {
        document_id: item.document_id,
        document_code: item.document_code,
        filename: item.filename,
        items: [],
      };
      groups.set(item.document_id, group);
    }
    group.items.push(item);
  }
  return Array.from(groups.values());
}

export function getHighConfidenceFacts<T extends { target_type: string; confidence: number }>(
  items: readonly T[],
  minimumConfidence: number,
): T[] {
  return items.filter(
    (item) => item.target_type === "FACT" && item.confidence >= minimumConfidence,
  );
}

export function getReviewEvidenceLocation(evidence: {
  page_number: number | null;
  sheet_name: string | null;
  table_number: number | null;
  row_index: number | null;
  cell_ref: string | null;
} | null): string {
  if (!evidence) return "Source location unavailable";
  const parts: string[] = [];
  if (evidence.page_number !== null) parts.push(`Page ${evidence.page_number}`);
  if (evidence.sheet_name) parts.push(evidence.sheet_name);
  if (evidence.table_number !== null) parts.push(`Table ${evidence.table_number}`);
  if (evidence.cell_ref) parts.push(`Cell ${evidence.cell_ref}`);
  else if (evidence.row_index !== null) parts.push(`Row ${evidence.row_index}`);
  return parts.length ? parts.join(" · ") : "Source location not reported";
}
