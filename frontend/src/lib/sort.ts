const collator = new Intl.Collator("en", { numeric: true, sensitivity: "base" });

/** Sorts names like people do: capital letters do not matter, and "Card 2" comes before "Card 10". */
export function byName(one: { name: string }, other: { name: string }): number {
  return collator.compare(one.name, other.name);
}

/** What counts when names are compared. Capital letters, accents and punctuation do not matter. */
export const comparable = (text: string) =>
  text
    .normalize("NFKD")
    .replace(/[\p{M}\p{P}]+/gu, "")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();

/** Whether a name contains what the user is looking for. */
export function matches(name: string, search: string): boolean {
  return comparable(name).includes(comparable(search));
}

/** How well a name fits to what was typed, both comparable. The best comes first. */
export const SAME = 0;
export const BEGINS = 1;
export const HAS_WORD = 2;
export const CONTAINS = 3;
export function fit(name: string, typed: string): number | null {
  if (name === typed) return SAME;
  if (name.startsWith(typed)) return BEGINS;
  if (name.includes(` ${typed}`)) return HAS_WORD;
  return name.includes(typed) ? CONTAINS : null;
}
