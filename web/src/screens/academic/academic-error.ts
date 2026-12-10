/** Traduce únicamente códigos públicos; nunca muestra errores crudos del proveedor. */
export const academicError = (code: string): string => {
  switch (code) {
    case 'RESPONSE_BLOCKED':
      return 'Esa respuesta no pasó la revisión de la lección. No se reprodujo. Inicia otra tutoría para continuar con habilidades verdes.'
    case 'REVIEW_UNAVAILABLE':
      return 'No pudimos revisar la respuesta. No se reprodujo. Puedes reintentar o continuar la actividad en Moodle.'
    case 'TURN_LIMIT':
    case 'TURN_TIMEOUT':
      return 'La respuesta superó el límite de revisión. Prueba con una pregunta más breve al iniciar otra tutoría.'
    case 'TURN_BUSY':
      return 'Se cruzaron dos preguntas. Inicia otra tutoría y espera la respuesta antes de preguntar de nuevo.'
    case 'ACADEMIC_TEXT_BLOCKED':
      return 'Esa respuesta no pasó la revisión de la lección, así que no se mostró. Puedes preguntar de otra forma.'
    case 'ACADEMIC_TEXT_FAILED':
      return 'No pude responder esa pregunta ahora. Puedes intentarlo de nuevo.'
    default:
      return 'Tutoría no disponible. Puedes seguir la actividad en Moodle.'
  }
}

export const TURN_BUSY_RETRY_MS = 1500
export const TURN_BUSY_MAX_RETRIES = 5

/** Códigos no fatales: la sesión sigue abierta; cualquier otro error la termina. */
export const academicErrorAction = (code: string): 'read-rejected' | 'read-unavailable' | 'turn-busy' | 'text-failed' | 'fatal' => {
  if (code === 'ACADEMIC_READ_INVALID') return 'read-rejected'
  if (code === 'ACADEMIC_READ_UNAVAILABLE') return 'read-unavailable'
  if (code === 'ACADEMIC_TURN_BUSY') return 'turn-busy'
  if (code === 'ACADEMIC_TEXT_FAILED' || code === 'ACADEMIC_TEXT_BLOCKED') return 'text-failed'
  return 'fatal'
}
