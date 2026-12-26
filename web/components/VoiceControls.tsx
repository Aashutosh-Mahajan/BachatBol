import { t, type Lang } from "@/lib/copy";
import type { ClipPhase } from "@/lib/useVoiceClip";
import { formatTimer, MAX_VOICE_MS } from "@/lib/voice";

/** Consent, timer and microphone button for useVoiceClip. */
export function VoiceControls({
  lang,
  phase,
  elapsed,
  maxMs = MAX_VOICE_MS,
  consent,
  sending,
  onAllow,
  onStart,
  onStop,
}: {
  lang: Lang;
  phase: ClipPhase;
  elapsed: number;
  maxMs?: number;
  consent: string;
  sending: string;
  onAllow: () => Promise<void>;
  onStart: () => Promise<void>;
  onStop: (cancel: boolean) => void;
}) {
  return (
    <>
      {phase === "consent" ? (
        <div className="ask-consent">
          <p>{consent}</p>
          <button className="btn" type="button" onClick={() => void onAllow()}>
            {t(lang, "voiceAllow")}
          </button>
        </div>
      ) : null}
      {phase === "recording" ? (
        <p className="voice-timer" aria-live="polite">
          {t(lang, "voiceRecording")} {formatTimer(elapsed)} / {formatTimer(maxMs)}
        </p>
      ) : null}
      {phase === "sending" ? <p className="muted">{sending}</p> : null}
      <div className="voice-actions">
        {phase === "recording" ? (
          <>
            <button className="mic on" type="button" onClick={() => onStop(false)} aria-label={t(lang, "voiceStop")}>
              <MicIcon />
            </button>
            <button className="btn secondary" type="button" onClick={() => onStop(true)}>
              {t(lang, "voiceCancel")}
            </button>
          </>
        ) : (
          <button
            className="mic"
            type="button"
            onClick={() => void onStart()}
            disabled={phase === "sending"}
            aria-label={t(lang, "voiceStart")}
          >
            <MicIcon />
          </button>
        )}
      </div>
    </>
  );
}

function MicIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M6 11a6 6 0 0 0 12 0M12 17v4M9 21h6" />
    </svg>
  );
}
