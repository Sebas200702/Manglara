import { Pause, Play, SkipBack, SkipForward } from "lucide-react";
import type { KeyboardEvent } from "react";
import type { ReadPace } from "./read-aloud-controller";
import type { AcademicTutor } from "./use-academic-tutor";

const PACES: { value: ReadPace; label: string }[] = [
  { value: "slow", label: "Lenta" },
  { value: "normal", label: "Normal" },
  { value: "fast", label: "Rápida" },
];

/** Tarjeta de lectura en voz alta: progreso, párrafo anterior/siguiente y ritmo. */
export const AcademicReadPlayer = ({ tutor }: { tutor: AcademicTutor }) => {
  const { reading } = tutor;
  const playing = reading.status === "reading";
  const toggle = () => tutor.readControl(playing ? "pause" : "resume");
  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    const target = event.target as HTMLElement;
    if (target.closest("input, textarea, select")) return;
    if (event.key === "ArrowLeft") tutor.readControl("prev");
    else if (event.key === "ArrowRight") tutor.readControl("next");
    else if (event.key === " " && !target.closest("button")) toggle();
    else return;
    event.preventDefault();
  };
  const percent = reading.total ? Math.round(((reading.index + 1) / reading.total) * 100) : 0;
  return (
    <div className="academic-player" role="region" aria-label="Lectura en voz alta" tabIndex={0} onKeyDown={onKeyDown}>
      <div className="academic-player-top">
        <div>
          <b>{tutor.academic?.lessonTitle}</b>
          <small>Párrafo {reading.index + 1} de {reading.total}</small>
        </div>
      </div>
      <div className="academic-player-bar" role="progressbar" aria-label="Progreso de lectura" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
        <i style={{ width: `${percent}%` }} />
      </div>
      <div className="academic-player-controls">
        <button type="button" className="academic-player-btn" aria-label="Párrafo anterior" onClick={() => tutor.readControl("prev")}>
          <SkipBack size={22} aria-hidden="true" />
        </button>
        <button type="button" className="academic-player-btn academic-player-play" aria-label={playing ? "Pausar" : "Seguir leyendo"} onClick={toggle}>
          {playing ? <Pause size={22} aria-hidden="true" /> : <Play size={22} aria-hidden="true" />}
        </button>
        <button type="button" className="academic-player-btn" aria-label="Párrafo siguiente" onClick={() => tutor.readControl("next")}>
          <SkipForward size={22} aria-hidden="true" />
        </button>
      </div>
      <div className="academic-player-pace" role="group" aria-label="Velocidad de lectura">
        {PACES.map(({ value, label }) => (
          <button key={value} type="button" aria-pressed={reading.pace === value} onClick={() => tutor.setReadPace(value)}>
            {label}
          </button>
        ))}
      </div>
      <p className="academic-player-hint">¿Dudas? Escribe o habla y la lectura se pausa sola.</p>
    </div>
  );
};
