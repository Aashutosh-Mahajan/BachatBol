export function capitalizeSentences(text: string): string {
  return text.replace(/(^|[.!?।]\s+)([a-z])/g, (_match, prefix: string, letter: string) => prefix + letter.toUpperCase());
}
