import { cn } from "@/lib/utils";

/** For the text over a picture, so that it reads on a bright one too. */
export const PICTURE_TEXT_SHADOW =
  "[text-shadow:0_0_2px_rgba(0,0,0,.95),0_1px_4px_rgba(0,0,0,.9)]";

/**
 * A holiday's picture or GIF, filling a `relative overflow-hidden` calendar cell
 * behind its text. It is shaded only in the corners the text sits in. It
 * covers the cell's own focus and selection rings, so it draws them itself (the
 * cell must be a Tailwind `group`).
 */
export function HolidayPicture({ src, selected }: { src: string; selected?: boolean }) {
  return (
    <span aria-hidden="true" className="pointer-events-none absolute inset-0 block overflow-hidden">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={src} alt="" className="h-full w-full object-cover" />
      <span
        className={cn(
          "absolute inset-0 bg-[radial-gradient(48px_36px_at_0_0,rgba(0,0,0,.65),transparent),radial-gradient(110px_52px_at_0_100%,rgba(0,0,0,.75),rgba(0,0,0,.45)_60%,transparent)] ring-inset ring-white/80 group-focus-visible:ring-2",
          selected && "ring-2",
        )}
      />
    </span>
  );
}
