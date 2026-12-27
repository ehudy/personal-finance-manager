const two = (part: number) => String(part).padStart(2, "0");

/** DD/MM/YYYY in the time zone of this computer. */
export function formatDate(moment: string): string {
  const date = new Date(moment);
  return `${two(date.getDate())}/${two(date.getMonth() + 1)}/${date.getFullYear()}`;
}

export function formatDateTime(moment: string): string {
  const date = new Date(moment);
  return `${formatDate(moment)}, ${two(date.getHours())}:${two(date.getMinutes())}`;
}

/** The size of a file. Never use this for amounts of money. */
export function formatSize(bytes: number): string {
  if (bytes < 1_000_000) return `${Math.ceil(bytes / 1000)} KB`;
  return `${(bytes / 1_000_000).toFixed(1)} MB`;
}
