/** Hands a file to the browser, which puts it into the downloads folder or asks for a place, as the user has set it. */
export function saveFile(content: Blob, name: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(content);
  link.download = name;
  link.click();
  setTimeout(() => {
    URL.revokeObjectURL(link.href); // not at once, because the browser may still be asking for a place
  }, 60_000);
}
