import { useEffect, useRef, useState } from "react";
import type { AnalyzeResponse, AppState, Corrections } from "./types";
import { AnalyzeError, analyze, checkFile, fetchSample } from "./api";
import { createPlayer, type PlayerState } from "./audio/player";
import { buildSchedule } from "./audio/schedule";
import { renderSchedule } from "./audio/pluck";
import { encodeWav } from "./audio/wav";
import { formatTime, stringName } from "./lib/format";
import { beatToX, eventAt } from "./lib/playhead";
import { Header } from "./components/Header";
import { Footer } from "./components/Footer";
import { DropZone } from "./components/DropZone";
import { SampleLinks } from "./components/SampleLinks";
import { Message } from "./components/Message";
import { SummaryLine } from "./components/SummaryLine";
import { TabView, type Emphasis } from "./components/TabView";
import { Legend } from "./components/Legend";
import { Player } from "./components/Player";
import { FlagsTable } from "./components/FlagsTable";
import { RulesTable } from "./components/RulesTable";
import { Stages } from "./components/Stages";
import { FretInput } from "./components/FretInput";

const SAMPLE_RATE = 44100;

interface ResultProps {
  data: AnalyzeResponse;
  corrections: Corrections;
  // Posts the file again with these corrections; false if the request failed.
  onCorrect: (corrections: Corrections) => Promise<boolean>;
}

