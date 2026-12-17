"use client";

import React, { useState } from "react";
import {
  CheckCircle2,
  FileCheck2,
  FileText,
  ShieldCheck,
  Sparkles,
  UploadCloud,
} from "lucide-react";
import { useClientMind } from "@/hooks/useClientMindStore";
import { Badge } from "@/components/ui/Badge";
import { validateAndParseDocumentFile } from "@/lib/documents";

export function DocumentsView() {
  const { pushToast, visibleClients, visibleDocuments, uploadDocument, approveDocument } =
    useClientMind();

  const [selectedClientId, setSelectedClientId] = useState(
    visibleClients[0]?.id ?? ""
  );
  const [editedTextByDoc, setEditedTextByDoc] = useState<Record<string, string>>({});
  const [verifiedCheckByDoc, setVerifiedCheckByDoc] = useState<Record<string, boolean>>({});
  const [shareCheckByDoc, setShareCheckByDoc] = useState<Record<string, boolean>>({});
  const [isDragging, setIsDragging] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const activeClientId = visibleClients.some((c) => c.id === selectedClientId)
    ? selectedClientId
    : visibleClients[0]?.id ?? "";

  async function queueFile(file?: File) {
    if (!file || !activeClientId) return;
    setUploadError(null);
    const result = await validateAndParseDocumentFile(file, activeClientId, visibleDocuments);
    if (!result.ok) {
      setUploadError(result.error);
      pushToast(result.error, "amber");
      return;
    }
    uploadDocument(result.data);
  }

  function handleLoadSample() {
    if (!activeClientId) return;
    const client = visibleClients.find((c) => c.id === activeClientId);
    uploadDocument({
      clientId: activeClientId,
      fileName: `${(client?.companyName ?? "Client").replace(/\s+/g, "_")}_Requirements_v2.pdf`,
      fileType: "pdf",
      fileSizeLabel: "920 KB",
      extractedText: `Scope Addendum for ${client?.name ?? "Client"}:\n- Maintain approved budget guardrail (${client?.budgetDisplay ?? "₹25,000"}).\n- Deliver responsive mobile dashboard + onboarding checklist.\n- Promise: Weekly status summary every Tuesday morning.`,
    });
  }

  const pendingDocs = visibleDocuments.filter((d) => d.extractionStatus !== "verified");
  const verifiedDocs = visibleDocuments.filter((d) => d.extractionStatus === "verified");

  return (
    <div className="animate-fade-in space-y-6">
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Document Intelligence &amp; Verification
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Review local text before saving it to memory. Use sample data only.
          </p>
        </div>
        <button
          type="button"
          disabled={!activeClientId} onClick={handleLoadSample}
          className="inline-flex items-center gap-2 rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-2 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
        >
          <Sparkles className="h-3.5 w-3.5" />
          Load Sample Brief
        </button>
      </header>

      {/* Upload Box */}
      <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
        <div className="grid gap-6 lg:grid-cols-3 lg:items-center">
          <div className="space-y-3">
            <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500">
              Target Client Workspace
            </label>
            <select
              aria-label="Target client workspace" value={activeClientId}
              onChange={(e) => setSelectedClientId(e.target.value)}
              className="w-full rounded-xl border border-slate-200 px-3 py-2.5 text-sm font-medium"
            >
              {visibleClients.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} — {c.companyName}
                </option>
              ))}
            </select>
            <p className="text-xs text-slate-500">
              Supported: <span className="font-semibold">.pdf, .docx, .txt</span> (max 5 MB).
              TXT up to 12,000 characters. Original files are not stored.
            </p>
          </div>

          <label
            onDragOver={(e) => {
              e.preventDefault();
              setIsDragging(true);
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setIsDragging(false);
              void queueFile(e.dataTransfer.files[0]);
            }}
            className={`focus-within:ring-2 flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed p-8 text-center transition-colors lg:col-span-2 ${
              isDragging
                ? "border-indigo-500 bg-indigo-100/70"
                : "border-indigo-200 bg-indigo-50/40 hover:border-indigo-400 hover:bg-indigo-50"
            }`}
          >
            <UploadCloud className="h-8 w-8 text-indigo-600" />
            <p className="mt-2 text-sm font-semibold text-slate-900">
              Drop a client document here or click to browse
            </p>
            <p className="mt-1 text-xs text-slate-500">
              TXT is read locally. For PDF and DOCX, enter the text manually. Duplicate files for
              the same client are blocked.
            </p>
            <input
              aria-label="Upload client document"
              type="file"
              accept=".pdf,.docx,.txt"
              onChange={(e) => {
                void queueFile(e.target.files?.[0]);
                e.target.value = "";
              }}
              className="sr-only"
            />
          </label>
        </div>
        {uploadError ? (
          <p
            role="alert"
            className="mt-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs font-medium text-amber-900"
          >
            {uploadError}
          </p>
        ) : null}
      </section>

      {/* Pending Human Verification Queue */}
      <section className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
            <ShieldCheck className="h-4 w-4 text-amber-600" />
            Awaiting Staff Review ({pendingDocs.length})
          </h2>
          <Badge variant="amber">Review required before retain</Badge>
        </div>

        {pendingDocs.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
            All uploaded documents have been verified and retained.
          </div>
        ) : (
          pendingDocs.map((doc) => {
            const client = visibleClients.find((c) => c.id === doc.clientId);
            const draftText = editedTextByDoc[doc.id] ?? doc.extractedText;
            const confirmed = verifiedCheckByDoc[doc.id] ?? false;
            const share = shareCheckByDoc[doc.id] ?? doc.isSharedWithClient;

            return (
              <div
                key={doc.id}
                className="rounded-2xl border border-amber-200 bg-white p-6 shadow-xs space-y-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex min-w-0 items-center gap-3 [overflow-wrap:anywhere]">
                    <div className="rounded-xl bg-amber-50 p-2.5 text-amber-600">
                      <FileText className="h-5 w-5" />
                    </div>
                    <div>
                      <p className="text-sm font-bold text-slate-900">{doc.fileName}</p>
                      <p className="text-xs text-slate-500">
                        {client?.name} · {doc.fileType.toUpperCase()} · {doc.fileSizeLabel} ·
                        Uploaded by {doc.uploadedByName}
                      </p>
                    </div>
                  </div>
                  <Badge variant="amber">Pending Verification</Badge>
                </div>

                {/* Extracted structured facts */}
                <div className="flex flex-wrap gap-2">
                  {doc.extractedFacts.map((fact, idx) => (
                    <Badge key={idx} variant="indigo">
                      {fact.category}: {fact.text}
                    </Badge>
                  ))}
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700">
                    Review or enter text before saving to memory
                  </label>
                  <textarea
                    aria-label={"Review text for " + doc.fileName} maxLength={12000} rows={5}
                    value={draftText}
                    onChange={(e) => {
                      const value = e.target.value;
                      setVerifiedCheckByDoc(prev => ({ ...prev, [doc.id]: false }));
                      setEditedTextByDoc(prev => ({ ...prev, [doc.id]: value }));
                    }}
                    className="mt-1.5 w-full rounded-xl border border-slate-200 bg-slate-50 p-3 font-mono text-xs text-slate-800 focus:border-indigo-500 focus:bg-white focus:outline-none"
                  />
                </div>

                <div className="flex flex-col justify-between gap-3 border-t border-slate-100 pt-4 sm:flex-row sm:items-center">
                  <div className="flex flex-wrap items-center gap-4 text-xs text-slate-700">
                    <label className="flex items-center gap-2 font-medium">
                      <input
                        type="checkbox"
                        disabled={!draftText.trim()} checked={confirmed}
                        onChange={(e) =>
                          setVerifiedCheckByDoc((prev) => ({
                            ...prev,
                            [doc.id]: e.target.checked,
                          }))
                        }
                        className="h-4 w-4 rounded border-slate-300 text-indigo-600"
                      />
                      Confirm reviewed facts are accurate for retention
                    </label>

                    <label className="flex items-center gap-2 text-slate-600">
                      <input
                        type="checkbox"
                        checked={share}
                        onChange={(e) =>
                          setShareCheckByDoc((prev) => ({
                            ...prev,
                            [doc.id]: e.target.checked,
                          }))
                        }
                        className="h-4 w-4 rounded border-slate-300 text-indigo-600"
                      />
                      Share in Client Portal
                    </label>
                  </div>

                  <button
                    type="button"
                    disabled={!confirmed || !draftText.trim()}
                    onClick={() => approveDocument(doc.id, draftText, share)}
                    className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white transition-opacity hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-45"
                  >
                    <CheckCircle2 className="h-4 w-4" />
                    Approve &amp; Save to Local Memory
                  </button>
                </div>
              </div>
            );
          })
        )}
      </section>

      {/* Verified Archive */}
      <section className="space-y-3">
        <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
          <FileCheck2 className="h-4 w-4 text-emerald-600" />
          Verified &amp; Retained Documents ({verifiedDocs.length})
        </h2>
        <div className="grid gap-4 md:grid-cols-2">
          {verifiedDocs.map((doc) => {
            const client = visibleClients.find((c) => c.id === doc.clientId);
            return (
              <div
                key={doc.id}
                className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <p className="text-sm font-semibold text-slate-900">{doc.fileName}</p>
                  <Badge variant="emerald">Verified</Badge>
                </div>
                <p className="mt-1 text-xs text-slate-500">
                  {client?.name} · Verified by {doc.verifiedByName}
                </p>
                <pre className="mt-3 max-h-36 overflow-y-auto whitespace-pre-wrap rounded-xl bg-slate-50 p-3 text-xs text-slate-700">
                  {doc.extractedText}
                </pre>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
