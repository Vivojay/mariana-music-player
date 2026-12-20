import type { ArtworkStatus } from './shared'

const saveNotes: Record<string, string> = {
  embedded: 'Front cover embedded in the audio file.',
  cached: 'Cover saved in Mariana’s cache. The source file is unchanged.',
  readonly: 'Cover cached. This file is read-only.',
  changed: 'The source file changed. No tags were written.',
  locked: 'Cover cached. Mariana will retry embedding when this track is released.',
  unavailable: 'No reliable front cover was found.',
}

export function coverMessage(art: ArtworkStatus) {
  if (art.save_result === 'unavailable') return art.unavailable_reason || saveNotes.unavailable
  return art.save_result ? saveNotes[art.save_result] : ''
}
