import { expect, test } from 'bun:test'
import { academicSuggestions } from '../academic-suggestions'

test('read chip only appears when the host says the page is readable', () => {
  expect(academicSuggestions(true).map((item) => item.label)).toEqual([
    'Léeme esta página en voz alta', 'Resúmeme esta página en 3 ideas', 'Dame un ejemplo de mi trabajo diario',
  ])
  expect(academicSuggestions(false).map((item) => item.label)).toEqual([
    'Resúmeme esta página en 3 ideas', 'Dame un ejemplo de mi trabajo diario',
  ])
})
