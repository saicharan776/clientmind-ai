import { apiDownloadBlob, apiFetch } from "@/lib/api/client";
import type {
  ClientPublishedReportResponse,
  CompanyReportResponse,
  EmployeeSelfReportResponse,
} from "@/types/api";

export function fetchCompanyReportApi(
  fetchImpl?: typeof fetch
): Promise<CompanyReportResponse> {
  return apiFetch<CompanyReportResponse>("/reports/company", { method: "GET" }, fetchImpl);
}

export function fetchEmployeeSelfReportApi(
  fetchImpl?: typeof fetch
): Promise<EmployeeSelfReportResponse> {
  return apiFetch<EmployeeSelfReportResponse>("/reports/me", { method: "GET" }, fetchImpl);
}

export function fetchClientReportApi(
  fetchImpl?: typeof fetch
): Promise<ClientPublishedReportResponse> {
  return apiFetch<ClientPublishedReportResponse>("/reports/client", { method: "GET" }, fetchImpl);
}

export function exportCompanyReportApi(
  format: "csv" | "json",
  fetchImpl?: typeof fetch
): Promise<{ blob: Blob; filename: string }> {
  return apiDownloadBlob(
    `/reports/export?format=${format}`,
    `company-analytics.${format}`,
    {},
    fetchImpl
  );
}
