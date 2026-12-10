export type SuggestionId = 'read' | 'summary' | 'example'

export interface Suggestion {
  id: SuggestionId
  label: string
}

/** Sugerencias fijas del estado vacío; la lectura solo se ofrece si el aula dice que la página es legible. */
export const academicSuggestions = (readable: boolean): Suggestion[] => [
  ...(readable ? [{ id: 'read' as const, label: 'Léeme esta página en voz alta' }] : []),
  { id: 'summary', label: 'Resúmeme esta página en 3 ideas' },
  { id: 'example', label: 'Dame un ejemplo de mi trabajo diario' },
]
