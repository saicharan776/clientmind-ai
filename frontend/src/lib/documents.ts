import type { DocumentRecord } from "@/types/domain";

export const MAX_DOCUMENT_BYTES = 5_000_000;
export const MAX_DOCUMENT_CHARS = 12_000;
export const ALLOWED_DOCUMENT_EXTENSIONS = ["pdf", "docx", "txt"] as const;

export type AllowedDocumentExtension = (typeof ALLOWED_DOCUMENT_EXTENSIONS)[number];

export interface ParsedDocumentUpload {
  clientId: string;
  fileName: string;
  fileType: AllowedDocumentExtension;
  fileSizeLabel: string;
  extractedText: string;
}

export type DocumentValidationResult =
  | { ok: true; data: ParsedDocumentUpload }
  | { ok: false; error: string; isDuplicate?: boolean };

export function formatFileSizeLabel(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const kb = Math.ceil(bytes / 1024);
  return kb >= 1024 ? `${(bytes / (1024 * 1024)).toFixed(1)} MB` : `${kb} KB`;
}

export function findDuplicateDocument(
  existingDocs: Pick<
    DocumentRecord,
    "clientId" | "fileName" | "fileSizeLabel" | "extractedText" | "extractionStatus"
  >[],
  clientId: string,
  fileName: string,
  fileSizeLabel: string,
  extractedText: string
): DocumentRecord | Pick<DocumentRecord, "clientId" | "fileName" | "fileSizeLabel" | "extractedText" | "extractionStatus"> | undefined {
  const normalizedName = fileName.trim().toLowerCase();
  const normalizedText = extractedText.trim();

  return existingDocs.find((doc) => {
    if (doc.clientId !== clientId) return false;
    if (doc.fileName.trim().toLowerCase() !== normalizedName) return false;

    // For TXT or sample briefs where text exists, match identical content or identical size label
    if (normalizedText && doc.extractedText.trim()) {
      return doc.extractedText.trim() === normalizedText;
    }
    return doc.fileSizeLabel === fileSizeLabel;
  });
}

export async function validateAndParseDocumentFile(
  file: Pick<File, "name" | "size" | "text"> | undefined,
  clientId: string,
  existingDocs: Pick<
    DocumentRecord,
    "clientId" | "fileName" | "fileSizeLabel" | "extractedText" | "extractionStatus"
  >[]
): Promise<DocumentValidationResult> {
  if (!file || !clientId) {
    return { ok: false, error: "Select a client and file to upload." };
  }

  const trimmedName = file.name.trim();
  const dotIdx = trimmedName.lastIndexOf(".");
  if (dotIdx <= 0) {
    return { ok: false, error: "Choose a PDF, DOCX or TXT file." };
  }

  const ext = trimmedName.slice(dotIdx + 1).toLowerCase();
  if (ext !== "txt" && ext !== "pdf" && ext !== "docx") {
    return { ok: false, error: "Choose a PDF, DOCX or TXT file." };
  }

  if (!file.size || file.size > MAX_DOCUMENT_BYTES) {
    return { ok: false, error: "Choose a non-empty file up to 5 MB." };
  }

  const fileSizeLabel = formatFileSizeLabel(file.size);

  let extractedText = "";
  if (ext === "txt") {
    try {
      extractedText = (await file.text()).trim();
    } catch {
      return { ok: false, error: "Unable to read this file. Try a plain text copy." };
    }
    if (
      !extractedText ||
      extractedText.length > MAX_DOCUMENT_CHARS ||
      extractedText.includes("\0")
    ) {
      return {
        ok: false,
        error: `Use plain text with 1 to ${MAX_DOCUMENT_CHARS.toLocaleString("en-US")} characters.`,
      };
    }
  }

  const duplicate = findDuplicateDocument(
    existingDocs,
    clientId,
    trimmedName,
    fileSizeLabel,
    extractedText
  );
  if (duplicate) {
    return {
      ok: false,
      isDuplicate: true,
      error: `Duplicate document blocked: "${trimmedName}" is already queued or verified for this client.`,
    };
  }

  return {
    ok: true,
    data: {
      clientId,
      fileName: trimmedName,
      fileType: ext,
      fileSizeLabel,
      extractedText,
    },
  };
}
