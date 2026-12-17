/** The book's characters with a voice of their own (GET /api/books/{id}/characters). */
export interface BookCharacter {
  name: string;
  gender: string;
  voice: string;
  voice_name: string;
  lines: number;
}

/** What the Voices panel says instead of the character list, or null when the list says it all. */
export function charactersNote(count: number, characterVoices: boolean, aiAuto: boolean): string | null {
  if (!characterVoices) return 'Character voices are off: the narrator reads everything.';
  if (count > 0) return null;
  return aiAuto
    ? 'Echo finds who speaks once a chapter has been open 30 seconds.'
    : 'Use “Prepare this chapter with Claude” to find who speaks.';
}
