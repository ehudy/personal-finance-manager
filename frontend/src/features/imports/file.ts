import { ApiProblem } from "../../api/client";

/** The server takes no larger ones. */
const OF_A_BANK = { megabytes: 5, advice: "Export a shorter period." };

export interface ChosenFile {
  name: string;
  /** As text that fits into JSON. */
  content: string;
  /** Another one for every choice, also if the same file is chosen again. */
  id: string;
}

/** Reads a file that the user has chosen. The file itself is never changed. */
export function readFile(file: File, { megabytes, advice } = OF_A_BANK): Promise<ChosenFile> {
  if (file.size > megabytes * 1_000_000) {
    const problem = { code: "file_too_large", title: `This file is larger than ${megabytes} MB.`, advice };
    return Promise.reject(new ApiProblem(problem));
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => {
      reject(new ApiProblem({ code: "file_unreadable", title: "The file could not be read.", advice: "Choose it again." }));
    };
    reader.onload = () => {
      const address = typeof reader.result === "string" ? reader.result : "";
      resolve({ name: file.name, content: address.slice(address.indexOf(",") + 1), id: crypto.randomUUID() });
    };
    reader.readAsDataURL(file);
  });
}

/** The name of a column as in Excel: A, B, ... Z, AA */
export function letterFor(column: number): string {
  const last = String.fromCharCode(65 + (column % 26));
  return column < 26 ? last : letterFor(Math.floor(column / 26) - 1) + last;
}
