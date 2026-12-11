"use client";

import "@stream-io/video-react-sdk/dist/css/styles.css";
import "./room.css";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  CallingState,
  CancelCallButton,
  hasScreenShare,
  OwnCapability,
  PaginatedGridLayout,
  ReactionsButton,
  SpeakerLayout,
  StreamCall,
  StreamTheme,
  StreamVideo,
  StreamVideoClient,
  ToggleAudioPublishingButton,
  ToggleVideoPublishingButton,
  useCallStateHooks,
  useParticipantViewContext,
  type Call,
  type StreamVideoParticipant,
} from "@stream-io/video-react-sdk";
import {
  Captions as CaptionsIcon,
  Hand,
  Lightbulb,
  Mic,
  MicOff,
  MonitorOff,
  MonitorUp,
  Users,
  Video,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/app/states";
import type { RoomCredentials } from "../meeting-room-service";
import { PiAvatar } from "./pi-avatar";
import { toRomanUrdu } from "./roman-urdu";
import {
  CopilotPanel,
  LiveCaptions,
  useRoomLive,
  type LiveState,
} from "./live-view";
import { PiFloat } from "./pi-float";
import { BlurButton, NoiseButton, QualityProviders } from "./quality-controls";
import {
  PiEye,
  PiPhaseBadge,
  phaseText,
  usePiAgent,
  usePiPhase,
  usePiScreen,
  type PiScreen,
} from "./pi-screen-watch";
import { SpriteAgent, LIVE_AGENTS } from "../agents/live/sprite-agent";
import { useVoiceShape } from "../agents/live/voice-shape";
import { ScreenCompanion } from "../agents/live/screen-companion";

/**
 * The call itself. Loaded only on a room page (it carries the video SDK, about 4 MB unpacked), and
 * only in the browser. The person has already agreed on the page that shows this: nothing here asks
 * for the camera or microphone until they press Join. pi is shown as present, and the live captions
 * are for the people in the room; the transcript that is kept comes from the server after the call.
 */

/** Tells the page when the call closed under the person (the host ended it or removed them). */
function EndWatch({ onClosed }: { onClosed: () => void }) {
  const { useCallCallingState } = useCallStateHooks();
  const state = useCallCallingState();
  useEffect(() => {
    if (state === CallingState.LEFT) onClosed();
  }, [state, onClosed]);
  return null;
}

/** The agent's id in the room (the server's `AGENT_USER`): never a staff or guest id. */
const PI_USER = "pi_agent";

/** What a tile shows while a person's camera is off: pi gets its own face that pulses while it talks. */
function Face({ participant }: { participant: StreamVideoParticipant }) {
  const isPi = participant.userId === PI_USER;
  const screen = usePiScreen();
  const agentKey = usePiAgent();
  const phase = usePiPhase();
  const voice = useVoiceShape(isPi ? participant.audioStream : null);
  const initials = (participant.name || participant.userId || "?")
    .trim()
    .slice(0, 2)
    .toUpperCase();
  return (
    <div className="flex size-full flex-col items-center justify-center gap-3 bg-surface-muted">
      <div className="relative">
        {participant.isSpeaking && (
          <span
            aria-hidden
            className="absolute -inset-3 animate-ping rounded-full bg-primary/25"
          />
        )}
        {isPi && LIVE_AGENTS.has(agentKey) ? (
          <div className="relative">
            <SpriteAgent
              agentKey={agentKey}
              level={participant.audioLevel ?? 0}
              voice={voice}
              speaking={participant.isSpeaking}
              listening={!participant.isSpeaking}
              screen={screen.state}
              size={176}
              label="pi, an AI agent"
              className={`rounded-3xl ring-4 ${
                participant.isSpeaking ? "ring-primary" : "ring-transparent"
              }`}
            />
            <PiEye state={screen.state} />
          </div>
        ) : isPi ? (
          <div
            className={`relative flex size-28 items-center justify-center rounded-full bg-surface ring-4 transition-transform ${
              participant.isSpeaking
                ? "scale-105 ring-primary"
                : "ring-transparent"
            }`}
          >
            <PiAvatar
              expression={participant.isSpeaking ? "greet" : "rest"}
              size={84}
              className={participant.isSpeaking ? "animate-pulse" : ""}
            />
            <PiEye state={screen.state} />
          </div>
        ) : (
          <div
            className={`relative flex size-20 items-center justify-center rounded-full bg-muted text-xl font-semibold text-foreground ring-4 ${
              participant.isSpeaking ? "ring-primary" : "ring-transparent"
            }`}
          >
            {initials}
          </div>
        )}
      </div>
      {isPi && (
        <PiPhaseBadge phase={participant.isSpeaking ? "speaking" : phase} />
      )}
    </div>
  );
}

/** The agent's cut-out character at the corner of the stage while a screen is shared. */
function Companion() {
  const { useParticipants } = useCallStateHooks();
  const pi = useParticipants().find((p) => p.userId === PI_USER);
  const screen = usePiScreen();
  const agentKey = usePiAgent();
  const voice = useVoiceShape(pi?.audioStream);
  return (
    <ScreenCompanion
      voice={voice}
      agentKey={agentKey}
      state={screen.state}
      level={pi?.audioLevel ?? 0}
      speaking={pi?.isSpeaking ?? false}
    />
  );
}

/** A raised hand: the video service's hand reaction (found live: its type is a plain "reaction"
 *  and the hand is in its emoji code, so the room bar never showed who had a hand up). */
function isRaisedHand(
  reaction: { type?: string; emoji_code?: string } | undefined,
): boolean {
  return (
    reaction?.type === "raise-hand" ||
    reaction?.emoji_code === ":raise-hand:" ||
    reaction?.emoji_code === ":raised_hand:"
  );
}

/** Live timer, how many people are here, and what pi is doing right now. */
function RoomBar() {
  const { useParticipants, useIsCallRecordingInProgress } = useCallStateHooks();
  const participants = useParticipants();
  const recording = useIsCallRecordingInProgress();
  const pi = participants.find((p) => p.userId === PI_USER);
  const people = participants.filter((p) => p.userId !== PI_USER).length;
  const phase = usePiPhase();
  // who has a hand up (the video service shows a raised hand for a few seconds, and the tile
  // shows it too; this keeps the name in the bar for the people who are not looking at the tile)
  const hands = participants
    .filter((p) => p.userId !== PI_USER && isRaisedHand(p.reaction))
    .map((p) => p.name || "Someone");
  const [secs, setSecs] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setSecs((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, []);
  const clock = `${String(Math.floor(secs / 60)).padStart(2, "0")}:${String(secs % 60).padStart(2, "0")}`;
  const piText = !pi
    ? "pi writes the transcript"
    : phaseText(pi.isSpeaking ? "speaking" : phase);
  return (
    <div className="pi-room__chips">
      <span className="pi-chip">
        <span
          aria-hidden
          className="size-2 rounded-full bg-red-500 motion-safe:animate-pulse"
        />
        {clock}
      </span>
      {recording && (
        <span role="status" className="pi-chip pi-chip--rec">
          <span aria-hidden className="size-2 rounded-full bg-white" /> REC
          <span className="hidden sm:inline">: this call is recorded</span>
        </span>
      )}
      <span className="pi-chip">
        <Users className="size-3.5" aria-hidden /> {people}
        <span className="sr-only sm:not-sr-only">
          {people === 1 ? "person" : "people"}
        </span>
      </span>
      {hands.length > 0 && (
        <span role="status" className="pi-chip pi-chip--hand">
          <Hand className="size-3.5" aria-hidden /> {hands.join(", ")}
          <span className="hidden sm:inline"> raised a hand</span>
        </span>
      )}
      <ScreenChip />
      <span
        aria-live="polite"
        className={`pi-chip ${pi?.isSpeaking ? "pi-chip--active" : ""}`}
      >
        <PiAvatar expression="micro" size={16} decorative /> {piText} (AI)
      </span>
    </div>
  );
}

/** One short chip while a screen is shared: what pi can see of it. */
function ScreenChip() {
  const { state, sharing } = usePiScreen();
  if (!sharing) return null;
  const text: Record<string, string> = {
    none: "Screen shared",
    looking: "pi is looking at the screen…",
    seeing: "pi can see the screen",
    missing: "pi has not got the screen yet",
  };
  return (
    <span
      role="status"
      className={`pi-chip ${state === "missing" ? "pi-chip--hand" : ""}`}
    >
      <MonitorUp className="size-3.5" aria-hidden /> {text[state] ?? text.none}
    </span>
  );
}

/** Share your screen: one clear button, a banner while sharing, and plain words when it cannot work. */
function ShareScreen({ onError }: { onError: (message: string) => void }) {
  const { useScreenShareState, useHasPermissions, useParticipants } =
    useCallStateHooks();
  const { screenShare, isMute } = useScreenShareState();
  const allowed = useHasPermissions(OwnCapability.SCREENSHARE);
  const other = useParticipants().find(
    (p) => hasScreenShare(p) && !p.isLocalParticipant,
  );
  const supported =
    typeof navigator !== "undefined" &&
    typeof navigator.mediaDevices?.getDisplayMedia === "function";
  const sharing = !isMute;
  // One screen at a time: while someone else shares, this button waits (it never takes over).
  const blocked = !sharing && Boolean(other);
  const disabled = !supported || !allowed || blocked;
  async function toggle() {
    onError("");
    try {
      await screenShare.toggle();
    } catch (e) {
      const name = (e as { name?: string })?.name;
      onError(
        name === "NotAllowedError"
          ? "Screen sharing was cancelled or not allowed. Press Share again and choose a screen or window."
          : "Could not share your screen. Try again.",
      );
    }
  }
  return (
    <button
      type="button"
      onClick={() => void toggle()}
      disabled={disabled}
      aria-pressed={sharing}
      title={
        !supported
          ? "Screen sharing is not available in this browser or on this device (phones usually cannot share a screen)."
          : !allowed
            ? "You are not allowed to share your screen in this room."
            : blocked
              ? `${other?.name || "Someone"} is sharing a screen. Ask them to stop first.`
              : sharing
                ? "Stop sharing your screen"
                : "Share your screen"
      }
      aria-label={sharing ? "Stop sharing your screen" : "Share your screen"}
      className="pi-round"
    >
      {sharing ? (
        <MonitorOff className="size-5" aria-hidden />
      ) : (
        <MonitorUp className="size-5" aria-hidden />
      )}
    </button>
  );
}

/** Words for the share banner, by what pi reports (`pi_screen`): never claims pi cannot see a
 *  screen it is reading, and never claims it can when the screen did not reach it. */
export function sharingText(who: string, pi: PiScreen): string {
  const lead =
    who === "You"
      ? "You are sharing your screen."
      : `${who} is sharing a screen.`;
  if (pi === "looking" || pi === "seeing")
    return `${lead} Everyone in the room, and pi, can see it. pi keeps only a short note with private details removed, never the picture.`;
  if (pi === "missing")
    return `${lead} Everyone in the room can see it, but pi has not received it.`;
  return `${lead} Everyone in the room can see it.`;
}

function SharingBanner() {
  const { useScreenShareState, useParticipants } = useCallStateHooks();
  const { screenShare } = useScreenShareState();
  const sharer = useParticipants().find((p) => hasScreenShare(p));
  const { state } = usePiScreen();
  if (!sharer) return null;
  const mine = Boolean(sharer.isLocalParticipant);
  const who = mine ? "You" : sharer.name || "Someone";
  return (
    <div role="status" className="pi-chip pi-chip--active pi-share-banner">
      <MonitorUp className="size-3.5 shrink-0" aria-hidden />
      <span>{sharingText(who, state)}</span>
      {mine && (
        <button
          type="button"
          className="pi-share-banner__stop"
          onClick={() => void screenShare.disable()}
        >
          Stop sharing
        </button>
      )}
    </div>
  );
}

function Captions() {
  const { useCallClosedCaptions } = useCallStateHooks();
  const captions = useCallClosedCaptions() as unknown as Array<{
    text?: string;
    speaker_id?: string;
    user?: { name?: string; id?: string };
  }>;
  const lines = captions.slice(-2).filter((c) => c.text);
  return (
    <div aria-live="polite" className="min-h-12 px-3 py-2.5">
      {lines.length === 0 ? (
        <span className="text-[var(--room-muted)]">
          Captions appear here while people speak.
        </span>
      ) : (
        lines.map((c, i) => (
          <p key={i} className="leading-snug">
            <span className="mr-1.5 inline-block rounded-full bg-white/15 px-2 py-0.5 text-xs font-medium text-white">
              {c.user?.name || c.user?.id || c.speaker_id || "Speaker"}
            </span>
            {toRomanUrdu(c.text ?? "")}
          </p>
        ))
      )}
    </div>
  );
}

type MicState = "idle" | "asking" | "ok" | "blocked" | "missing";

/**
 * A microphone check before joining, started only by a button press (the person has agreed to the
 * room, but nothing asks for the microphone until they choose to test it or join). It shows a level
 * bar so "nobody can hear me" is found before the call, not during it. Nothing is recorded or sent:
 * the sound is measured in the browser and dropped when the check stops.
 */
function useMicCheck() {
  const [state, setState] = useState<MicState>("idle");
  const [level, setLevel] = useState(0);
  const [heard, setHeard] = useState(false);
  const stopper = useRef<() => void>(() => undefined);
  const stop = useCallback(() => stopper.current(), []);
  const start = useCallback(async () => {
    stopper.current();
    setState("asking");
    setHeard(false);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const context = new AudioContext();
      const analyser = context.createAnalyser();
      analyser.fftSize = 512;
      context.createMediaStreamSource(stream).connect(analyser);
      const data = new Uint8Array(analyser.fftSize);
      let alive = true;
      let frame = 0;
      const tick = () => {
        if (!alive) return;
        analyser.getByteTimeDomainData(data);
        let sum = 0;
        for (const v of data) {
          const d = (v - 128) / 128;
          sum += d * d;
        }
        const now = Math.min(1, Math.sqrt(sum / data.length) * 6);
        setLevel(now);
        if (now > 0.12) setHeard(true);
        frame = requestAnimationFrame(tick);
      };
      tick();
      setState("ok");
      stopper.current = () => {
        alive = false;
        cancelAnimationFrame(frame);
        stream.getTracks().forEach((t) => t.stop());
        void context.close().catch(() => undefined);
        stopper.current = () => undefined;
        setLevel(0);
      };
    } catch (e) {
      const name = (e as { name?: string })?.name;
      setState(name === "NotFoundError" ? "missing" : "blocked");
    }
  }, []);
  useEffect(() => () => stopper.current(), []);
  return { state, level, heard, start, stop };
}

function micMessage(state: MicState, heard: boolean): string {
  switch (state) {
    case "asking":
      return "Your browser is asking for permission. Press Allow.";
    case "ok":
      return heard
        ? "I can hear you. The microphone works."
        : "Say a few words: the bar should move.";
    case "blocked":
      return "The microphone is blocked. Click the lock icon next to the address, allow Microphone, then press Test again. You can still join and listen.";
    case "missing":
      return "No microphone was found. You can still join and listen.";
    default:
      return "Press Test, then say a few words. The bar should move.";
  }
}

/** A camera check before joining: a mirrored preview, started only by a button press and stopped
 *  before the call (the call turns the camera on only if the person does). Nothing is sent. */
function CameraPreview({ disabled }: { disabled: boolean }) {
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const [state, setState] = useState<"off" | "asking" | "on" | "blocked">(
    "off",
  );
  const stop = useCallback(() => {
    stream.current?.getTracks().forEach((t) => t.stop());
    stream.current = null;
    setState("off");
  }, []);
  useEffect(
    () => () => stream.current?.getTracks().forEach((t) => t.stop()),
    [],
  );
  async function start() {
    setState("asking");
    try {
      const media = await navigator.mediaDevices.getUserMedia({ video: true });
      stream.current = media;
      setState("on");
      requestAnimationFrame(() => {
        if (video.current) video.current.srcObject = media;
      });
    } catch {
      setState("blocked");
    }
  }
  return (
    <div className="pi-room space-y-2">
      <div className="pi-lobby__preview">
        {state === "on" ? (
          <video
            ref={video}
            autoPlay
            muted
            playsInline
            aria-label="Your camera preview"
          />
        ) : (
          <div className="flex size-full flex-col items-center justify-center gap-2 p-4 text-center text-sm text-[var(--room-muted)]">
            <Video className="size-8" aria-hidden />
            {state === "blocked"
              ? "The camera is blocked or missing. You can still join with your voice."
              : "Your camera is off. Test it if you want people to see you."}
          </div>
        )}
      </div>
      <Button
        size="sm"
        variant="secondary"
        disabled={disabled || state === "asking"}
        onClick={() => (state === "on" ? stop() : void start())}
      >
        <Video /> {state === "on" ? "Turn the preview off" : "Test my camera"}
      </Button>
    </div>
  );
}

/** The step before the call: a camera and microphone check, then one clear Join button. */
function Lobby({
  joining,
  error,
  onJoin,
}: {
  joining: boolean;
  error: string;
  onJoin: () => void;
}) {
  const mic = useMicCheck();
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <PiAvatar expression="rest" size={44} decorative />
        <div className="min-w-0">
          <p className="text-sm font-semibold">Ready to join?</p>
          <p className="text-xs text-muted-foreground">
            Check your microphone first, so people can hear you.
          </p>
        </div>
      </div>
      <CameraPreview disabled={joining} />
      <div className="space-y-2.5 rounded-xl border border-border bg-surface-muted p-3">
        <div className="flex items-center justify-between gap-2">
          <span className="flex items-center gap-2 text-sm font-medium">
            <Mic className="size-4" aria-hidden /> Microphone
          </span>
          <Button
            size="sm"
            variant="secondary"
            disabled={joining || mic.state === "asking"}
            onClick={() => void mic.start()}
          >
            {mic.state === "ok" ? "Test again" : "Test my microphone"}
          </Button>
        </div>
        <div
          className="h-2.5 overflow-hidden rounded-full border border-border bg-surface"
          role="meter"
          aria-label="Microphone level"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(mic.level * 100)}
        >
          <div
            className={`h-full rounded-full transition-[width] duration-75 ${
              mic.heard ? "bg-success" : "bg-primary"
            }`}
            style={{ width: `${Math.round(mic.level * 100)}%` }}
          />
        </div>
        <p
          aria-live="polite"
          className={`text-xs ${
            mic.state === "blocked" || mic.state === "missing"
              ? "text-warning"
              : "text-muted-foreground"
          }`}
        >
          {micMessage(mic.state, mic.heard)}
        </p>
      </div>
      {error && <Notice tone="danger">{error}</Notice>}
      <div className="space-y-2">
        <Button
          className="h-11 w-full text-base"
          onClick={() => {
            mic.stop();
            onJoin();
          }}
          loading={joining}
          disabled={joining}
        >
          <Video /> {error ? "Try again" : "Join the room"}
        </Button>
        <p className="text-center text-xs text-muted-foreground">
          pi (AI) is in this room and writes a transcript. It may speak if the
          host allows it, and says it is an AI first.
        </p>
      </div>
    </div>
  );
}

