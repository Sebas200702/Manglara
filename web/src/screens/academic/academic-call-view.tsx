import type { AcademicTutor } from "./use-academic-tutor";

/** Estado de llamada: el avatar grande vive en el escenario; aquí van subtítulo y controles. */
export const AcademicCallView = ({ tutor }: { tutor: AcademicTutor }) => (
  <section aria-label="Llamada con Manglara" className="academic-conversation academic-panel-conversation academic-call">
    <div className={`academic-call-wave${tutor.speaking ? " is-speaking" : ""}`} aria-hidden="true">
      <i /><i /><i /><i /><i />
    </div>
    <p className="academic-call-caption" role="status" aria-live="polite">
      {tutor.caption || (tutor.muted ? "Micrófono silenciado." : "Te escucho…")}
    </p>
    <div className="academic-call-controls">
      <button type="button" className="academic-call-mute" aria-pressed={tutor.muted} onClick={tutor.toggleMute}>
        {tutor.muted ? "Activar micrófono" : "Silenciar"}
      </button>
      <button type="button" className="academic-call-end" onClick={tutor.endCall}>Terminar llamada</button>
    </div>
    <button type="button" className="academic-call-link" onClick={() => tutor.setShowTranscript(true)}>
      Ver transcripción
    </button>
  </section>
);
