/**
 * A name inside of an English sentence. The invisible signs around it keep a Hebrew name from mixing up the order of
 * the words and signs next to it. The server writes names in the same way.
 */
export function quoted(name: string): string {
  return `"\u2068${name}\u2069"`;
}
