import { Phone, PhoneOff } from "lucide-react";
import { AcademicCallView } from "./academic-call-view";
import { AcademicReadPlayer } from "./academic-read-player";
import { callButtonLabel, stageCaption } from "./panel-stage-state";
import type { AcademicTutor } from "./use-academic-tutor";

/** Light placeholder shown at once; fades out when the 3D character is ready and stays if it cannot load. */
export const AvatarStagePoster = ({ tutor }: { tutor: AcademicTutor }) => (
  <div className={`academic-stage-poster${tutor.avatarReady ? " is-hidden" : ""}${tutor.avatarError ? " is-failed" : ""}`} aria-hidden="true">
    <img src="/manglara-poster.webp" alt="" width={560} height={450} decoding="async" fetchPriority="high" />
  </div>
);

/** Character-first controls under the avatar: call button, status line and, while reading, the player. */
export const AvatarStageControls = ({ tutor }: { tutor: AcademicTutor }) => {
  const { stageMode: mode } = tutor;
  const calling = mode === "call";
  const label = callButtonLabel(tutor.callActive);
  const caption = stageCaption({
    mode,
    connecting: tutor.connecting,
    speaking: tutor.speaking,
    muted: tutor.muted,
    avatarFailed: tutor.avatarError,
  });
  return (
    <div className="academic-stage-controls">
      <span role="status" aria-label="Estado del avatar" className="sr-only">
        {tutor.avatarReady ? "Avatar listo" : tutor.avatarError ? "Avatar no disponible" : "Cargando avatar"}
      </span>
      {mode !== "reading" && (
        <button
          type="button"
          className={`academic-call-btn${calling ? " is-hangup" : ""}`}
          aria-label={label}
          disabled={!tutor.academic || (tutor.connecting && !calling)}
          onClick={() => (calling ? tutor.endCall() : void tutor.startCall())}
        >
          {calling ? <PhoneOff size={20} aria-hidden="true" /> : <Phone size={20} aria-hidden="true" />}
          <span>{label}</span>
        </button>
      )}
      <p className="academic-stage-caption" aria-live="polite">{caption}</p>
      {tutor.readPlayer && <AcademicReadPlayer tutor={tutor} />}
      {calling && !tutor.showTranscript && <AcademicCallView tutor={tutor} />}
    </div>
  );
};
