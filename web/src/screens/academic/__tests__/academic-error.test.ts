import { expect, test } from 'bun:test'
import { academicError, academicErrorAction } from '../academic-error'

test('rechazo indica descarte y permite reiniciar; error privado nunca se muestra', () => {
  expect(academicError('RESPONSE_BLOCKED')).toContain('No se reprodujo')
  expect(academicError('REVIEW_UNAVAILABLE')).toContain('No pudimos revisar')
  expect(academicError('provider error: private-token')).not.toContain('private-token')
})

test('read rejection and busy turn are non fatal; everything else ends the session', () => {
  expect(academicErrorAction('ACADEMIC_READ_INVALID')).toBe('read-rejected')
  expect(academicErrorAction('ACADEMIC_READ_UNAVAILABLE')).toBe('read-unavailable')
  expect(academicErrorAction('ACADEMIC_TURN_BUSY')).toBe('turn-busy')
  expect(academicErrorAction('RESPONSE_BLOCKED')).toBe('fatal')
  expect(academicErrorAction('')).toBe('fatal')
})
