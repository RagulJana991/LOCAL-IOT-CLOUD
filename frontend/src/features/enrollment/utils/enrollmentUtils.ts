import axios from 'axios';
import { formatDistanceToNowStrict } from 'date-fns';

const ENROLLMENT_ADMIN_ROLES = new Set(['Super Admin', 'Org Admin']);

export function isEnrollmentAdmin(role?: string | null): boolean {
  if (!role) return false;
  return ENROLLMENT_ADMIN_ROLES.has(role);
}

const HAS_TIMEZONE_SUFFIX_RE = /(?:Z|[+-]\d{2}:?\d{2})$/i;
const NAIVE_ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$/;

/**
 * MySQL DATETIME columns return timezone-naive UTC strings (no trailing `Z` or offset).
 * Without a timezone suffix, JavaScript parses them as local time, shifting timestamps
 * by the browser's UTC offset. Normalize naive backend timestamps as UTC before converting
 * to the user's local system time.
 */
export function parseApiUtcDate(value?: string | null): Date | null {
  if (!value) return null;
  const trimmed = value.trim();
  if (!trimmed) return null;

  let normalized = trimmed;
  if (!HAS_TIMEZONE_SUFFIX_RE.test(trimmed) && NAIVE_ISO_DATE_RE.test(trimmed)) {
    normalized = `${trimmed.replace(' ', 'T')}Z`;
  }

  const date = new Date(normalized);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatDateTime(value?: string | null): string {
  const date = parseApiUtcDate(value);
  if (!date) return '—';
  return date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatRelativeTime(value?: string | null): string {
  const date = parseApiUtcDate(value);
  if (!date) return '';
  try {
    return formatDistanceToNowStrict(date, { addSuffix: true });
  } catch {
    return '';
  }
}

export function shortenId(id?: string | null, length = 8): string {
  if (!id) return '—';
  if (id.length <= length + 3) return id;
  return `${id.slice(0, length)}…`;
}

export function extractApiErrorMessage(error: unknown, fallback: string): string {
  if (axios.isAxiosError(error)) {
    const status = error.response?.status;
    const data = error.response?.data as
      | { detail?: string | Array<{ msg?: string; loc?: Array<string | number> }>; message?: string }
      | undefined;

    if (typeof data?.detail === 'string' && data.detail.trim()) {
      return data.detail;
    }

    if (Array.isArray(data?.detail) && data.detail.length > 0) {
      const first = data.detail[0];
      const msg = first?.msg?.trim();
      if (msg) {
        return msg;
      }
    }

    if (typeof data?.message === 'string' && data.message.trim()) {
      return data.message;
    }

    if (status === 403) {
      return 'You do not have permission to perform this action.';
    }
    if (status === 404) {
      return 'The requested enrollment resource was not found.';
    }
    if (status === 401) {
      return 'Your session has expired. Please sign in again.';
    }
  }

  if (error instanceof Error && error.message.trim()) {
    return error.message;
  }

  return fallback;
}

export function isForbiddenError(error: unknown): boolean {
  return axios.isAxiosError(error) && error.response?.status === 403;
}
