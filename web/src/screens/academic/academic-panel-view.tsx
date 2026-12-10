import { ArrowUp, BookOpen, Lightbulb, Mic, Sparkles, Volume2 } from "lucide-react";
import { useState } from "react";
import { academicSuggestions, type SuggestionId } from "./academic-suggestions";
import { AcademicMessageTyping } from "./academic-message-typing";
import type { AcademicTutor } from "./use-academic-tutor";

const ICONS = { read: Volume2, summary: Sparkles, example: Lightbulb } as const;

/** Conversación plana del panel acoplado: sin cabecera propia, la del aula manda. */
export const AcademicPanelView = ({ tutor }: { tutor: AcademicTutor }) => {
  const [draft, setDraft] = useState("");
  const busy = tutor.connecting || tutor.responding || (tutor.speaking && !tutor.readActive);
  const canType = Boolean(tutor.academic) && !busy;
  const choose = (id: SuggestionId, label: string) => {
    if (id === "read") tutor.requestRead();
    else tutor.ask(label);
  };
  // In a call the stage owns the screen (avatar, "Colgar", live caption); the thread is the "Ver transcripción" view.
  if (tutor.callActive && !tutor.showTranscript) return null;
  return (
    <section aria-label="Conversación" className="academic-conversation academic-panel-conversation">
      {tutor.callActive && (
        <div className="academic-call-bar">
          <button type="button" onClick={() => tutor.setShowTranscript(false)}>Volver a la llamada</button>
        </div>
      )}
      <p className="academic-context-pill">
        <BookOpen size={14} aria-hidden="true" />
        <span>Leyendo:</span>{" "}
        <b>{tutor.academic?.lessonTitle ?? "…"}</b>
      </p>
      <div ref={tutor.conversation} role="log" aria-label="Mensajes de tutoría" aria-live="polite" className="academic-messages">
        {tutor.messages.length === 0 && (
          <div className="academic-empty">
            <h3>Las buenas preguntas abren caminos.</h3>
            <p>Pregúntame lo que quieras de esta página. Puedes escribir o hablarme.</p>
            <div className="academic-suggestions">
              {academicSuggestions(tutor.readable).map(({ id, label }) => {
                const Icon = ICONS[id];
                return (
                  <button key={id} type="button" className="academic-chip" disabled={!canType} onClick={() => choose(id, label)}>
                    <Icon size={18} aria-hidden="true" />
                    {label}
                  </button>
                );
              })}
            </div>
          </div>
        )}
        {tutor.messages.map((message, i) => (
          <div key={`${i}-${message.role}`} className={`academic-message ${message.role === "user" ? "academic-message-user" : ""}`}>
            <strong className="sr-only">{message.role === "user" ? "Tú" : "Manglara"}:</strong>
            <p>{message.text}</p>
          </div>
        ))}
        <AcademicMessageTyping visible={tutor.typing} />
      </div>
      <div className="academic-composer-area">
        <form
          className="academic-composer"
          onSubmit={(event) => {
            event.preventDefault();
            if (draft.trim() && tutor.ask(draft)) setDraft("");
          }}
        >
          <label htmlFor="academic-message" className="sr-only">Tu pregunta</label>
          <input
            id="academic-message"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            maxLength={4000}
            disabled={!canType}
            placeholder="Escribe tu pregunta…"
          />
          <button
            type="button"
            className="academic-mic"
            aria-label="Hablar con Manglara"
            disabled={!tutor.academic || tutor.connecting || tutor.callActive}
            onClick={() => { void tutor.startCall(); }}
          >
            <Mic size={20} aria-hidden="true" />
          </button>
          <button type="submit" className="academic-send" aria-label="Enviar" disabled={!canType || !draft.trim()}>
            <ArrowUp size={20} aria-hidden="true" />
          </button>
        </form>
        <div className="academic-footnote">
          <span>Manglara puede equivocarse.</span>
          <details className="academic-help">
            <summary>Sobre esta práctica</summary>
            <p>
              Practica esta lección y entrega evidencia en Moodle. La conversación no asigna notas ni se guarda al
              cerrar. En modo texto el micrófono permanece apagado. Sin cámara.
            </p>
          </details>
        </div>
      </div>
    </section>
  );
};
