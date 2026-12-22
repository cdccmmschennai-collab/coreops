import type { CalendarEventListParams } from "./types";

export const calendarKeys = {
  all: ["calendar-events"] as const,
  list: (params: CalendarEventListParams) =>
    [...calendarKeys.all, "list", params] as const,
  // Outside `all`: a picture never changes under its hash, so editing the
  // calendar must not download every picture again.
  artwork: (id: string, sha256: string, still: boolean) =>
    ["calendar-event-artwork", id, sha256, still] as const,
};
