"use client";

import * as React from "react";

import { Button } from "@/components/ui/button";
import { Popover, PopoverAnchor, PopoverContent } from "@/components/ui/popover";

/**
 * "New: Export your attendance" - a note pointing at the Export button, shown on
 * a person's first two visits to the Attendance page and never again.
 *
 * Not a dialog: it takes no focus and blocks nothing, so the page stays usable
 * behind it. The visits are counted in this browser, per employee, so logging
 * out does not reset them and people sharing a computer each get their own two.
 * Remove this file once everyone has seen it.
 */
const MAX_SHOWS = 2;
const keyFor = (employeeId: string) => `coreops.seen.attendance-export.${employeeId}`;

/** Times already shown. Storage that cannot be read counts as "enough": it could
 *  never be counted, so the note would otherwise show forever. */
function timesShown(employeeId: string): number {
  try {
    return Number(window.localStorage.getItem(keyFor(employeeId))) || 0;
  } catch {
    return MAX_SHOWS;
  }
}

/** `[open, dismiss]`. `canShow` is whether the Export button is there to point
 *  at; a visit that never shows the note does not use one of the two up.
 *  Dismissing hides it for this visit only. */
export function useExportAnnouncement(
  employeeId: string | null | undefined,
  canShow: boolean,
): [boolean, () => void] {
  const [due, setDue] = React.useState(false);
  const counted = React.useRef(false);
  const open = due && canShow;

  React.useEffect(() => {
    setDue(employeeId ? timesShown(employeeId) < MAX_SHOWS : false);
  }, [employeeId]);

  // Once per visit, however often the tab or month changes during it.
  React.useEffect(() => {
    if (!open || !employeeId || counted.current) return;
    counted.current = true;
    try {
      window.localStorage.setItem(keyFor(employeeId), String(timesShown(employeeId) + 1));
    } catch {
      // Storage full: worst case the note shows once more.
    }
  }, [open, employeeId]);

  const dismiss = React.useCallback(() => setDue(false), []);

  return [open, dismiss];
}

export function ExportAnnouncement({
  open,
  onDismiss,
  children,
}: {
  open: boolean;
  onDismiss: () => void;
  /** The Export button the note points at. */
  children: React.ReactNode;
}) {
  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        if (!next) onDismiss();
      }}
    >
      <PopoverAnchor asChild>
        <span className="inline-flex">{children}</span>
      </PopoverAnchor>
      <PopoverContent
        align="end"
        sideOffset={8}
        className="w-72 p-4"
        aria-label="New: Export your attendance"
        onOpenAutoFocus={(e) => e.preventDefault()}
        onCloseAutoFocus={(e) => e.preventDefault()}
        // Clicking elsewhere must not count as having read it.
        onInteractOutside={(e) => e.preventDefault()}
      >
        <p className="text-sm font-semibold">New: Export your attendance</p>
        <p className="mt-1 text-sm text-muted-foreground">
          Download the month shown on your calendar, with your punches and
          attendance, as an Excel file.
        </p>
        <div className="mt-3 flex justify-end">
          <Button size="sm" onClick={onDismiss}>
            Got it
          </Button>
        </div>
      </PopoverContent>
    </Popover>
  );
}
