import type { AcademicTutor } from "./use-academic-tutor";

/** Estado de llamada: el avatar y "Colgar" viven en el escenario; aquí van subtítulo en vivo, silencio y transcripción. */
export const AcademicCallView = ({ tutor }: { tutor: AcademicTutor }) => (
  <section aria-label="Llamada con Manglara" className="academic-call">
    <div className={`academic-call-wave${tutor.speaking ? " is-speaking" : ""}`} aria-hidden="true">
      <i /><i /><i /><i /><i />
    </div>
    {tutor.caption && !tutor.muted && (
      <p className="academic-call-caption" role="status" aria-live="polite">{tutor.caption}</p>
    )}
    <div className="academic-call-controls">
      <button type="button" className="academic-call-mute" aria-pressed={tutor.muted} onClick={tutor.toggleMute}>
        {tutor.muted ? "Activar micrófono" : "Silenciar"}
      </button>
    </div>
    <button type="button" className="academic-call-link" onClick={() => tutor.setShowTranscript(true)}>
      Ver transcripción
    </button>
  </section>
);
