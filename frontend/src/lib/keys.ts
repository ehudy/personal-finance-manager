import type { KeyboardEvent } from "react";

/** The keys have other names on a Mac. This file is the only place in the interface that knows it. */
const isMac = /Mac|iPad|iPhone/.test(navigator.userAgent);

type Key = Pick<KeyboardEvent, "key" | "code" | "ctrlKey" | "metaKey" | "altKey">;

/** The letter of the key, also while another alphabet, such as Hebrew, is switched on. */
export function letterOf({ key, code }: Pick<Key, "key" | "code">): string {
  return key.length === 1 && key > "~" && code.startsWith("Key") ? code.slice(3) : key;
}

/** Ctrl, or Cmd on a Mac. There, Ctrl with a letter moves the cursor in a text. */
export const hasCommand = (event: Key) => !event.altKey && (isMac ? event.metaKey : event.ctrlKey);

/** For example Ctrl+S, or Cmd+S on a Mac. */
export const isCommand = (event: Key, letter: string) => hasCommand(event) && letterOf(event).toUpperCase() === letter;

/** Those that this application uses. All others belong to the browser, such as Ctrl+R. */
export const isOwnCommand = (event: Key) =>
  hasCommand(event) && ["S", "D", "F", "HOME", "END"].includes(letterOf(event).toUpperCase());

/** For example Alt+N. On a Mac, this would write a letter such as "ñ", so only the place of the key counts. */
export const isAlt = (event: Key, letter: string) =>
  event.altKey && !event.ctrlKey && !event.metaKey && event.code === `Key${letter}`;

/** Whether the key writes something. On a German keyboard, "@" is written with Ctrl and Alt together. */
export const isTyping = (event: Key) => event.key.length === 1 && event.key !== " " && event.ctrlKey === event.altKey && !event.metaKey;

/** Keys for a menu. Other systems open it by themselves when one of them is pressed. */
export const opensMenu = (event: Key & Pick<KeyboardEvent, "shiftKey">) =>
  isMac && (event.key === "ContextMenu" || (event.shiftKey && event.key === "F10"));

export const commandName = (key: string) => (isMac ? `⌘${key}` : `Ctrl+${key}`);
export const altName = (key: string) => (isMac ? `⌥${key}` : `Alt+${key}`);