// The result screen. It owns the player, so leaving it (a new read) stops playback.
// A correction keeps it mounted, so the tempo survives the new result.
function Result({ data, corrections, onCorrect }: ResultProps) {
  const [player] = useState(createPlayer);
  const [playState, setPlayState] = useState<PlayerState>("stopped");
  const [beat, setBeat] = useState(0);
  const [bpm, setBpm] = useState(120);
  const [emphasis, setEmphasis] = useState<Emphasis | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);     // note id open in the edit row
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);   // guards a second commit (blur after Enter) before busy renders
  const [failed, setFailed] = useState<string | null>(null);     // "edit", "reset" or a flag's glyphId

  useEffect(() => {
    player.load(data, bpm);   // bpm at the time the data changed: a correction keeps the tempo
    player.onEnd(() => {
      setPlayState("stopped");
      setBeat(0);
    });
    return () => player.dispose();
  }, [player, data]);

  useEffect(() => {
    if (playState !== "playing") return;
    let id = requestAnimationFrame(function tick() {
      setBeat(player.getBeat());
      id = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(id);
  }, [player, playState]);

  async function toggle() {
    if (player.state === "playing") {
      player.pause();
      setBeat(player.getBeat());
    } else {
      await player.play();
    }
    setPlayState(player.state);
  }

  function changeBpm(next: number) {
    player.setBpm(next);
    setBpm(next);
  }

  // Applying a correction: stop, disable, post every correction, and keep the old result until the reply.
  async function correct(next: Corrections, at: string) {
    if (busyRef.current) return;
    busyRef.current = true;
    player.stop();
    setPlayState("stopped");
    setBeat(0);
    setBusy(true);
    setFailed(null);
    const ok = await onCorrect(next);
    busyRef.current = false;
    setBusy(false);
    if (ok) setChosen(null);
    else setFailed(at);
  }

  function download() {
    const wav = encodeWav(renderSchedule(buildSchedule(data, bpm), SAMPLE_RATE), SAMPLE_RATE);
    const a = document.createElement("a");
    a.href = URL.createObjectURL(wav);
    a.download = `${data.filename.replace(/\.[^.]*$/, "")}-${bpm}bpm.wav`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 0);
  }

  const active = playState === "playing" || (playState === "paused" && beat > 0);
  const secPerBeat = 60 / bpm;
  const chosenNote = data.notes.find((n) => n.id === chosen && n.glyphId !== null);

  return (
    <>
      <SummaryLine data={data} busy={busy} failed={failed === "reset"} onReset={() => correct({}, "reset")} />
      <div className="tab-block">
        <TabView
          data={data}
          emphasis={emphasis ?? (chosenNote ? { noteIds: [chosenNote.id], boxes: [], staffWide: false } : null)}
          sounding={active ? eventAt(data.events, beat) : undefined}
          playheadX={active ? beatToX(data.events, data.staff, beat) : null}
          onChoose={(id) => { setChosen(id); setFailed(null); }}
          busy={busy}
        />
        <Legend
          chord={data.events.some((e) => e.chord)}
          sounding={active}
          flagged={data.flags.length > 0}
          corrected={data.notes.some((n) => n.corrected)}
          hovered={emphasis !== null}
        />
        {chosenNote && (
          <div className="edit-row">
            <label htmlFor="fret">{stringName(data.instrument.strings, chosenNote.string)} string, fret</label>
            <FretInput
              key={chosenNote.id}
              id="fret"
              fret={chosenNote.fret}
              disabled={busy}
              autoFocus
              onCommit={(fret) => correct({ ...corrections, [chosenNote.glyphId!]: fret }, "edit")}
              onCancel={() => setChosen(null)}
            />
            {/* preventDefault keeps focus in the input, so Cancel does not commit it on blur */}
            <button type="button" className="link" onMouseDown={(e) => e.preventDefault()} onClick={() => setChosen(null)}>
              Cancel
            </button>
            {failed === "edit" && <span className="fret-error" role="alert">Couldn't apply that correction.</span>}
          </div>
        )}
      </div>
      <Player
        state={playState}
        time={formatTime(Math.min(beat, data.totalBeats) * secPerBeat, data.totalBeats * secPerBeat)}
        bpm={bpm}
        onToggle={toggle}
        onBpm={changeBpm}
        onDownload={download}
        disabled={busy}
      />
      {data.flags.length > 0 && (
        <FlagsTable
          flags={data.flags}
          notes={data.notes}
          onEmphasis={setEmphasis}
          onCorrect={(glyphId, fret) => correct({ ...corrections, [glyphId]: fret }, glyphId)}
          busy={busy}
          failed={failed}
        />
      )}
      <RulesTable trace={data.trace} onEmphasis={setEmphasis} />
      <Stages stages={data.stages} />
    </>
  );
}

function toError(e: unknown): AnalyzeError {
  return e instanceof AnalyzeError ? e : new AnalyzeError("internal");
}

export default function App() {
  const [state, setState] = useState<AppState>({ kind: "empty" });
  const inputRef = useRef<HTMLInputElement>(null);
  // Only the latest read may update the state; older replies are dropped.
  const readId = useRef(0);

  // Dev only: ?fixture=guitar_riff (or guitar_riff.flagged) renders a saved result.
  // import.meta.env.DEV is false in a production build, so this branch is removed.
  useEffect(() => {
    if (!import.meta.env.DEV) return;
    const name = new URLSearchParams(location.search).get("fixture");
    const load = import.meta.glob<AnalyzeResponse>("./fixtures/*.response.json", { import: "default" })[
      `./fixtures/${name}.response.json`
    ];
    // An empty file stands in for the image, so a correction here fails and says so.
    load?.().then((data) => setState({ kind: "result", data, file: new File([], data.filename), corrections: {} }));
  }, []);

  const previewUrl = state.kind === "reading" ? state.previewUrl : null;
  useEffect(() => () => { if (previewUrl) URL.revokeObjectURL(previewUrl); }, [previewUrl]);

  async function read(file: File) {
    const id = ++readId.current;
    try {
      checkFile(file);
      setState({ kind: "reading", filename: file.name, previewUrl: URL.createObjectURL(file) });
      const data = await analyze(file);
      if (id === readId.current) setState({ kind: "result", data, file, corrections: {} });
    } catch (e) {
      if (id !== readId.current) return;
      const { heading, body } = toError(e);
      setState({ kind: "error", filename: file.name, heading, body });
    }
  }

  async function loadSample(sampleId: string) {
    const id = ++readId.current;
    try {
      const file = await fetchSample(sampleId);
      if (id === readId.current) await read(file);
    } catch (e) {
      if (id !== readId.current) return;
      const { heading, body } = toError(e);
      setState({ kind: "error", filename: null, heading, body });
    }
  }

  // A correction posts the same file again with every correction. A new read in the
  // meantime wins; this reply is then dropped.
  async function correct(corrections: Corrections): Promise<boolean> {
    if (state.kind !== "result") return false;
    const { file } = state;
    const id = ++readId.current;
    try {
      const data = await analyze(file, corrections);
      if (id === readId.current) setState({ kind: "result", data, file, corrections });
      return true;
    } catch {
      return false;
    }
  }

  const choose = () => inputRef.current?.click();

  const filename =
    state.kind === "reading" || state.kind === "error" ? state.filename
    : state.kind === "result" ? state.data.filename
    : null;

  return (
    <div className="page">
      <input
        ref={inputRef}
        type="file"
        accept="image/png,image/jpeg"
        hidden
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (file) read(file);
        }}
      />
      <Header filename={filename} onReplace={choose} />

      {state.kind === "empty" && (
        <>
          <DropZone onFile={read} onChoose={choose} />
          <SampleLinks intro="Or try a sample:" onSample={loadSample} />
        </>
      )}

      {state.kind === "reading" && (
        <>
          <div className="reading">Reading {state.filename}…</div>
          <img className="preview" src={state.previewUrl} alt="The uploaded tab, shown faded while it is read" />
        </>
      )}

      {state.kind === "error" && (
        <>
          <Message heading={state.heading} body={state.body} onChoose={choose} />
          <SampleLinks intro="Samples:" onSample={loadSample} />
        </>
      )}

      {state.kind === "result" && <Result data={state.data} corrections={state.corrections} onCorrect={correct} />}

      <Footer />
    </div>
  );
}
