import type { AnalyzeResponse, Corrections } from "./types";

// Error copy, keyed by the server's error code.
const COPY: Record<string, [heading: string, body: string]> = {
  no_staff: [
    "Couldn't find a staff in this image.",
    "It needs 4 to 6 evenly spaced horizontal lines. Try a straighter, closer photo, or load a sample.",
  ],
  unsupported_type: ["That file isn't a PNG or JPG.", "Choose a PNG or JPG image of a tab."],
  too_large: ["That image is larger than 10 MB.", "Choose a smaller image."],
  unreadable_image: ["Couldn't open that file as an image.", "Try saving it again as a PNG or JPG."],
  internal: [
    "Couldn't reach the analysis server.",
    "Check that the backend is running on port 8000, then try again.",
  ],
};

export class AnalyzeError extends Error {
  heading: string;
  body: string;
  constructor(code: string) {
    const [heading, body] = COPY[code] ?? COPY.internal;
    super(heading);
    this.heading = heading;
    this.body = body;
  }
}

const MAX_BYTES = 10 * 1024 * 1024;

// The client-side check before uploading; throws the matching error.
export function checkFile(file: File): void {
  if (file.type !== "image/png" && file.type !== "image/jpeg") throw new AnalyzeError("unsupported_type");
  if (file.size > MAX_BYTES) throw new AnalyzeError("too_large");
}

// Corrections go as the `corrections` form field only when there are any.
export async function analyze(file: File, corrections: Corrections = {}): Promise<AnalyzeResponse> {
  const form = new FormData();
  form.append("file", file);
  const list = Object.entries(corrections).map(([glyphId, fret]) => ({ glyphId, fret }));
  if (list.length > 0) form.append("corrections", JSON.stringify(list));
  let res: Response;
  try {
    res = await fetch("/api/analyze", { method: "POST", body: form });
  } catch {
    throw new AnalyzeError("internal");
  }
  if (res.ok) return res.json();
  // Anything without a known error body (proxy 502, HTML page) reads as unreachable.
  const body = await res.json().catch(() => null);
  throw new AnalyzeError(body?.error?.code ?? "internal");
}

// Fetch a sample's image so it can go through the same path as an upload.
export async function fetchSample(id: string): Promise<File> {
  let res: Response;
  try {
    res = await fetch(`/api/samples/${id}/image`);
  } catch {
    throw new AnalyzeError("internal");
  }
  if (!res.ok) throw new AnalyzeError("internal");
  const blob = await res.blob();
  const ext = blob.type === "image/jpeg" ? "jpg" : "png";
  return new File([blob], `${id}.${ext}`, { type: blob.type });
}
