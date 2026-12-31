export interface FastApiValidationErrorItem {
  loc?: Array<string | number>;
  msg?: string;
  type?: string;
}

const REQUEST_LOCATION_PREFIXES = new Set(['body', 'query', 'path', 'header', 'cookie']);

/**
 * Format a FastAPI/Pydantic v2 `detail` array into actionable field-scoped messages.
 * Extracts only `loc`, `msg`, and `type` — never raw inputs, secrets, or headers.
 *
 * Examples:
 * - { loc: ["body", "register_mapping", "scale"], msg: "Invalid value", type: "value_error" }
 *   -> "register_mapping.scale: Invalid value (value_error)"
 * - { loc: ["body", "id"], msg: "Extra inputs are not permitted", type: "extra_forbidden" }
 *   -> "id: Extra inputs are not permitted (extra_forbidden)"
 */
export function formatValidationErrorDetails(detail: unknown): string | null {
  if (!Array.isArray(detail) || detail.length === 0) {
    return null;
  }

  const formatted: string[] = [];
  for (const item of detail) {
    if (!item || typeof item !== 'object') continue;
    const err = item as FastApiValidationErrorItem;
    const msg = typeof err.msg === 'string' ? err.msg.trim() : '';
    const type = typeof err.type === 'string' ? err.type.trim() : '';
    const rawLoc = Array.isArray(err.loc) ? err.loc : [];
    const filteredLoc =
      rawLoc.length > 0 &&
      typeof rawLoc[0] === 'string' &&
      REQUEST_LOCATION_PREFIXES.has(rawLoc[0])
        ? rawLoc.slice(1)
        : rawLoc;
    const fieldPath = filteredLoc.map((part) => String(part)).join('.');

    if (!msg && !fieldPath) continue;

    const baseMessage = msg || 'Invalid value';
    const withType = type ? `${baseMessage} (${type})` : baseMessage;
    formatted.push(fieldPath ? `${fieldPath}: ${withType}` : withType);
  }

  return formatted.length > 0 ? formatted.join('; ') : null;
}

/**
 * Extract an actionable message from a FastAPI response body without touching
 * request config, headers, or authentication tokens.
 */
export function extractResponseErrorDetail(data: unknown): string | null {
  if (!data || typeof data !== 'object') {
    return null;
  }
  const body = data as { detail?: unknown; message?: unknown };
  if (typeof body.detail === 'string' && body.detail.trim()) {
    return body.detail.trim();
  }
  const formattedValidation = formatValidationErrorDetails(body.detail);
  if (formattedValidation) {
    return formattedValidation;
  }
  if (typeof body.message === 'string' && body.message.trim()) {
    return body.message.trim();
  }
  return null;
}
