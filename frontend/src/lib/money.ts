/**
 * Amounts of money, without ever using a JavaScript number. The server sends and expects text with exactly
 * two decimal places, such as "-1234.50". Adding is done with whole agorot or cents.
 */

const SYMBOLS: Record<string, string> = { ILS: "₪", USD: "$", EUR: "€", GBP: "£" };
/** 13 digits before the point, the same limit as on the server. */
const LARGEST = 10n ** 15n - 1n;

function toMinor(amount: string): bigint {
  return BigInt(amount.replace(".", ""));
}

function fromMinor(minor: bigint): string {
  const digits = String(minor < 0n ? -minor : minor).padStart(3, "0");
  return `${minor < 0n ? "-" : ""}${digits.slice(0, -2)}.${digits.slice(-2)}`;
}

/** "5.00" becomes "-5.00", and the other way around. */
export function negate(amount: string): string {
  return fromMinor(-toMinor(amount));
}

export function add(amounts: readonly string[]): string {
  return fromMinor(amounts.reduce((sum, amount) => sum + toMinor(amount), 0n));
}

/** Compares two numbers with any number of decimals: less than zero if the first one is smaller. */
export function compareNumbers(one: string, other: string): number {
  const [first, second] = [one, other].map((text) => {
    const [whole = "", decimals = ""] = text.split(".");
    return BigInt(whole + decimals.padEnd(12, "0"));
  }) as [bigint, bigint];
  return first < second ? -1 : first > second ? 1 : 0;
}

export function isNegative(amount: string): boolean {
  return amount.startsWith("-");
}

export function isZero(amount: string): boolean {
  return toMinor(amount) === 0n;
}

/** "-1234.50" becomes "-1,234.50", or "-₪1,234.50" with a currency. */
export function formatMoney(amount: string, currency?: string): string {
  const [whole = "", decimals = ""] = amount.replace("-", "").split(".");
  const symbol = currency === undefined ? "" : (SYMBOLS[currency] ?? `${currency} `);
  return `${isNegative(amount) ? "-" : ""}${symbol}${whole.replace(/\B(?=(\d{3})+$)/g, ",")}.${decimals}`;
}

/** Quantities and prices of securities have any number of decimals: "1234.5678" becomes "1,234.5678", and "100" stays. */
export function formatNumber(text: string): string {
  const [whole = "", decimals] = text.split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+$)/g, ",");
  return decimals === undefined ? grouped : `${grouped}.${decimals}`;
}

/** Reads a quantity or a price that the user typed, such as "1,250.5". Both are larger than zero. */
export function readNumber(typed: string, what: string): { number: string } | { problem: string } {
  const text = typed.replace(/[\s\u200e\u200f\u202a-\u202e\u2066-\u2069]/g, "");
  if (text === "") return { problem: `Type ${what}.` };
  if (!/^(\d+|\d{1,3}(,\d{3})+)?(\.\d{0,8})?$/.test(text) || !/[1-9]/.test(text)) {
    return { problem: `Type ${what} such as 1,234.5, with a point and at most eight decimals.` };
  }
  const [whole = "", decimals = ""] = text.replaceAll(",", "").split(".");
  const digits = whole.replace(/^0+(?=\d)/, "").padStart(1, "0");
  return { number: decimals === "" ? digits : `${digits}.${decimals}` };
}

export type Reading = { amount: string } | { problem: string };

/**
 * Reads one amount that the user typed or pasted: "5000", "1,234.5", "₪ -420", or "420.00-" as some Israeli banks
 * write it. Anything unclear is refused: "1,23" could mean 1.23 or 123, and "100 200" are probably two amounts.
 * The sign of another currency than the expected one is refused too, because it would silently be ignored.
 */
export function readMoney(typed: string, expected?: string): Reading {
  const text = typed
    .replace(/[\u200e\u200f\u202a-\u202e\u2066-\u2069]/g, "")
    .replace(/[\u2212\u2013]/g, "-")
    .trim();
  if (text === "") return { problem: "Type an amount." };
  const [, before = "", first = "", between = "", number = "", after = "", last = ""] =
    /^(-?)\s*([₪$€£]?)\s*(-?)\s*([\d.,]+)\s*(-?)\s*([₪$€£]?)$/.exec(text) ?? [];
  const [minus, sign] = [before + between + after, first + last];
  const isNumber = /^(\d+|\d{1,3}(,\d{3})+)?(\.\d*)?$/.test(number) && /\d/.test(number);
  if (!isNumber || minus.length > 1 || sign.length > 1) {
    return { problem: "Type one amount such as 1,234.50, with a point before the decimals." };
  }
  if (expected !== undefined && sign !== "" && sign !== SYMBOLS[expected]) {
    return { problem: `The sign ${sign} does not fit, because this amount is in ${expected}.` };
  }
  const [whole = "", decimals = ""] = number.replaceAll(",", "").split(".");
  if (decimals.length > 2) return { problem: "An amount has at most two decimal places." };
  const minor = BigInt(`${whole}${decimals.padEnd(2, "0")}`);
  if (minor > LARGEST) return { problem: "The amount is too large." };
  return { amount: fromMinor(minus === "-" ? -minor : minor) };
}
