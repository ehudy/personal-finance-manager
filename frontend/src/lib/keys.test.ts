import { afterEach, expect, test, vi } from "vitest";

const key = (key: string, code: string, modifiers: string[] = []) => ({
  key, code, ctrlKey: modifiers.includes("ctrl"), metaKey: modifiers.includes("cmd"), altKey: modifiers.includes("alt"),
});

async function on(userAgent: string) {
  vi.resetModules();
  vi.stubGlobal("navigator", { userAgent });
  return import("./keys");
}
afterEach(() => {
  vi.resetModules();
});
const WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)";
const MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)";

test("the command key is Ctrl, and Cmd on a Mac", async () => {
  const windows = await on(WINDOWS);
  expect(windows.isCommand(key("s", "KeyS", ["ctrl"]), "S")).toBe(true);
  expect(windows.isCommand(key("s", "KeyS", ["cmd"]), "S")).toBe(false);
  expect(windows.isCommand(key("s", "KeyS", ["ctrl", "alt"]), "S")).toBe(false);
  expect([windows.commandName("S"), windows.altName("N")]).toEqual(["Ctrl+S", "Alt+N"]);
  const mac = await on(MAC);
  expect(mac.isCommand(key("s", "KeyS", ["cmd"]), "S")).toBe(true);
  expect(mac.isCommand(key("d", "KeyD", ["ctrl"]), "D")).toBe(false); // deletes the next letter there
  expect([mac.commandName("S"), mac.altName("N")]).toEqual(["⌘S", "⌥N"]);
});

test("shortcuts work with a Hebrew keyboard, and where Option and a letter write another sign", async () => {
  const { isCommand, isAlt } = await on(WINDOWS);
  expect(isCommand(key("ד", "KeyS", ["ctrl"]), "S")).toBe(true);
  expect(isCommand(key("y", "KeyZ", ["ctrl"]), "Y")).toBe(true); // a German keyboard
  expect(isAlt(key("Dead", "KeyN", ["alt"]), "N")).toBe(true);
  expect(isAlt(key("n", "KeyN"), "N")).toBe(false);
});

test("knows which keys write something", async () => {
  const { isTyping } = await on(WINDOWS);
  expect([key("a", "KeyA"), key("ש", "KeyA"), key("5", "Digit5"), key("@", "KeyQ", ["ctrl", "alt"])].map(isTyping)).toEqual([true, true, true, true]);
  expect([key(" ", "Space"), key("F2", "F2"), key("a", "KeyA", ["ctrl"]), key("a", "KeyA", ["cmd"])].map(isTyping)).toEqual([false, false, false, false]);
});
