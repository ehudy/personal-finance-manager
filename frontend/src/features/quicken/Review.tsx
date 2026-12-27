import type { QuickenReport } from "../../api/client";
import { BODY_ROW, CELL, HEAD, HEAD_AMOUNT, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDay } from "../../lib/dates";
import { formatMoney } from "../../lib/money";
import { useParts } from "../imports/parts";

const KINDS: Readonly<Record<QuickenReport["review"][number]["kind"], string>> = {
  problem: "Not imported", left_out: "Left out", one_sided: "Please check",
};

/** Everything that did not simply become an entry, with its place in the file. */
export function Review({ items }: { items: QuickenReport["review"] }) {
  const { shown, more } = useParts(items, 100);
  return (
    <>
      <table className={TABLE} aria-label="Records to look at">
        <thead>
          <tr>
            <th className={cn(HEAD, "w-28")}>What</th>
            <th className={cn(HEAD, "w-28")}>Date</th>
            <th className={cn(HEAD, "w-[16%]")}>Account</th>
            <th className={HEAD}>Record in Quicken</th>
            <th className={cn(HEAD_AMOUNT, "w-28")}>Amount</th>
            <th className={cn(HEAD, "w-[34%]")}>Why</th>
          </tr>
        </thead>
        <tbody>
          {shown.map(({ kind, file, line, account, date, amount, text, reason }) => (
            <tr key={`${file} ${line} ${kind}`} className={BODY_ROW}>
              <td className={CELL}>{KINDS[kind]}</td>
              <td className={cn(CELL, "tabular-nums")}>{date && formatDay(date)}</td>
              <td className={CELL}>
                <bdi>{account}</bdi>
              </td>
              <td className={cn(CELL, "break-words")}>
                <bdi>{text}</bdi>
                <span className="block text-slate-500">
                  <bdi>{file}</bdi>, line {line.toLocaleString("en")}
                </span>
              </td>
              <td className={cn(CELL, NUMBER)}>{amount !== null && formatMoney(amount)}</td>
              <td className={CELL}>{reason}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {more}
    </>
  );
}

export function Notes({ notes }: { notes: readonly string[] }) {
  return (
    <ul className="list-disc space-y-1 pl-5">
      {notes.map((note) => (
        <li key={note}>{note}</li>
      ))}
    </ul>
  );
}
