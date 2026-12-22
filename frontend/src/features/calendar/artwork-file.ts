/**
 * Getting a chosen, dropped or pasted picture ready to upload.
 *
 * The limits mirror the backend defaults (HOLIDAY_ARTWORK_*) only to answer
 * quickly; the server checks every upload again and has the final say.
 */
const MAX_BYTES = 1024 * 1024;
const MAX_SIDE = 2000;
/** Side of a redrawn photo: several times the size of a calendar cell. */
const REDRAWN_SIDE = 1200;

const EXTENSION: Record<string, string> = {
  "image/png": "png",
  "image/jpeg": "jpg",
  "image/webp": "webp",
  "image/gif": "gif",
};

export const PICTURE_TYPES = Object.keys(EXTENSION).join(",");

/** The upload's file name, always matching its real type. */
export function uploadName(type: string): string {
  return `picture.${EXTENSION[type] ?? "bin"}`;
}

/** Why a file cannot be used, or null when it can. */
export function pictureProblem(type: string, size: number): string | null {
  if (!EXTENSION[type]) return "Use a PNG, JPG, WebP or GIF picture.";
  if (size > MAX_BYTES) {
    const mb = Math.ceil((size / MAX_BYTES) * 10) / 10;
    return `This file is ${mb} MB. The limit is 1 MB - please use a smaller version.`;
  }
  return null;
}

/** A width and height reduced to fit `max`, never enlarged. */
export function fitWithin(width: number, height: number, max: number) {
  const scale = Math.min(1, max / Math.max(width, height));
  return {
    width: Math.max(1, Math.round(width * scale)),
    height: Math.max(1, Math.round(height * scale)),
  };
}

async function draw(bitmap: ImageBitmap): Promise<Blob> {
  const { width, height } = fitWithin(bitmap.width, bitmap.height, REDRAWN_SIDE);
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  canvas.getContext("2d")!.drawImage(bitmap, 0, 0, width, height);
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error("Could not draw the picture."))),
      "image/webp",
      0.85,
    ),
  );
}

/** The first frame of an animation, for people who asked for reduced motion. */
export async function stillFrame(blob: Blob): Promise<Blob> {
  return draw(await createImageBitmap(blob));
}

/**
 * The picture to upload. Throws an Error whose message can be shown as it is.
 *
 * JPEGs are always redrawn, because phone photos carry the GPS position they
 * were taken at and every employee can download the picture. PNGs are redrawn
 * only when over the limits, as pasted screenshots often are. GIF and WebP are
 * never redrawn: that would keep only the first frame of an animation.
 */
export async function preparePicture(file: Blob): Promise<Blob> {
  const wrongType = pictureProblem(file.type, 0);
  if (wrongType) throw new Error(wrongType);

  let bitmap: ImageBitmap;
  try {
    bitmap = await createImageBitmap(file);
  } catch {
    throw new Error("This file is not a valid picture, or it is damaged.");
  }

  let picture = file;
  try {
    const tooBig = file.size > MAX_BYTES || Math.max(bitmap.width, bitmap.height) > MAX_SIDE;
    if (file.type === "image/jpeg" || (file.type === "image/png" && tooBig)) {
      picture = await draw(bitmap);
    }
  } finally {
    bitmap.close();
  }

  const problem = pictureProblem(picture.type, picture.size);
  if (problem) throw new Error(problem);
  return picture;
}

export function toDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}
