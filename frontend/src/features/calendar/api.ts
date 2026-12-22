import { api } from "@/lib/api-client";
import { getToken } from "@/lib/auth-storage";
import { env } from "@/lib/env";

import { uploadName } from "./artwork-file";
import type {
  CalendarEvent,
  CalendarEventArtwork,
  CalendarEventCreateBody,
  CalendarEventListParams,
  CalendarEventPage,
} from "./types";

function toQuery(p: CalendarEventListParams): string {
  const sp = new URLSearchParams();
  if (p.from) sp.set("from", p.from);
  if (p.to) sp.set("to", p.to);
  if (p.event_type) sp.set("event_type", p.event_type);
  if (p.limit != null) sp.set("limit", String(p.limit));
  if (p.offset != null) sp.set("offset", String(p.offset));
  return sp.toString();
}

export const calendarApi = {
  list: (params: CalendarEventListParams) =>
    api.get<CalendarEventPage>(`/calendar-events?${toQuery(params)}`),
  create: (body: CalendarEventCreateBody) =>
    api.post<CalendarEvent>("/calendar-events", body),
  delete: (id: string) => api.del<void>(`/calendar-events/${id}`),
  /** Goes through fetch directly (not api-client) because the response is binary. */
  artwork: async (id: string): Promise<Blob> => {
    const res = await fetch(`${env.apiBaseUrl}/calendar-events/${id}/artwork`, {
      headers: { Authorization: `Bearer ${getToken() ?? ""}` },
    });
    if (!res.ok) throw new Error(`Could not load the picture (${res.status})`);
    return res.blob();
  },
  setArtwork: (id: string, picture: Blob) => {
    const form = new FormData();
    form.append("file", picture, uploadName(picture.type));
    return api.put<CalendarEventArtwork>(`/calendar-events/${id}/artwork`, form);
  },
  deleteArtwork: (id: string) => api.del<void>(`/calendar-events/${id}/artwork`),
};
