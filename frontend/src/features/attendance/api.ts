import { api } from "@/lib/api-client";
import { getToken } from "@/lib/auth-storage";
import { env } from "@/lib/env";

import type {
  Attendance,
  AttendanceBulkApplyBody,
  AttendanceBulkApplyResult,
  AttendanceBulkSaveBody,
  AttendanceCreateBody,
  AttendanceListParams,
  AttendancePage,
  AttendanceSheet,
  AttendanceUpdateBody,
} from "./types";

function toQuery(p: AttendanceListParams): string {
  const sp = new URLSearchParams();
  if (p.employee_id) sp.set("employee_id", p.employee_id);
  if (p.status) sp.set("status", p.status);
  if (p.from) sp.set("from", p.from);
  if (p.to) sp.set("to", p.to);
  sp.set("limit", String(p.limit));
  sp.set("offset", String(p.offset));
  return sp.toString();
}

export const attendanceApi = {
  list: (params: AttendanceListParams) =>
    api.get<AttendancePage>(`/attendance?${toQuery(params)}`),
  get: (id: string) => api.get<Attendance>(`/attendance/${id}`),
  create: (body: AttendanceCreateBody) => api.post<Attendance>("/attendance", body),
  update: (id: string, body: AttendanceUpdateBody) =>
    api.patch<Attendance>(`/attendance/${id}`, body),
  remove: (id: string) => api.del<void>(`/attendance/${id}`),
  getSheet: (date: string) =>
    api.get<AttendanceSheet>(`/attendance/sheet?date=${date}`),
  bulkSave: (body: AttendanceBulkSaveBody) =>
    api.post<AttendanceSheet>("/attendance/bulk", body),
  // One endpoint for both steps; `dry_run` decides preview vs apply. Callers go
  // through `bulk-apply.ts` (`previewBody` / `applyBody`), which pins it.
  bulkApply: (body: AttendanceBulkApplyBody) =>
    api.post<AttendanceBulkApplyResult>("/attendance/bulk-apply", body),
};

/**
 * Download the signed-in user's own month as .xlsx (`month` is `YYYY-MM-01`).
 *
 * Plain `fetch` rather than `api.get` because it needs the blob and the
 * Content-Disposition filename - the same shape as the other CoreOps exports.
 * The server names the employee from the token, so none is sent here.
 */
export async function downloadMyAttendanceXlsx(month: string): Promise<void> {
  const res = await fetch(
    `${env.apiBaseUrl}/attendance/export.xlsx?month=${encodeURIComponent(month)}`,
    {
      headers: { Authorization: `Bearer ${getToken() ?? ""}` },
      cache: "no-store",
    },
  );
  if (!res.ok) throw new Error(`Export failed (${res.status})`);
  const disposition = res.headers.get("content-disposition") ?? "";
  const filename = /filename="?([^";]+)"?/.exec(disposition)?.[1] ?? "ATTENDANCE.xlsx";
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
