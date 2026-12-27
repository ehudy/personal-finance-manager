import { Fragment, type ReactNode } from "react";
import { cn } from "../../lib/cn";
import { BODY_ROW, CELL, HEAD, TABLE } from "../table";
import { type Block, type Place, placeOfLink, type Topic } from "./guide";

/** How a link to another place in the guide looks: on the page it changes the address, and in a window it does not. */
export type ShowLink = (place: Place, text: ReactNode) => ReactNode;

const MARKED = /\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\(([^)]+)\)/g;

/** Shows where the words are that the user is looking for. */
function Highlighted({ text, words }: { text: string; words: readonly string[] }) {
  if (words.length === 0) return text;
  const pattern = new RegExp(`(${words.map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  return text.split(pattern).map((piece, index) =>
    index % 2 === 1 ? <mark key={index} className="rounded-xs bg-amber-200 text-inherit">{piece}</mark> : piece,
  );
}

function Line({ text, words, link }: { text: string; words: readonly string[]; link: ShowLink }) {
  const pieces: ReactNode[] = [];
  let end = 0;
  const show = (piece: string) => <Highlighted text={piece} words={words} />;
  for (const { 0: whole, 1: bold, 2: code, 3: name, 4: target, index } of text.matchAll(MARKED)) {
    pieces.push(show(text.slice(end, index)));
    end = index + whole.length;
    if (bold !== undefined) pieces.push(<strong className="font-semibold"><Line text={bold} words={words} link={link} /></strong>);
    else if (code !== undefined) pieces.push(<code className="rounded bg-slate-100 px-1 font-mono text-[0.92em]">{show(code)}</code>);
    else {
      const place = placeOfLink(target ?? "");
      if (place) pieces.push(link(place, show(name ?? "")));
      else pieces.push(<span title="This document is in the folder docs of the application">{show(name ?? "")}</span>);
    }
  }
  pieces.push(show(text.slice(end)));
  return pieces.map((piece, index) => <Fragment key={index}>{piece}</Fragment>);
}

function Blocks({ blocks, words, link }: { blocks: readonly Block[]; words: readonly string[]; link: ShowLink }) {
  const line = (text: string) => <Line text={text} words={words} link={link} />;
  return blocks.map((block, index) => {
    switch (block.kind) {
      case "paragraph":
        return <p key={index}>{line(block.text)}</p>;
      case "list": {
        const List = block.isNumbered ? "ol" : "ul";
        return (
          <List key={index} className={cn("space-y-1 pl-6", block.isNumbered ? "list-decimal" : "list-disc")}>
            {block.items.map((item, place) => <li key={place}>{line(item)}</li>)}
          </List>
        );
      }
      case "code":
        return (
          <pre key={index} className="overflow-x-auto rounded-md border border-slate-200 bg-slate-50 p-3 font-mono text-sm">{block.text}</pre>
        );
      case "table":
        return (
          <div key={index} className="overflow-x-auto">
            <table className={cn(TABLE, "w-auto min-w-1/2 table-auto")}>
              <thead>
                <tr>{block.head.map((cell, place) => <th key={place} className={HEAD}>{line(cell)}</th>)}</tr>
              </thead>
              <tbody>
                {block.rows.map((row, number) => (
                  <tr key={number} className={BODY_ROW}>
                    {row.map((cell, place) => <td key={place} className={cn(CELL, "whitespace-normal align-top")}>{line(cell)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
    }
  });
}

/** One topic of the guide. Each heading has its name as an id, prefixed, so that the page can be moved to it. */
export function GuideText({ topic, words = [], link, title }: {
  topic: Topic; words?: readonly string[]; link: ShowLink; title?: ReactNode;
}) {
  return (
    <article className="max-w-3xl space-y-3 leading-relaxed">
      {title}
      <Blocks blocks={topic.blocks} words={words} link={link} />
      {topic.parts.map((part) => (
        <section key={part.id} id={`help-${part.id}`} className="scroll-mt-2 space-y-3 pt-2">
          <h3 className="text-base font-semibold"><Highlighted text={part.title} words={words} /></h3>
          <Blocks blocks={part.blocks} words={words} link={link} />
        </section>
      ))}
    </article>
  );
}

export const GUIDE_LINK = "text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent";
