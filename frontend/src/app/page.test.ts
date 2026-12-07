// Runtime validation coverage for the DPR review workspace's initial experience.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import NhaidprWorkspace from "./workspace-client";
import LoginPage from "./login/page";
import {
  getDocumentLoadNotice,
  getReviewEvidenceLocation,
  getHighConfidenceFacts,
  getReviewItemPreview,
  groupReviewItemsByDocument,
  mergeUploadedDocuments,
} from "./document-utils";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

describe("NHAI DPR review workspace", () => {
  it("offers reviewer and administrator sign-in options", () => {
    const markup = renderToStaticMarkup(createElement(LoginPage));

    expect(markup).toContain("DPR Reviewer");
    expect(markup).toContain("Administrator");
    expect(markup).toContain("Choose your account type");
    expect(markup).toContain("Create account");
  });

  it("renders the overview shell and explains when no submission is loaded", () => {
    const markup = renderToStaticMarkup(
      createElement(NhaidprWorkspace, { initialPage: "overview" }),
    );

    expect(markup).toContain("DPR review at a glance");
    expect(markup).toContain("Document register");
    expect(markup).toContain("No submission loaded");
    expect(markup).toContain("Human oversight remains central");
  });

  it("merges upload-confirmed documents without keeping rows from another submission", () => {
    const merged = mergeUploadedDocuments(
      [
        { id: "existing", submission_id: "submission-a", filename: "existing.pdf" },
        { id: "other", submission_id: "submission-b", filename: "other.pdf" },
      ],
      "submission-a",
      [{ id: "uploaded", submission_id: "submission-a", filename: "uploaded.pdf" }],
    );

    expect(merged.map((document) => document.id)).toEqual(["existing", "uploaded"]);
  });

  it("explains that an empty submission has no registered documents", () => {
    expect(getDocumentLoadNotice(0, "SUB_0002", "R2")).toEqual({
      kind: "info",
      text: "No documents are registered for SUB_0002 (R2). Choose a submission with documents or upload files to this one.",
    });
  });

  it("distinguishes facts and source locations within the same document", () => {
    expect(
      getReviewItemPreview("FACT", { parameter_name: "Thickness", raw_value: "40 mm" }),
    ).toBe("Thickness: 40 mm");
    expect(
      getReviewEvidenceLocation({
        page_number: 4,
        sheet_name: null,
        table_number: 2,
        row_index: 3,
        cell_ref: "B4",
      }),
    ).toBe("Page 4 · Table 2 · Cell B4");
  });

  it("groups review records by document without dropping records or changing their order", () => {
    const items = [
      { item_id: "fact-1", document_id: "doc-a", document_code: "DOC_001", filename: "a.pdf" },
      { item_id: "fact-2", document_id: "doc-b", document_code: "DOC_002", filename: "b.pdf" },
      { item_id: "fact-3", document_id: "doc-a", document_code: "DOC_001", filename: "a.pdf" },
    ];

    const groups = groupReviewItemsByDocument(items);

    expect(groups.map((group) => [group.document_code, group.items.length])).toEqual([
      ["DOC_001", 2],
      ["DOC_002", 1],
    ]);
    expect(groups[0].items.map((item) => item.item_id)).toEqual(["fact-1", "fact-3"]);
    expect(
      groups.flatMap((group) => group.items.map((item) => item.item_id)).sort(),
    ).toEqual(items.map((item) => item.item_id).sort());
  });

  it("selects only facts that meet the configured bulk-approval confidence gate", () => {
    const items = [
      { item_id: "eligible", target_type: "FACT", confidence: 0.85 },
      { item_id: "below-gate", target_type: "FACT", confidence: 0.84 },
      { item_id: "table", target_type: "TABLE", confidence: 0.99 },
    ];

    expect(getHighConfidenceFacts(items, 0.85).map((item) => item.item_id)).toEqual([
      "eligible",
    ]);
  });
});
