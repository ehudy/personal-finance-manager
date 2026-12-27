import { EyeOff, ListPlus, Search } from "lucide-react";
import { useState } from "react";
import type { Account, EntryFields, EntryText, ImportRow, Payee } from "../../api/client";
import { Button } from "../../components/Button";
import { useDialogs } from "../../components/dialogs";
import { CheckField } from "../../components/fields";
import { Menu } from "../../components/Menu";
import { Money } from "../../components/Money";
import { type Suggestions, Suggest } from "../../components/Suggest";
import { BODY_ROW, CELL, CELL_MENU, HEAD, HEAD_AMOUNT, HEAD_MENU, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDay } from "../../lib/dates";
import { formatMoney, isNegative, negate } from "../../lib/money";
import { quoted } from "../../lib/names";
import { newEntry, newLine, readEntry } from "../register/entry";
import { NewCategoryDialog } from "../register/NewCategoryDialog";
import { type KnownPayee, payeeNamed, suggestPayees } from "../register/payees";
import { findSide, isInBrackets, type Sides, suggestSides } from "../register/sides";
import { DECISION, number, useParts } from "./parts";

/** What the user has typed for a row. Until then, there is what the application knows about it. */
interface Typed {
  payee: string;
  side: string;
}

/** A payee has no longer name. The complete text of the bank goes into the comment then. */
const LONGEST_NAME = 100;

interface Lists {
  account: Account;
  accounts: readonly Account[];
  sides: Sides;
  known: readonly KnownPayee[];
  base: string;
}

/** The entry for a row, as if the user had typed it into the register. */
export function textFor(row: ImportRow, typed: Typed, { sides }: Pick<Lists, "sides">): EntryText {
  const amount = row.amount ?? "";
  const choice = findSide(sides, typed.side);
  const said = row.description ?? "";
  return {
    ...newEntry(row.date ?? ""),
    reference: row.reference ?? "",
    payee: typed.payee,
    // What the bank says is kept, unless it is already the name of the payee.
    comment: said === typed.payee.trim() ? "" : said,
    outgoing: isNegative(amount) ? formatMoney(negate(amount)) : "",
    incoming: isNegative(amount) ? "" : formatMoney(amount),
    lines: [{
      ...newLine(), text: choice?.text ?? typed.side, category_id: choice?.category_id ?? null, account_id: choice?.account_id ?? null,
    }],
  };
}

const FIELD = "h-7";

function payeesFor(known: readonly KnownPayee[], typed: string, choose: (name: string) => void): Suggestions {
  const found = suggestPayees(known, typed);
  const list: Suggestions["list"][number][] = found.map(({ payee, alias }) => ({
    key: payee.id, text: payee.name, note: alias, choose: () => { choose(payee.name); },
  }));
  if (typed.trim() !== "" && payeeNamed(known, typed) === null) {
    list.push({ key: "new", text: `New payee ${quoted(typed.trim())}`, choose: () => undefined });
  }
  return { list, isFirstTaken: found[0]?.begins ?? false };
}

/** A category, or an account in brackets for a transfer. */
function SideInput({ label, value, onChange, sides, isIncome, placeholder, isWrong = false, isDecision = false, onEnter }: {
  label: string; value: string; onChange: (text: string) => void; sides: Sides; isIncome: boolean; placeholder: string;
  isWrong?: boolean; isDecision?: boolean; onEnter?: () => void;
}) {
  const dialogs = useDialogs();
  return (
    <Suggest
      {...(isDecision && DECISION)}
      aria-label={label}
      aria-invalid={isWrong}
      className={FIELD}
      placeholder={placeholder}
      value={value}
      onChange={onChange}
      onKeyDown={(event) => {
        if (event.key === "Enter" && onEnter) {
          event.preventDefault();
          onEnter();
        }
      }}
      find={(typed) => {
        const list: Suggestions["list"][number][] = suggestSides(sides, typed).map((choice) => ({
          key: choice.text, text: choice.text, note: choice.currency ?? undefined, choose: () => { onChange(choice.text); },
        }));
        if (typed.trim() !== "" && !isInBrackets(typed) && findSide(sides, typed) === null) {
          list.push({
            key: "new", text: `New category ${quoted(typed.trim())} ...`, isCommand: true,
            // When it exists, the typed text means it.
            choose: () => { dialogs.open(<NewCategoryDialog name={typed.trim()} isIncome={isIncome} onCreated={() => undefined} />); },
          });
        }
        return { list, isFirstTaken: typed.trim() !== "" };
      }}
    />
  );
}

interface MissingRowsProps extends Lists {
  rows: readonly ImportRow[];
  payees: readonly Payee[];
  isBusy: boolean;
  onAdd: (entries: { row: ImportRow; fields: EntryFields }[], knowsPayee: boolean) => void;
  /** All fields of an entry in the usual window, for example to divide the amount. */
  onDetails: (row: ImportRow, entry: EntryText) => void;
  onSearch: (row: ImportRow) => void;
  onIgnore: (rows: readonly ImportRow[]) => void;
}

