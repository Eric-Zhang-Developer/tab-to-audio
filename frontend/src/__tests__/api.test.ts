import { afterEach, describe, expect, it, vi } from "vitest";
import { analyze } from "../api";
import { fixture } from "./fixture";

// What analyze() posts: the corrections field only when there are any.
describe("analyze", () => {
  afterEach(() => { vi.unstubAllGlobals(); });

  const post = async (corrections?: Record<string, number>) => {
    const fetch = vi.fn(async () => Response.json(fixture));
    vi.stubGlobal("fetch", fetch);
    const file = new File(["png"], "tab.png", { type: "image/png" });
    await analyze(file, corrections);
    const [url, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/analyze");
    const form = init.body as FormData;
    expect(form.get("file")).toBeInstanceOf(File);
    return form;
  };

  it("sends no corrections field without corrections", async () => {
    expect((await post()).has("corrections")).toBe(false);
    expect((await post({})).has("corrections")).toBe(false);
  });

  it("sends every correction as a JSON array of {glyphId, fret}", async () => {
    const form = await post({ f7: 2, f12: 0 });
    expect(JSON.parse(form.get("corrections") as string)).toEqual([
      { glyphId: "f7", fret: 2 },
      { glyphId: "f12", fret: 0 },
    ]);
  });
});
