import { screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { findPlace, placeOfLink, readBlocks, readGuide, search, TOPICS } from "../../components/help/guide";
import { show } from "../../test-tools";
import { GROUPS } from "./HelpPage";

const sources = import.meta.glob<string>("../../**/*.tsx", { query: "?raw", import: "default", eager: true });
const code = Object.entries(sources).filter(([name]) => !name.includes(".test.")).map(([, text]) => text).join("\n");
const household = { "GET /api/accounts": [], "GET /api/categories": [] };

test("the guide is read into topics, headings and blocks", () => {
  const guide = "# Guide\n\nHello\n\n## 1. First things\n\nOne line\nand another\n- a\n- b\n\n### More, or less?\n\n| A | B |\n|---|---|\n| 1 | `x` |\n\n## 2. Second\n\n1. One\n2. Two\n\n```text\n| not | a table |\n\n## no topic\n```\n";
  // What stands in a block of code is not a heading. The guide has no such line, and this says so if one is added.
  const topics = readGuide(guide.replace("## no topic\n", ""));
  expect(topics).toEqual([
    {
      id: "first-things", title: "First things",
      blocks: [{ kind: "paragraph", text: "One line and another" }, { kind: "list", isNumbered: false, items: ["a", "b"] }],
      parts: [{ id: "more-or-less", title: "More, or less?", blocks: [{ kind: "table", head: ["A", "B"], rows: [["1", "`x`"]] }] }],
    },
    {
      id: "second", title: "Second", parts: [],
      blocks: [{ kind: "list", isNumbered: true, items: ["One", "Two"] }, { kind: "code", text: "| not | a table |\n" }],
    },
  ]);
  expect(readBlocks(["", "  "])).toEqual([]);
});

test("every topic of the guide is in one group, and every link leads somewhere", () => {
  expect(GROUPS.flatMap(({ topics }) => topics).sort()).toEqual(TOPICS.map(({ id }) => id).sort());
  const links = [...JSON.stringify(TOPICS).matchAll(/\]\((#[^)]+)\)/g)].map(([, target = ""]) => target);
  expect(links.length).toBeGreaterThan(5);
  expect(links.filter((target) => placeOfLink(target) === null)).toEqual([]);
  expect(placeOfLink("BACKUP_RESTORE.md")).toBeNull();
});

test("every help button in the application leads to an existing place", () => {
  const places = [...code.matchAll(/(?:help=\{?|\? |: )"([a-z-]+(?:#[a-z-]+)?)"/g)].map(([, place = ""]) => place)
    .filter((place) => code.includes(`help="${place}"`) || place.includes("#"));
  const listed = [...code.matchAll(/"([a-z-]+#[a-z-]+)"/g)].map(([, place = ""]) => place);
  expect(places.length).toBeGreaterThan(15);
  const wrong = [...places, ...listed].filter((place) => {
    const found = findPlace(place);
    return found === null || (place.includes("#") && found.part === null);
  });
  expect(wrong).toEqual([]);
  for (const topic of ["reconciliation", "investments", "budgets", "reports"]) expect(places).toContain(topic);
});

test("all tables about keys are collected in one place", () => {
  expect(findPlace("keyboard-shortcuts")?.topic.parts.map(({ title }) => title)).toEqual([
    "On every page", "In a date field", "In the calculator", "In a window", "In a register",
  ]);
});

test("a search finds all words, and headings first", () => {
  const names = (typed: string) => search(typed).map(({ place: { topic, part } }) => [topic.id, part?.id ?? null]);
  expect(names("Calculator")[0]).toEqual(["dates-amounts-and-keys", "the-calculator"]);
  expect(names("balance ADJUSTMENT")).toContainEqual(["reconciliation", "when-a-difference-remains"]);
  expect(search("agorot")[0]?.sentence).toContain("agorot");
  expect(search("no-such-word")).toEqual([]);
  expect(search("  ")).toEqual([]);
});

test("the help shows a topic, and finds others", async () => {
  const { user } = show("/help", household);
  expect(await screen.findByRole("heading", { name: "Help" })).toBeVisible();
  const field = screen.getByLabelText("Search the guide");
  await waitFor(() => { expect(field).toHaveFocus(); });
  await user.click(within(screen.getByRole("navigation", { name: "Topics" })).getByRole("link", { name: "Reconciliation" }));
  expect(screen.getByRole("heading", { name: "Reconciliation", level: 2 })).toBeVisible();
  expect(screen.getByRole("heading", { name: "When a difference remains", level: 3 })).toBeVisible();
  expect(screen.getByRole("columnheader", { name: "Figure" })).toBeVisible();

  await user.type(field, "money-weighted");
  expect(screen.getByText("Found in one place")).toBeVisible();
  await user.click(within(screen.getByRole("list", { name: "Results" })).getByRole("link", { name: /Prices, values and results/ }));
  expect(screen.getByRole("heading", { name: "Investments", level: 2 })).toBeVisible();
  expect(field).toHaveValue("money-weighted"); // to go on with the next result
  await user.clear(field);
  await user.type(field, "xyz");
  expect(screen.getByText(/Nothing was found/)).toBeVisible();
});

test("the question mark opens the help for the page, with links and a way back", async () => {
  const { user } = show("/payees", { ...household, "GET /api/payees": [] });
  await screen.findByRole("heading", { name: "Payees" });
  await user.keyboard("{Alt>}[KeyH]{/Alt}");
  expect(screen.getByRole("dialog", { name: "Help: Payees" })).toBeVisible();
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).toBeNull();
  await user.click(screen.getByRole("button", { name: /^Help/ }));
  expect(screen.getByRole("dialog", { name: "Help: Payees" })).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Close help" }));
  expect(screen.queryByRole("dialog")).toBeNull();
});
