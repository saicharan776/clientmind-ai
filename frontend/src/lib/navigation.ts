export function isSafeInternalPath(rawPath: string | null | undefined): string {
  if (!rawPath) return "/";
  const trimmed = rawPath.trim();
  if (
    !trimmed.startsWith("/") ||
    trimmed.startsWith("//") ||
    trimmed.includes("\\")
  ) {
    return "/";
  }
  return trimmed;
}