/** A control with its name under it (the name is hidden on a phone, where the button keeps its
 *  accessible name instead). */
function Control({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="str-video__call-controls pi-control">
      {children}
      <span className="pi-control__label">{label}</span>
    </div>
  );
}

function ToggleRound({
  label,
  pressed,
  onClick,
  children,
}: {
  label: string;
  pressed: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      className="pi-round"
      aria-pressed={pressed}
      aria-label={label}
      title={label}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

function Dock({
  onLeave,
  onError,
  captionsOn,
  onCaptions,
  copilot,
  copilotOn,
  onCopilot,
}: {
  onLeave: () => void;
  onError: (message: string) => void;
  captionsOn: boolean;
  onCaptions: () => void;
  copilot: boolean;
  copilotOn: boolean;
  onCopilot: () => void;
}) {
  const { useScreenShareState } = useCallStateHooks();
  const { isMute } = useScreenShareState();
  return (
    <div className="pi-room__dock">
      <div
        className="pi-room__dock-inner"
        role="toolbar"
        aria-label="Call controls"
      >
        <Control label="Mic">
          <ToggleAudioPublishingButton />
        </Control>
        <Control label="Camera">
          <ToggleVideoPublishingButton />
        </Control>
        <Control label="React">
          <ReactionsButton />
        </Control>
        <Control label={isMute ? "Share" : "Stop"}>
          <ShareScreen onError={onError} />
        </Control>
        <Control label="Captions">
          <ToggleRound
            label={captionsOn ? "Hide captions" : "Show captions"}
            pressed={captionsOn}
            onClick={onCaptions}
          >
            <CaptionsIcon className="size-5" aria-hidden />
          </ToggleRound>
        </Control>
        {copilot && (
          <Control label="Copilot">
            <ToggleRound
              label={copilotOn ? "Hide pi copilot" : "Show pi copilot"}
              pressed={copilotOn}
              onClick={onCopilot}
            >
              <Lightbulb className="size-5" aria-hidden />
            </ToggleRound>
          </Control>
        )}
        <Control label="Look">
          <BlurButton />
        </Control>
        <Control label="Sound">
          <NoiseButton />
        </Control>
        <Control label="Leave">
          <span className="[&_.str-video__call-controls__button]:!bg-[#d92d20] [&_.str-video__call-controls__button]:!text-white">
            <CancelCallButton onLeave={onLeave} />
          </span>
        </Control>
      </div>
    </div>
  );
}

/** What the floating window shows the person who is sharing: pi's face, what it is doing, and the
 *  latest words. It is drawn here (inside the call) and shown there, so it has the call's state. */
function PiFloatBody({ state }: { state: LiveState }) {
  const { useParticipants } = useCallStateHooks();
  const pi = useParticipants().find((p) => p.userId === PI_USER);
  const agentKey = usePiAgent();
  const phase = usePiPhase();
  const voice = useVoiceShape(pi?.audioStream);
  const speaking = pi?.isSpeaking ?? false;
  const lines = state.lines.slice(-2);
  return (
    <div className="flex min-h-screen w-full flex-col items-center justify-center gap-3 bg-surface p-3 text-foreground">
      {LIVE_AGENTS.has(agentKey) ? (
        <SpriteAgent
          agentKey={agentKey}
          level={pi?.audioLevel ?? 0}
          voice={voice}
          speaking={speaking}
          listening={!speaking}
          screen="none"
          size={150}
          label="pi, an AI agent"
          className="rounded-3xl"
        />
      ) : (
        <PiAvatar expression={speaking ? "greet" : "rest"} size={96} />
      )}
      <PiPhaseBadge phase={speaking ? "speaking" : phase} />
      <div
        aria-live="polite"
        className="w-full space-y-1 text-center text-sm leading-snug"
      >
        {lines.map((line) => (
          <p key={line.n}>
            <span className="font-medium">
              {line.role === "pi" ? "pi" : line.name || "Speaker"}:{" "}
            </span>
            {line.text}
          </p>
        ))}
      </div>
    </div>
  );
}

/** Tile label (bottom-left, one pill), raised hand (top-right) and mic state. It replaces the SDK's
 *  own label, which sat over the footer of pi's slides and collided with its "..." menu. */
function TileUI() {
  const { participant } = useParticipantViewContext();
  const isPi = participant.userId === PI_USER;
  const muted = !participant.publishedTracks.includes(1); // 1 = audio
  const name = isPi
    ? "pi"
    : participant.name || participant.userId || "Participant";
  return (
    <>
      {isRaisedHand(participant.reaction) && (
        <span
          className="pi-tile__hand"
          role="img"
          aria-label={`${name} raised a hand`}
        >
          <Hand className="size-4" aria-hidden />
        </span>
      )}
      {/* while pi shows slides its tile is the slide: a label would sit on the slide's own footer
          (the "pi (AI)" chip over the stage names it instead) */}
      {!(isPi && participant.videoStream) && (
        <div className="pi-tile__label">
          {muted && !isPi && (
            <MicOff className="size-3.5 shrink-0" aria-label="Muted" />
          )}
          <span className="pi-tile__name">{name}</span>
          {isPi && <span className="pi-tile__ai">AI</span>}
        </div>
      )}
    </>
  );
}

/** Speaker layout while someone shares a screen or pi shows slides, a grid otherwise. */
function StageLayout() {
  const { useParticipants, useHasOngoingScreenShare } = useCallStateHooks();
  const sharing = useHasOngoingScreenShare();
  const pi = useParticipants().find((p) => p.userId === PI_USER);
  const slides = Boolean(pi?.videoStream);
  const wide =
    typeof window !== "undefined" &&
    window.matchMedia("(min-width: 1024px)").matches;
  if (sharing || slides)
    return (
      <SpeakerLayout
        participantsBarPosition={wide ? "right" : "bottom"}
        VideoPlaceholder={Face}
        ParticipantViewUISpotlight={TileUI}
        ParticipantViewUIBar={TileUI}
      />
    );
  return (
    <PaginatedGridLayout
      groupSize={9}
      VideoPlaceholder={Face}
      ParticipantViewUI={TileUI}
    />
  );
}

/** What happens to the picture: said plainly, and true for a recorded call too (the video service
 *  says when the recording is running). */
function CallFootnote() {
  const { useIsCallRecordingInProgress } = useCallStateHooks();
  return useIsCallRecordingInProgress()
    ? "This call is being recorded (video and audio) for the host's team."
    : "Video is not recorded.";
}

export function MeetingRoomCall({
  credentials,
  onLeft,
}: {
  credentials: RoomCredentials;
  // `ended` when the call closed under them (the host ended it or removed them)
  onLeft: (reason?: "ended") => void;
}) {
  const [live, setLive] = useState<{
    client: StreamVideoClient;
    call: Call;
  } | null>(null);
  const [joining, setJoining] = useState(false);
  const [error, setError] = useState("");
  const kept = useRef<{ client: StreamVideoClient; call: Call } | null>(null);
  const left = useRef(false);

  // the client is made only when the person presses Join, and closed when this page goes away
  useEffect(
    () => () => {
      const s = kept.current;
      kept.current = null;
      if (!s) return;
      void s.call.leave().catch(() => undefined);
      void s.client.disconnectUser().catch(() => undefined);
    },
    [],
  );

  async function join() {
    setJoining(true);
    setError("");
    const client = new StreamVideoClient({
      apiKey: credentials.api_key,
      user: { id: credentials.user_id, name: credentials.name },
      token: credentials.token,
    });
    const call = client.call(credentials.call_type, credentials.call_id);
    kept.current = { client, call };
    try {
      await call.join();
      try {
        await call.microphone.enable();
      } catch {
        setError(
          "The browser did not allow the microphone. Allow it for this page to be heard.",
        );
      }
      setLive({ client, call });
    } catch {
      kept.current = null;
      void client.disconnectUser().catch(() => undefined);
      setError(
        "Could not join the room. It may have ended, or the connection failed. Try again.",
      );
    } finally {
      setJoining(false);
    }
  }

  function leave(reason?: "ended") {
    if (left.current) return;
    left.current = true;
    onLeft(reason);
  }

  if (!live) {
    return <Lobby joining={joining} error={error} onJoin={() => void join()} />;
  }
  return (
    <StreamVideo client={live.client}>
      <StreamCall call={live.call}>
        <StreamTheme>
          <QualityProviders>
            <InCall
              error={error}
              onError={setError}
              onLeave={() => leave()}
              onEnded={() => leave("ended")}
            />
          </QualityProviders>
        </StreamTheme>
      </StreamCall>
    </StreamVideo>
  );
}

/** The room itself: the stage (people, slides or a shared screen, with the status chips over its
 *  top edge and the captions over its foot), the control bar, and a drawer for pi's tips. */
function InCall({
  error,
  onError,
  onLeave,
  onEnded,
}: {
  error: string;
  onError: (message: string) => void;
  onLeave: () => void;
  onEnded: () => void;
}) {
  const state = useRoomLive();
  const agentKey = usePiAgent();
  const [captionsOn, setCaptionsOn] = useState(true);
  const [copilotOn, setCopilotOn] = useState(false);
  return (
    <div className="pi-room space-y-3">
      <SharingBanner />
      {error && <Notice tone="danger">{error}</Notice>}
      <div className="pi-room__stage">
        <div className="pi-room__layout">
          <StageLayout />
        </div>
        <RoomBar />
        <Companion />
        {captionsOn && (
          <div className="pi-room__captions">
            <LiveCaptions
              state={state}
              fallback={<Captions />}
              stage
              agentKey={agentKey}
            />
          </div>
        )}
        {copilotOn && state.copilot && (
          <aside className="pi-room__drawer">
            <CopilotPanel state={state} stage />
          </aside>
        )}
      </div>
      <PiFloat>
        <PiFloatBody state={state} />
      </PiFloat>
      <Dock
        onLeave={onLeave}
        onError={onError}
        captionsOn={captionsOn}
        onCaptions={() => setCaptionsOn((v) => !v)}
        copilot={state.copilot}
        copilotOn={copilotOn}
        onCopilot={() => setCopilotOn((v) => !v)}
      />
      <p className="text-center text-xs text-muted-foreground">
        pi (AI) is writing a transcript of this call. Your camera and screen
        stay off until you turn them on. <CallFootnote />
      </p>
      <EndWatch onClosed={onEnded} />
    </div>
  );
}
