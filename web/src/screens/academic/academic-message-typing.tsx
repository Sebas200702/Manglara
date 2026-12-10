const DOTS_CSS = `
.academic-message-typing { display: flex; gap: 4px; align-items: center; width: fit-content; }
.academic-typing-dot { width: 6px; height: 6px; border-radius: 50%; background: currentColor; opacity: .35; animation: academic-typing 1s infinite ease-in-out; }
.academic-typing-dot:nth-child(2) { animation-delay: .15s; }
.academic-typing-dot:nth-child(3) { animation-delay: .3s; }
@keyframes academic-typing { 0%, 80%, 100% { opacity: .35; } 40% { opacity: 1; } }
@media (prefers-reduced-motion: reduce) { .academic-typing-dot { animation: none; opacity: .7; } }
`

/** Indicador "escribiendo" de la tutora: visible hasta que llega el primer fragmento de la respuesta. */
export const AcademicMessageTyping = ({ visible }: { visible: boolean }) => {
  if (!visible) return null
  return (
    <div className="academic-message academic-message-typing" role="status" aria-label="Manglara está escribiendo">
      <style>{DOTS_CSS}</style>
      <span className="academic-typing-dot" aria-hidden="true" />
      <span className="academic-typing-dot" aria-hidden="true" />
      <span className="academic-typing-dot" aria-hidden="true" />
    </div>
  )
}
