/**
 * Dates without a time, as text such as "2026-01-05". The user sees and types 05/01/2026.
 * Calculations use UTC, so that no time zone and no change of the clock can move a date.
 */

const two = (part: number) => String(part).padStart(2, "0");
const digits = (text: string) => Number.parseInt(text, 10);
const EARLIEST_YEAR = 1900;
const LATEST_YEAR = 2199;

function day(year: number, month: number, date: number): string {
  return new Date(Date.UTC(year, month - 1, date)).toISOString().slice(0, 10);
}

function parts(iso: string): [year: number, month: number, date: number] {
  return [digits(iso.slice(0, 4)), digits(iso.slice(5, 7)), digits(iso.slice(8, 10))];
}

/** Today on this computer. */
export function today(): string {
  const now = new Date();
  return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
}

/** "2026-01-05" becomes "05/01/2026". */
export function formatDay(iso: string): string {
  return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`;
}

/**
 * Reads what the user typed: 5/1/2026, 05.01.26, 5-1 for this year, or 05012026. Returns null if it is not a date.
 * A year with two digits is the one that is at most 20 years ahead.
 */
export function readDay(typed: string, now: string = today()): string | null {
  const text = typed.replace(/[\s\u200e\u200f]/g, "");
  const match =
    /^(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{4}|\d{2}))?$/.exec(text) ?? /^(\d{2})(\d{2})(\d{4}|\d{2})$/.exec(text);
  if (match === null) return null;
  const [, date = "", month = "", yearText] = match;
  const [thisYear] = parts(now);
  let year = yearText === undefined ? thisYear : digits(yearText);
  if (yearText?.length === 2) {
    year += 2000;
    if (year > thisYear + 20) year -= 100;
  }
  if (year < EARLIEST_YEAR || year > LATEST_YEAR) return null;
  const result = `${year}-${two(digits(month))}-${two(digits(date))}`;
  // 31/02 would become 03/03. Then it was not a date.
  return digits(month) >= 1 && digits(month) <= 12 && day(year, digits(month), digits(date)) === result ? result : null;
}

/**
 * The keys of a date field: + and - for a day, T for today, M and H for the first and last day of the month,
 * Y and R for those of the year. Pressed again, the last four go on to the next or previous one.
 */
export function moveDay(iso: string, key: string, now: string = today(), days = 1): string | null {
  const moved = target(iso, key.toLowerCase(), now, days);
  if (moved === null) return null;
  const [year] = parts(moved);
  return year < EARLIEST_YEAR || year > LATEST_YEAR ? iso : moved;
}

function target(iso: string, key: string, now: string, days: number): string | null {
  const [year, month, date] = parts(iso);
  const further = (first: string, second: string) => (first === iso ? second : first);
  switch (key) {
    case "+":
    case "=": // the same key without Shift
      return day(year, month, date + days);
    case "-":
      return day(year, month, date - days);
    case "t":
      return now;
    case "m":
      return further(day(year, month, 1), day(year, month - 1, 1));
    case "h":
      return further(day(year, month + 1, 0), day(year, month + 2, 0));
    case "y":
      return further(day(year, 1, 1), day(year - 1, 1, 1));
    case "r":
      return further(day(year, 12, 31), day(year + 1, 12, 31));
    default:
      return null;
  }
}

export const MONTHS = [
  "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December",
];
export const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

const utc = (iso: string) => {
  const [year, month, date] = parts(iso);
  return Date.UTC(year, month - 1, date);
};
/** How many days one day comes after another. */
export const daysBetween = (from: string, to: string) => Math.round((utc(to) - utc(from)) / 86_400_000);

/** The same day in another month, or the last one of a shorter month. */
export function moveMonth(iso: string, months: number): string {
  const [year, month, date] = parts(iso);
  const last = day(year, month + months + 1, 0);
  const moved = `${last.slice(0, 8)}${two(Math.min(date, digits(last.slice(8))))}`;
  return moved < `${EARLIEST_YEAR}` || moved > `${LATEST_YEAR + 1}` ? iso : moved;
}

/** Complete weeks, beginning with Sunday, that contain the month of a day. */
export function daysOfMonth(iso: string): string[] {
  const [year, month] = parts(iso);
  const before = new Date(Date.UTC(year, month - 1, 1)).getUTCDay();
  const length = digits(day(year, month + 1, 0).slice(8));
  const weeks = Math.ceil((before + length) / 7);
  return Array.from({ length: weeks * 7 }, (_, index) => day(year, month, index + 1 - before));
}

/** For a screen reader: "Monday, 5 January 2026". */
export function spokenDay(iso: string): string {
  const [year, month, date] = parts(iso);
  return `${WEEKDAYS[new Date(Date.UTC(year, month - 1, date)).getUTCDay()]}, ${date} ${MONTHS[month - 1]} ${year}`;
}