/** Rows that are not in the register yet. Each one becomes an entry when the user has seen its payee and its category. */
export function MissingRows({ rows, payees, isBusy, onAdd, onDetails, onSearch, onIgnore, ...lists }: MissingRowsProps) {
  const { account, accounts, sides, known, base } = lists;
  const [typed, setTyped] = useState<ReadonlyMap<number, Partial<Typed>>>(new Map());
  const [usual, setUsual] = useState(""); // for the rows without a category
  const [knowsPayee, setKnowsPayee] = useState(true);
  const [mistakes, setMistakes] = useState<ReadonlyMap<number, string>>(new Map());
  const { shown, more } = useParts(rows);

  const textOf = (row: ImportRow): Typed => ({
    payee: payees.find(({ id }) => id === row.payee_id)?.name ?? (row.description ?? "").slice(0, LONGEST_NAME),
    side: row.category_id === null ? "" : sides.name({ category_id: row.category_id, account_id: null }),
    ...typed.get(row.id),
  });
  const change = (row: ImportRow, changes: Partial<Typed>) => {
    setTyped((old) => new Map(old).set(row.id, { ...old.get(row.id), ...changes }));
    setMistakes((old) => new Map([...old].filter(([id]) => id !== row.id)));
  };

  function add(chosen: readonly ImportRow[]) {
    const wrong = new Map<number, string>();
    const ready = chosen.flatMap((row) => {
      const own = textOf(row);
      const text = textFor(row, { ...own, side: own.side.trim() === "" ? usual : own.side }, lists);
      const result = readEntry(text, { account, accounts, sides, base });
      if ("fields" in result) return [{ row, fields: result.fields }];
      const [place = "", problem = ""] = Object.entries(result.mistakes)[0] ?? [];
      wrong.set(row.id, place.startsWith("other_amount") ? "This account has another currency. Use \"All details\" for it." : problem);
      return [];
    });
    setMistakes(wrong);
    if (wrong.size === 0) onAdd(ready, knowsPayee);
  }

  const [first] = [...mistakes.values()];
  return (
    <>
      <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-2">
        <Button look="primary" isBusy={isBusy} onClick={() => { add(shown); }}>
          Add {shown.length === 1 ? "it" : `all ${shown.length.toLocaleString("en")}`} to the register
        </Button>
        <div className="w-64">
          <SideInput
            label="Category for rows without one"
            placeholder="Category for rows without one"
            value={usual}
            onChange={(text) => {
              setUsual(text);
              setMistakes(new Map());
            }}
            sides={sides}
            isIncome={false}
          />
        </div>
        <CheckField label="Remember what the bank calls each payee" checked={knowsPayee} onChange={setKnowsPayee} />
      </div>
      {first !== undefined && (
        <p role="alert" className="mb-2 text-red-700">
          {mistakes.size > 1 ? `Nothing was added. ${number(mistakes.size, "row is", "rows are")} not complete yet: ` : ""}
          {first}
        </p>
      )}
      <table className={TABLE} aria-label="Rows that are not in the register">
        <thead>
          <tr>
            <th className={cn(HEAD, "w-26")}>Date</th>
            <th className={HEAD}>In the file</th>
            <th className={cn(HEAD_AMOUNT, "w-30")}>Amount</th>
            <th className={cn(HEAD, "w-[23%]")}>Payee</th>
            <th className={cn(HEAD, "w-[23%]")}>Category</th>
            <th className={cn(HEAD, "w-20")}><span className="sr-only">Decision</span></th>
            <th className={HEAD_MENU}><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {shown.map((row) => {
            const { payee, side } = textOf(row);
            return (
              <tr key={row.id} className={BODY_ROW}>
                <td className={cn(CELL, "py-1.5 tabular-nums")}>{row.date && formatDay(row.date)}</td>
                <td className={cn(CELL, "py-1.5")}>
                  <bdi>{row.description}</bdi>
                  {row.reference && <span className="text-slate-500"> ref. <bdi>{row.reference}</bdi></span>}
                </td>
                <td className={cn(CELL, NUMBER, "py-1.5")}>{row.amount && <Money amount={row.amount} />}</td>
                <td className="px-1 py-0.5">
                  <Suggest
                    aria-label={`Payee for row ${row.number}`}
                    className={FIELD}
                    value={payee}
                    onChange={(text) => { change(row, { payee: text }); }}
                    find={(text) => payeesFor(known, text, (name) => { change(row, { payee: name }); })}
                  />
                </td>
                <td className="px-1 py-0.5">
                  <SideInput
                    isDecision
                    label={`Category for row ${row.number}`}
                    placeholder={usual || "Category or [account]"}
                    value={side}
                    onChange={(text) => { change(row, { side: text }); }}
                    sides={sides}
                    isIncome={row.amount !== null && !isNegative(row.amount)}
                    isWrong={mistakes.has(row.id)}
                    onEnter={() => { add([row]); }}
                  />
                </td>
                <td className="px-1 py-0.5 text-right">
                  <Button size="small" isBusy={isBusy} aria-label={`Add row ${row.number}`} onClick={() => { add([row]); }}>
                    Add
                  </Button>
                </td>
                <td className={CELL_MENU}>
                  <Menu
                    label={`More for row ${row.number}`}
                    items={[
                      { label: "All details ...", icon: ListPlus, onSelect: () => { onDetails(row, textFor(row, textOf(row), lists)); } },
                      { label: "Find its entry ...", icon: Search, onSelect: () => { onSearch(row); } },
                      { label: "Ignore this row", icon: EyeOff, onSelect: () => { onIgnore([row]); } },
                    ]}
                  />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {more}
    </>
  );
}
