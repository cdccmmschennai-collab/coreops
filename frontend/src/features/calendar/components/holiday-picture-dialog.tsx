"use client";

import * as React from "react";
import { ImagePlus } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { cn } from "@/lib/utils";

import { PICTURE_TYPES, preparePicture, toDataUrl } from "../artwork-file";
import { useDeleteArtwork, useSetArtwork } from "../hooks";
import type { CalendarEvent } from "../types";
import { HolidayPicture, PICTURE_TEXT_SHADOW } from "./holiday-picture";

interface Props {
  event: CalendarEvent;
  /** The saved picture, once loaded. */
  current: string | undefined;
  onClose: () => void;
}

/** Choose, drop or paste a holiday's picture, see it in its cell, then save. */
export function HolidayPictureDialog({ event, current, onClose }: Props) {
  const [picked, setPicked] = React.useState<{ blob: Blob; src: string } | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const input = React.useRef<HTMLInputElement>(null);
  const latest = React.useRef(0);

  const save = useSetArtwork();
  const remove = useDeleteArtwork();
  const busy = save.isPending || remove.isPending;

  const pick = React.useCallback(async (file: File | undefined) => {
    // Preparing takes a moment, so only the most recent choice may win.
    const turn = ++latest.current;
    setError(null);
    try {
      if (!file) throw new Error("No picture found. Copy a picture first, then paste it here.");
      const blob = await preparePicture(file);
      const src = await toDataUrl(blob);
      if (turn === latest.current) setPicked({ blob, src });
    } catch (e) {
      if (turn !== latest.current) return;
      setPicked(null);
      setError((e as Error).message);
    }
  }, []);

  // Listened for on the whole page: paste works without clicking a box first,
  // and a drop that misses the box does not make the browser leave the app.
  React.useEffect(() => {
    if (busy) return;
    const onPaste = (e: ClipboardEvent) => {
      e.preventDefault();
      void pick(e.clipboardData?.files[0]);
    };
    const onDragOver = (e: DragEvent) => e.preventDefault();
    const onDrop = (e: DragEvent) => {
      e.preventDefault();
      void pick(e.dataTransfer?.files[0]);
    };
    document.addEventListener("paste", onPaste);
    document.addEventListener("dragover", onDragOver);
    document.addEventListener("drop", onDrop);
    return () => {
      document.removeEventListener("paste", onPaste);
      document.removeEventListener("dragover", onDragOver);
      document.removeEventListener("drop", onDrop);
    };
  }, [busy, pick]);

  async function handleSave() {
    if (!picked) return;
    try {
      await save.mutateAsync({ id: event.id, picture: picked.blob });
      toast.success(`Picture saved for "${event.title}"`);
      onClose();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function handleRemove() {
    try {
      await remove.mutateAsync(event.id);
      toast.success(`Picture removed from "${event.title}"`);
      onClose();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const src = picked?.src ?? current;

  return (
    <Dialog open onOpenChange={(open) => !open && !busy && onClose()}>
      <DialogContent aria-label={`Picture for ${event.title}`}>
        <DialogHeader>
          <DialogTitle>Picture for {event.title}</DialogTitle>
          <p className="text-sm text-muted-foreground">
            Everyone sees it on this date in the attendance calendar.
          </p>
        </DialogHeader>

        <button
          type="button"
          onClick={() => input.current?.click()}
          disabled={busy}
          className="flex w-full flex-col items-center gap-1.5 rounded-md border border-dashed border-border px-4 py-6 text-center transition-colors hover:bg-accent/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <ImagePlus className="h-5 w-5 text-muted-foreground" aria-hidden />
          <span className="text-sm font-medium">
            Choose, drop or paste (Ctrl+V) a picture
          </span>
          <span className="text-xs text-muted-foreground">PNG, JPG, WebP or GIF, up to 1 MB</span>
        </button>
        <input
          ref={input}
          type="file"
          accept={PICTURE_TYPES}
          className="hidden"
          onChange={(e) => {
            const file = e.target.files?.[0];
            // Cleared so that choosing the same file again still counts.
            e.target.value = "";
            if (file) void pick(file);
          }}
        />
        <p className="mt-2 text-xs text-muted-foreground">
          For a moving GIF, save it and choose the file. Copying a GIF from a website
          usually copies only a still picture.
        </p>

        {error && (
          <p role="alert" className="mt-3 text-sm text-destructive">
            {error}
          </p>
        )}

        {src && (
          <div className="mt-4">
            <p className="mb-1.5 text-xs font-medium text-muted-foreground">
              {picked ? "Preview" : "Current picture"}
            </p>
            <div
              className={cn(
                "relative flex h-[86px] w-[120px] flex-col overflow-hidden border border-border p-2 text-white",
                PICTURE_TEXT_SHADOW,
              )}
            >
              <HolidayPicture src={src} />
              <span className="tabular relative text-[13px] font-medium">
                {Number(event.event_date.slice(8))}
              </span>
              <span className="relative mt-auto line-clamp-2 text-[10px] font-medium leading-tight">
                {event.title}
              </span>
              <span className="relative mt-1 flex items-center gap-1.5 text-[11px] font-medium">
                <span className="h-1.5 w-1.5 rounded-full bg-[#C9B8FF]" />
                Holiday
              </span>
            </div>
          </div>
        )}

        <DialogFooter>
          {event.artwork && (
            <Button
              variant="ghost"
              className="mr-auto text-destructive hover:text-destructive"
              onClick={() => void handleRemove()}
              disabled={busy}
            >
              Remove picture
            </Button>
          )}
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button onClick={() => void handleSave()} disabled={!picked || busy}>
            {save.isPending ? "Saving..." : "Save"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
