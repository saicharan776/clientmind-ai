import test from "node:test";
import assert from "node:assert/strict";

import {
  MAX_DOCUMENT_BYTES,
  MAX_DOCUMENT_CHARS,
  findDuplicateDocument,
  validateAndParseDocumentFile,
} from "@/lib/documents";
import { INITIAL_DOCUMENTS } from "@/data/mockData";

function makeFakeFile(name: string, content: string, sizeOverride?: number) {
  return {
    name,
    size: sizeOverride ?? Buffer.byteLength(content, "utf8"),
    async text() {
      return content;
    },
  };
}

test("validates and parses valid TXT upload", async () => {
  const file = makeFakeFile("meeting_notes.txt", "Budget confirmed at ₹30,000.");
  const res = await validateAndParseDocumentFile(file, "cli-aarav-1", INITIAL_DOCUMENTS);
  assert.equal(res.ok, true);
  if (res.ok) {
    assert.equal(res.data.fileType, "txt");
    assert.equal(res.data.extractedText, "Budget confirmed at ₹30,000.");
  }
});

test("queues PDF and DOCX with empty manual preview text", async () => {
  const pdf = makeFakeFile("scope_v3.pdf", "%PDF-1.4 binary", 2048);
  const docx = makeFakeFile("scope_v3.docx", "PK binary", 4096);

  const resPdf = await validateAndParseDocumentFile(pdf, "cli-aarav-1", INITIAL_DOCUMENTS);
  const resDocx = await validateAndParseDocumentFile(docx, "cli-aarav-1", INITIAL_DOCUMENTS);

  assert.equal(resPdf.ok, true);
  assert.equal(resDocx.ok, true);
  if (resPdf.ok) assert.equal(resPdf.data.extractedText, "");
  if (resDocx.ok) assert.equal(resDocx.data.extractedText, "");
});

test("rejects invalid extensions, oversized files, empty text, excessive length, and null bytes", async () => {
  const badExt = await validateAndParseDocumentFile(
    makeFakeFile("malware.exe", "abc", 10),
    "cli-aarav-1",
    []
  );
  assert.equal(badExt.ok, false);

  const noExt = await validateAndParseDocumentFile(
    makeFakeFile("README", "abc", 10),
    "cli-aarav-1",
    []
  );
  assert.equal(noExt.ok, false);

  const emptyFile = await validateAndParseDocumentFile(
    makeFakeFile("empty.txt", "", 0),
    "cli-aarav-1",
    []
  );
  assert.equal(emptyFile.ok, false);

  const oversized = await validateAndParseDocumentFile(
    makeFakeFile("huge.pdf", "x", MAX_DOCUMENT_BYTES + 1),
    "cli-aarav-1",
    []
  );
  assert.equal(oversized.ok, false);

  const tooLongTxt = await validateAndParseDocumentFile(
    makeFakeFile("long.txt", "a".repeat(MAX_DOCUMENT_CHARS + 1)),
    "cli-aarav-1",
    []
  );
  assert.equal(tooLongTxt.ok, false);

  const nullByteTxt = await validateAndParseDocumentFile(
    makeFakeFile("bad.txt", "hello\0world"),
    "cli-aarav-1",
    []
  );
  assert.equal(nullByteTxt.ok, false);
});

test("blocks duplicate TXT and PDF uploads for the same client while allowing different client or revised content", async () => {
  const existing = [
    {
      clientId: "cli-aarav-1",
      fileName: "brief.txt",
      fileSizeLabel: "1 KB",
      extractedText: "Original scope text",
      extractionStatus: "extracted" as const,
    },
    {
      clientId: "cli-aarav-1",
      fileName: "contract.pdf",
      fileSizeLabel: "2 KB",
      extractedText: "",
      extractionStatus: "extracted" as const,
    },
  ];

  // Duplicate TXT (case-insensitive filename + identical content)
  const dupTxt = await validateAndParseDocumentFile(
    makeFakeFile("BRIEF.txt", "Original scope text"),
    "cli-aarav-1",
    existing
  );
  assert.equal(dupTxt.ok, false);
  if (!dupTxt.ok) assert.equal(dupTxt.isDuplicate, true);

  // Duplicate PDF (same filename + size)
  const dupPdf = await validateAndParseDocumentFile(
    makeFakeFile("contract.pdf", "pdf", 2048),
    "cli-aarav-1",
    existing
  );
  assert.equal(dupPdf.ok, false);
  if (!dupPdf.ok) assert.equal(dupPdf.isDuplicate, true);

  // Same filename with updated content for same client -> allowed
  const revisedTxt = await validateAndParseDocumentFile(
    makeFakeFile("brief.txt", "Revised scope text v2"),
    "cli-aarav-1",
    existing
  );
  assert.equal(revisedTxt.ok, true);

  // Same file for a different client -> allowed
  const otherClient = findDuplicateDocument(
    existing,
    "cli-priya-2",
    "brief.txt",
    "1 KB",
    "Original scope text"
  );
  assert.equal(otherClient, undefined);
});
