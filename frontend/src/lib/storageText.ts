/** "970 MB", "1.2 GB": the way Windows counts. */
export function sizeText(bytes: number): string {
  const mb = bytes / 1024 ** 2;
  if (mb < 1) return 'less than 1 MB';
  return Math.round(mb) < 1000 ? `${Math.round(mb)} MB` : `${(mb / 1024).toFixed(1)} GB`;
}
