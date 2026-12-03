import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CapturePlayer } from "../audio/player";
import { fixture } from "./fixture";

// The capture player runs on performance.now and setTimeout, which the
// recording harness fakes; here vitest fakes them the same way.
describe("CapturePlayer", () => {
  beforeEach(() => { vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "performance"] }); });
  afterEach(() => { vi.useRealTimers(); });

  const start = async (bpm = 120) => {
    const p = new CapturePlayer();
    const ended = vi.fn();
    p.load(fixture, bpm);
    p.onEnd(ended);
    await p.play();
    return { p, ended };
  };

  it("moves the beat with the page clock and ends at the buffer's end", async () => {
    const { p, ended } = await start();
    expect(p.state).toBe("playing");
    vi.advanceTimersByTime(500);
    expect(p.getBeat()).toBeCloseTo(1, 9);             // 0.5 s at 120 BPM
    // 6 beats = 3 s, plus the 1.5 s tail: still playing just before 4.5 s, stopped at it.
    vi.advanceTimersByTime(4499 - 500);
    expect(p.state).toBe("playing");
    vi.advanceTimersByTime(1);
    expect(p.state).toBe("stopped");
    expect(p.getBeat()).toBe(0);
    expect(ended).toHaveBeenCalledTimes(1);
  });

  it("pauses, resumes and keeps the beat across a tempo change", async () => {
    const { p, ended } = await start();
    vi.advanceTimersByTime(1000);                       // beat 2
    p.pause();
    vi.advanceTimersByTime(5000);                       // nothing moves while paused
    expect(p.state).toBe("paused");
    expect(p.getBeat()).toBeCloseTo(2, 9);
    expect(ended).not.toHaveBeenCalled();
    await p.play();
    vi.advanceTimersByTime(500);                        // beat 3
    p.setBpm(60);
    expect(p.getBeat()).toBeCloseTo(3, 9);
    vi.advanceTimersByTime(1000);                       // one beat per second now
    expect(p.getBeat()).toBeCloseTo(4, 9);
    // At 60 BPM the buffer is 6 + 1.5 s long; beat 4 is 4 s in, so 3.5 s remain.
    vi.advanceTimersByTime(3499);
    expect(p.state).toBe("playing");
    vi.advanceTimersByTime(1);
    expect(p.state).toBe("stopped");
    expect(ended).toHaveBeenCalledTimes(1);
  });

  it("stops and returns to beat 0, and a stopped player ignores a tempo change", async () => {
    const { p, ended } = await start();
    vi.advanceTimersByTime(700);
    p.stop();
    expect(p.getBeat()).toBe(0);
    p.setBpm(90);
    vi.advanceTimersByTime(10000);
    expect(p.state).toBe("stopped");
    expect(ended).not.toHaveBeenCalled();
  });
});
