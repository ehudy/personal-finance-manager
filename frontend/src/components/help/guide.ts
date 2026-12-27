import text from "../../../../docs/USER_GUIDE.md?raw";
import { comparable } from "../../lib/sort";

/**
 * The user guide, as the help of the application. It is built into the interface, so it needs no connection and always
 * belongs to the same version. Only what the guide uses is understood: headings, paragraphs, lists, tables and code.
 */

export type Block =
  | { kind: "paragraph"; text: string }
  | { kind: "list"; isNumbered: boolean; items: readonly string[] }
  | { kind: "table"; head: readonly string[]; rows: readonly (readonly string[])[] }
  | { kind: "code"; text: string };

/** What stands below one heading. */
export interface Part {
  id: string;
  title: string;
  blocks: readonly Block[];
}

export interface Topic {
  id: string;
  title: string;
  /** What comes before the first heading inside of the topic. */
  blocks: readonly Block[];
  parts: readonly Part[];
}

export interface Place {
  topic: Topic;
  part: Part | null;
}

/** The name of a heading in a link, as on GitHub, where the guide can be read too. */
const anchorOf = (title: string) => title.toLowerCase().replace(/[^\p{L}\p{N}\s_-]/gu, "").trim().replace(/\s/g, "-");
const withoutNumber = (title: string) => title.replace(/^\d+\.\s+/, "");
const cellsOf = (line: string) => line.replace(/^\||\|$/g, "").split("|").map((cell) => cell.trim());

/** Whether a new block begins, although there is no empty line before it. */
const BEGINS = /^(```|\||- |\d+\. )/;

export function readBlocks(lines: readonly string[]): Block[] {
  const blocks: Block[] = [];
  let at = 0;
  const line = () => lines[at] ?? "";
  const takeWhile = (fits: (text: string) => boolean) => {
    const found: string[] = [];
    while (at < lines.length && fits(line())) {
      found.push(line());
      at += 1;
    }
    return found;
  };
  while (at < lines.length) {
    if (line().trim() === "") at += 1;
    else if (line().startsWith("```")) {
      at += 1;
      blocks.push({ kind: "code", text: takeWhile((one) => !one.startsWith("```")).join("\n") });
      at += 1;
    } else if (line().startsWith("|")) {
      const [head = [], , ...rows] = takeWhile((one) => one.startsWith("|")).map(cellsOf); // the second one is only a rule
      blocks.push({ kind: "table", head, rows });
    } else if (/^(- |\d+\. )/.test(line())) {
      const isNumbered = !line().startsWith("- ");
      const sign = isNumbered ? /^\d+\. / : /^- /;
      blocks.push({ kind: "list", isNumbered, items: takeWhile((one) => sign.test(one)).map((one) => one.replace(sign, "")) });
    } else {
      const first = line();
      at += 1;
      blocks.push({ kind: "paragraph", text: [first, ...takeWhile((one) => one.trim() !== "" && !BEGINS.test(one))].join(" ") });
    }
  }
  return blocks;
}

function split(lines: readonly string[], sign: string): { before: string[]; sections: { title: string; lines: string[] }[] } {
  const before: string[] = [];
  const sections: { title: string; lines: string[] }[] = [];
  for (const line of lines) {
    if (line.startsWith(sign)) sections.push({ title: line.slice(sign.length).trim(), lines: [] });
    else (sections.at(-1)?.lines ?? before).push(line);
  }
  return { before, sections };
}

export function readGuide(guide: string): Topic[] {
  return split(guide.split(/\r?\n/), "## ").sections.map(({ title, lines }) => {
    const { before, sections } = split(lines, "### ");
    return {
      id: anchorOf(withoutNumber(title)),
      title: withoutNumber(title),
      blocks: readBlocks(before),
      parts: sections.map((part) => ({ id: anchorOf(part.title), title: part.title, blocks: readBlocks(part.lines) })),
    };
  });
}

const IN_KEYS = /^Key (?=in |on )/;

