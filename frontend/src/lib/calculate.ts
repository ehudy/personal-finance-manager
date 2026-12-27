/**
 * A small calculator for amounts. It calculates with exact fractions of whole numbers, never with a JavaScript
 * number, and rounds only the result: to two places, halves away from zero, like everything else here.
 */

interface Fraction {
  top: bigint;
  /** Always larger than zero. */
  bottom: bigint;
}

export type Calculation = { amount: string; isRounded: boolean } | { problem: string };

const MOST_LETTERS = 200;
const LARGEST = 10n ** 15n - 1n; // whole agorot, the same limit as for a typed amount
const UNFINISHED = "Type a calculation such as 120 + 35.50.";
const SIGNS: Readonly<Record<string, string>> = { "×": "*", "x": "*", "X": "*", "÷": "/", "−": "-", "–": "-" };

/** The numbers and signs of a calculation, or null if there is something else in it. */
function partsOf(text: string): string[] | null {
  const parts: string[] = [];
  let rest = text.replace(/[×xX÷−–]/g, (sign) => SIGNS[sign] ?? sign).replace(/[\s\u200e\u200f\u202a-\u202e\u2066-\u2069]+/g, " ").trim();
  while (rest !== "") {
    // "1,23" could mean 1.23 or 123, so it is refused like in an amount.
    const [part] = /^(?:(?:\d{1,3}(?:,\d{3})+(?![\d,])|\d+(?!,))(?:\.\d*)?|\.\d+|[-+*/()])/.exec(rest) ?? [];
    if (part === undefined) return null;
    parts.push(part.replaceAll(",", ""));
    rest = rest.slice(part.length).trimStart();
  }
  return parts;
}

function numberOf(part: string): Fraction {
  const [whole = "", decimals = ""] = part.split(".");
  return { top: BigInt(`${whole}${decimals}` || "0"), bottom: 10n ** BigInt(decimals.length) };
}

class Refused extends Error {}

/** Multiplication before addition, and from left to right. */
function resultOf(parts: readonly string[]): Fraction {
  let place = 0;

  function value(): Fraction {
    const part = parts[place++];
    if (part === "-") {
      const { top, bottom } = value();
      return { top: -top, bottom };
    }
    if (part === "(") {
      const inside = sum();
      if (parts[place++] !== ")") throw new Refused("A bracket is not closed.");
      return inside;
    }
    if (part === undefined || !/\d/.test(part)) throw new Refused(UNFINISHED);
    return numberOf(part);
  }

  function product(): Fraction {
    let result = value();
    while (parts[place] === "*" || parts[place] === "/") {
      const isDivision = parts[place++] === "/";
      const next = value();
      if (isDivision && next.top === 0n) throw new Refused("A division by zero has no result.");
      const [top, bottom] = isDivision ? [next.bottom, next.top] : [next.top, next.bottom];
      const sign = bottom < 0n ? -1n : 1n;
      result = { top: result.top * top * sign, bottom: result.bottom * bottom * sign };
    }
    return result;
  }

  function sum(): Fraction {
    let result = product();
    while (parts[place] === "+" || parts[place] === "-") {
      const sign = parts[place++] === "-" ? -1n : 1n;
      const { top, bottom } = product();
      result = { top: result.top * bottom + sign * top * result.bottom, bottom: result.bottom * bottom };
    }
    return result;
  }

  const result = sum();
  if (place < parts.length) throw new Refused(parts[place] === ")" ? "There is a bracket too many." : UNFINISHED);
  return result;
}

export function calculate(text: string): Calculation {
  if (text.length > MOST_LETTERS) return { problem: "This calculation is too long." };
  const parts = partsOf(text);
  if (parts === null) return { problem: "Type only numbers such as 1,234.50, and + - * / ( )." };
  if (parts.length === 0) return { problem: UNFINISHED };
  try {
    const { top, bottom } = resultOf(parts);
    const [size, sign] = top < 0n ? [-top, "-"] : [top, ""];
    const minor = (2n * size * 100n + bottom) / (2n * bottom);
    if (minor > LARGEST) return { problem: "The result is too large for an amount." };
    const digits = String(minor).padStart(3, "0");
    return {
      amount: `${minor === 0n ? "" : sign}${digits.slice(0, -2)}.${digits.slice(-2)}`,
      isRounded: minor * bottom !== size * 100n,
    };
  } catch (problem) {
    if (problem instanceof Refused) return { problem: problem.message };
    throw problem;
  }
}
