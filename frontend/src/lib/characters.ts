/** The book's characters with a voice of their own (GET /api/books/{id}/characters). */
export interface BookCharacter {
  name: string;
  gender: string;
  voice: string;
  voice_name: string;
  lines: number;
}

/** What the Voices panel says instead of the character list, or null when the list says it all. */
export function charactersNote(count: number, characterVoices: boolean, aiAuto: boolean, ai: string): string | null {
  if (!characterVoices) return 'One voice reads the whole story.';
  if (count > 0) return null;
  return aiAuto
    ? 'The characters’ voices will be ready soon. Just keep reading.'
    : `Press “Prepare this chapter with ${ai}” below to give the characters their own voices.`;
}