/** All tables about keys, wherever they stand in the guide. */
function keysOf(topics: readonly Topic[]): Topic {
  const tables = topics.flatMap((topic) => [topic, ...topic.parts]).flatMap(({ blocks }) => blocks)
    .filter((block) => block.kind === "table").filter(({ head }) => IN_KEYS.test(head[0] ?? ""));
  return {
    id: "keyboard-shortcuts",
    title: "Keyboard shortcuts",
    blocks: [{ kind: "paragraph", text: "On a Mac, use Cmd where a table says Ctrl, and Option where it says Alt." }],
    parts: tables.map(({ head: [first = "", ...others], ...table }) => {
      const place = first.replace(IN_KEYS, "");
      const title = place.charAt(0).toUpperCase() + place.slice(1);
      return { id: anchorOf(title), title, blocks: [{ ...table, head: ["Key", ...others] }] };
    }),
  };
}

const guide = readGuide(text);
export const TOPICS: readonly Topic[] = [...guide, keysOf(guide)];

/** A topic, or a heading in it: "reconciliation", or "reconciliation#when-a-difference-remains". */
export function findPlace(address: string): Place | null {
  const [id, heading] = address.split("#");
  const topic = TOPICS.find((one) => one.id === id);
  if (topic === undefined) return null;
  return { topic, part: topic.parts.find((one) => one.id === heading) ?? null };
}

/** Where a link inside of the guide leads, such as "#9-currencies-and-exchange-rates". Null for another document. */
export function placeOfLink(target: string): Place | null {
  if (!target.startsWith("#")) return null;
  const anchor = target.slice(1);
  for (const topic of TOPICS) {
    if (anchor.replace(/^\d+-/, "") === topic.id) return { topic, part: null };
    const part = topic.parts.find(({ id }) => id === anchor);
    if (part !== undefined) return { topic, part };
  }
  return null;
}

export const addressOf = ({ topic, part }: Place) => `/help/${topic.id}${part === null ? "" : `#${part.id}`}`;

/** The text alone, without the signs that make it bold or a link. */
export const plain = (marked: string) => marked.replace(/\[([^\]]+)\]\([^)]+\)/g, "$1").replace(/\*\*|`/g, "");

function sentencesOf(block: Block): string[] {
  switch (block.kind) {
    case "paragraph":
      return [plain(block.text)];
    case "list":
      return block.items.map(plain);
    case "table":
      return block.rows.map((row) => row.map(plain).join(": "));
    case "code":
      return [];
  }
}

const SEARCHED = TOPICS.flatMap((topic) => [
  { topic, part: null, title: topic.title, blocks: topic.blocks },
  ...topic.parts.map((part) => ({ topic, part, title: part.title, blocks: part.blocks })),
]).map(({ blocks, title, ...place }) => {
  const sentences = blocks.flatMap(sentencesOf);
  return { place, sentences, title: comparable(title), text: comparable([place.topic.title, title, ...sentences].join(" ")) };
});

export interface Found {
  place: Place;
  /** A sentence that shows why it was found. */
  sentence: string;
}

export const wordsOf = (typed: string) => comparable(typed).split(" ").filter((word) => word !== "");

/** Every place with all of the words. Those with a word in their heading come first. */
export function search(typed: string): Found[] {
  const words = wordsOf(typed);
  if (words.length === 0) return [];
  const howMany = (text: string) => words.filter((word) => text.includes(word)).length;
  return SEARCHED.filter(({ text: all }) => howMany(all) === words.length)
    .map((one, order) => ({ ...one, order, inTitle: howMany(one.title) }))
    .sort((one, other) => other.inTitle - one.inTitle || one.order - other.order)
    .map(({ place, sentences }) => {
      const best = sentences.reduce(
        (chosen, sentence) => (howMany(comparable(sentence)) > howMany(comparable(chosen)) ? sentence : chosen), "",
      );
      return { place, sentence: best === "" ? (sentences[0] ?? "") : best };
    });
}
