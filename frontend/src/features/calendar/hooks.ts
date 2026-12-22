import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";

import { useReducedMotion } from "@/lib/use-reduced-motion";

import { calendarApi } from "./api";
import { stillFrame, toDataUrl } from "./artwork-file";
import { calendarKeys } from "./keys";
import type { CalendarEvent, CalendarEventCreateBody, CalendarEventListParams } from "./types";
import { isOffEvent } from "./types";

export function useCalendarEvents(params: CalendarEventListParams) {
  return useQuery({
    queryKey: calendarKeys.list(params),
    queryFn: () => calendarApi.list(params),
    placeholderData: (prev) => prev,
  });
}

export function useCreateCalendarEvent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: CalendarEventCreateBody) => calendarApi.create(body),
    onSuccess: () => qc.invalidateQueries({ queryKey: calendarKeys.all }),
  });
}

export function useDeleteCalendarEvent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => calendarApi.delete(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: calendarKeys.all }),
  });
}

/**
 * The pictures of these events, as `event id -> image source`.
 *
 * Only office-closing entries count, as only their cells show one. A picture
 * that is still loading, or failed to, is simply absent: the day then keeps its
 * normal look. Animations stand still for people who asked for reduced motion.
 */
export function useHolidayPictures(events: CalendarEvent[]): ReadonlyMap<string, string> {
  const reducedMotion = useReducedMotion();
  const withPicture = events.flatMap(({ id, event_type, artwork }) =>
    artwork && isOffEvent(event_type) ? [{ id, artwork }] : [],
  );
  const results = useQueries({
    queries: withPicture.map(({ id, artwork }) => {
      const still = reducedMotion && artwork.is_animated;
      return {
        queryKey: calendarKeys.artwork(id, artwork.sha256, still),
        queryFn: async () => {
          const picture = await calendarApi.artwork(id);
          return toDataUrl(still ? await stillFrame(picture) : picture);
        },
        staleTime: Infinity,
      };
    }),
  });
  const pictures = new Map<string, string>();
  withPicture.forEach(({ id }, i) => {
    const src = results[i]?.data;
    if (src) pictures.set(id, src);
  });
  return pictures;
}

export function useSetArtwork() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, picture }: { id: string; picture: Blob }) =>
      calendarApi.setArtwork(id, picture),
    onSuccess: () => qc.invalidateQueries({ queryKey: calendarKeys.all }),
  });
}

export function useDeleteArtwork() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => calendarApi.deleteArtwork(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: calendarKeys.all }),
  });
}
