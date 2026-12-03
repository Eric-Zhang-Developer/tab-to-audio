import * as Tone from "tone";
import type { AnalyzeResponse } from "../types";
import { buildSchedule } from "./schedule";
import { renderLength, renderSchedule } from "./pluck";

export type PlayerState = "stopped" | "playing" | "paused";

const FADE_IN = 0.005;   // seconds, when playback starts or resumes mid-buffer
const FADE_OUT = 0.01;   // seconds, when it pauses or stops, so neither clicks

// Live playback of the same render as the WAV: the schedule is rendered by
// renderSchedule at the audio context's sample rate and played by one Tone.Player
// synced to the transport, so pause, resume and seeking follow the transport.
// Tempo is applied by re-rendering, not by transport BPM.
export class AudioPlayer {
  state: PlayerState = "stopped";
  private response: AnalyzeResponse | null = null;
  private bpm = 120;
  private oldBpm = { bpm: 120, until: 0 };
  private rendered: { bpm: number; buffer: Tone.ToneAudioBuffer } | null = null;
  private source: Tone.Player | null = null;
  private endCb: (() => void) | null = null;

  load(response: AnalyzeResponse, bpm: number) {
    this.stop();
    this.response = response;
    this.bpm = bpm;
    this.rendered = null;
  }

  onEnd(cb: () => void) {
    this.endCb = cb;
  }

  async play() {
    await Tone.start();
    if (!this.response || this.state === "playing") return;
    if (this.state === "stopped") this.schedule();
    Tone.getTransport().start();
    this.state = "playing";
  }

  pause() {
    if (this.state !== "playing") return;
    Tone.getTransport().pause();
    this.state = "paused";
  }

  stop() {
    // Already stopped means nothing is scheduled; returning early also avoids
    // creating the audio context before the first click.
    if (this.state === "stopped") return;
    const t = Tone.getTransport();
    t.stop();
    t.cancel();
    t.seconds = 0;
    this.releaseSource();
    this.state = "stopped";
  }

  // Keeps the current beat: stop, re-render at the new tempo, resume from that beat.
  setBpm(bpm: number) {
    const old = this.bpm;
    this.bpm = bpm;
    if (bpm === old || this.state === "stopped") return;
    const t = Tone.getTransport();
    // The transport's own position (which runs look-ahead early) is the last
    // beat already handed to the audio thread.
    const beat = (t.seconds * old) / 60;
    // The rebuilt timeline takes effect at the look-ahead time; until then the
    // audio clock still reads the old one, which only the old tempo converts right.
    this.oldBpm = { bpm: old, until: Tone.now() };
    const wasPlaying = this.state === "playing";
    t.stop();
    t.cancel();
    this.schedule();
    const offset = (beat * 60) / bpm;
    if (wasPlaying) t.start(undefined, offset);
    else t.seconds = offset;
  }

  // The beat being heard now: the transport position at the audio clock,
  // not at the look-ahead time, so the playhead matches the sound.
  getBeat(): number {
    if (this.state === "stopped") return 0;
    // Paused: the pause lands at the look-ahead time, so report where it froze.
    if (this.state === "paused") return (Tone.getTransport().seconds * this.bpm) / 60;
    const now = Tone.getContext().currentTime;
    const sec = Tone.getTransport().getSecondsAtTime(now);
    const bpm = now < this.oldBpm.until ? this.oldBpm.bpm : this.bpm;
    return Math.max(0, (sec * bpm) / 60);
  }

  dispose() {
    this.stop();
    this.endCb = null;
    this.releaseSource();
    this.rendered?.buffer.dispose();
    this.rendered = null;
  }

  private releaseSource() {
    this.source?.unsync().dispose();
    this.source = null;
  }

  private buffer(): Tone.ToneAudioBuffer {
    if (this.rendered?.bpm !== this.bpm) {
      this.rendered?.buffer.dispose();
      const items = buildSchedule(this.response!, this.bpm);
      const samples = renderSchedule(items, Tone.getContext().sampleRate);
      this.rendered = { bpm: this.bpm, buffer: Tone.ToneAudioBuffer.fromArray(samples) };
    }
    return this.rendered.buffer;
  }

  // A fresh synced player at transport time 0 (transport.cancel() clears a synced
  // source's start), plus the end-of-playback timer at the end of the buffer.
  private schedule() {
    this.releaseSource();
    const buffer = this.buffer();
    this.source = new Tone.Player({ url: buffer, fadeIn: FADE_IN, fadeOut: FADE_OUT })
      .connect(Tone.getDestination())
      .sync()
      .start(0);
    // Not Tone.getDraw(): it drops callbacks more than 0.25 s late, which happens
    // when requestAnimationFrame is throttled (background tab), leaving the player
    // stuck in "playing". A timer always fires.
    Tone.getTransport().schedule((time) => {
      const delay = Math.max(0, (time - Tone.getContext().currentTime) * 1000);
      setTimeout(() => {
        // Also when paused inside the last look-ahead window: the end event has
        // already fired, so resuming would otherwise never end.
        if (this.state === "stopped") return;
        this.stop();
        this.endCb?.();
      }, delay);
    }, buffer.duration);
  }
}

// ?capture=1, for scripted screen recordings: the same states, beat, tempo
// handling and end-of-buffer timing as AudioPlayer, but on the page clock
// (performance.now and setTimeout) with no Tone and no sound, so a harness that
// fakes the page clock moves the playhead frame by frame. The soundtrack is
// rendered separately by renderSchedule and laid under the video.
export class CapturePlayer {
  state: PlayerState = "stopped";
  private response: AnalyzeResponse | null = null;
  private bpm = 120;
  private sec = 0;      // position in seconds while not playing
  private since = 0;    // performance.now() when the current run started
  private timer: ReturnType<typeof setTimeout> | undefined;
  private endCb: (() => void) | null = null;

  load(response: AnalyzeResponse, bpm: number) {
    this.stop();
    this.response = response;
    this.bpm = bpm;
  }

  onEnd(cb: () => void) {
    this.endCb = cb;
  }

  async play() {
    if (!this.response || this.state === "playing") return;
    this.since = performance.now();
    this.state = "playing";
    this.armEnd();
  }

  pause() {
    if (this.state !== "playing") return;
    this.sec = this.seconds();
    clearTimeout(this.timer);
    this.state = "paused";
  }

  stop() {
    clearTimeout(this.timer);
    this.sec = 0;
    this.state = "stopped";
  }

  setBpm(bpm: number) {
    const old = this.bpm;
    this.bpm = bpm;
    if (bpm === old || this.state === "stopped") return;
    this.sec = (this.seconds() * old) / bpm;   // same beat at the new tempo
    if (this.state === "playing") {
      this.since = performance.now();
      this.armEnd();
    }
  }

  getBeat(): number {
    return this.state === "stopped" ? 0 : (this.seconds() * this.bpm) / 60;
  }

  dispose() {
    this.stop();
    this.endCb = null;
  }

  private seconds(): number {
    return this.state === "playing" ? this.sec + (performance.now() - this.since) / 1000 : this.sec;
  }

  // Ends where the rendered buffer would: the last note's end plus the tail.
  private armEnd() {
    clearTimeout(this.timer);
    const duration = renderLength(buildSchedule(this.response!, this.bpm), 44100) / 44100;
    this.timer = setTimeout(() => {
      this.stop();
      this.endCb?.();
    }, (duration - this.seconds()) * 1000);
  }
}

export type Player = AudioPlayer | CapturePlayer;

export function createPlayer(): Player {
  return new URLSearchParams(location.search).get("capture") === "1" ? new CapturePlayer() : new AudioPlayer();
}
