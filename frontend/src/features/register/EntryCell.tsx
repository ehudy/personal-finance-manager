import { Split } from "lucide-react";
import { useState } from "react";
import { DateInput } from "../../components/DateInput";
import { AmountInput } from "../../components/AmountInput";
import { OneLine } from "../../components/inputs";
import { useDialogs } from "../../components/dialogs";
import { Suggest } from "../../components/Suggest";
import type { Column, ColumnId } from "./columns";
import { isEmpty, isSplit, type Mistakes, type Place } from "./entry";
import { NewCategoryDialog } from "./NewCategoryDialog";
import { inBrackets, withoutBrackets } from "./sides";
import { accountsFor, payeesFor, sidesFor } from "./suggestions";
import { type EntryEditor, type EntryState, sentence } from "./useEntry";

/** The message that explains the mistakes in a row. */
export const EXPLANATION = "entry-problem";

const FIELD = "h-full rounded-none border-0 bg-transparent px-2 focus:bg-white aria-invalid:outline-2 aria-invalid:-outline-offset-2 aria-invalid:outline-red-600";

/** The column in which a mistake can be corrected. Undefined if that is only possible in the window with all details. */
function columnFor(place: Place, columns: readonly Column[], isOutgoing: boolean): ColumnId | undefined {
  const find = (...ids: ColumnId[]) => ids.find((id) => columns.some((column) => column.id === id));
  switch (place) {
    case "date":
    case "reference":
    case "payee":
    case "comment":
      return find(place);
    case "amount":
      return isOutgoing ? find("outgoing") : find("incoming", "outgoing");
    case "lines":
      return find("category");
    case "side.0":
      return find("category", "transfer_account");
    default:
      return undefined;
  }
}

const isGoingOut = ({ entry }: EntryState) => entry.incoming.trim() === "";

/** The first column with a mistake, or null if one of them cannot be corrected in the row. */
export function columnToCorrect(state: EntryState, columns: readonly Column[]): ColumnId | null {
  const wrong = (Object.keys(state.mistakes) as Place[]).map((place) => columnFor(place, columns, isGoingOut(state)));
  return wrong.includes(undefined) ? null : (columns.find(({ id }) => wrong.includes(id))?.id ?? null);
}

/** What has to be said about a row that could not be saved. */
export function explanationFor(state: EntryState, columns: readonly Column[]): string | null {
  const mistakes = Object.entries(state.mistakes) as [Place, string][];
  for (const { id } of columns) {
    const found = mistakes.find(([place]) => columnFor(place, columns, isGoingOut(state)) === id);
    if (found) return found[1];
  }
  return state.problem && sentence(state.problem);
}

/**
 * The account of a new entry, in the list of all accounts. While a name is typed, the best fitting account is already
 * chosen, so the entry can never belong to another account than the one that is shown.
 */
function AccountCell({ label, editor }: { label: string; editor: EntryEditor }) {
  const [typed, setTyped] = useState<string | null>(null);
  const name = editor.account?.name ?? "";
  return (
    <div
      className="contents"
      onBlur={() => {
        setTyped(null);
      }}
    >
      <Suggest
        aria-label={label}
        className={FIELD}
        placeholder={name}
        arrowsBelongToTable
        value={typed ?? name}
        onChange={(text) => {
          const best = accountsFor(editor, text)[0];
          if (best === undefined) return; // no account has such a name
          setTyped(text);
          if (text.trim() !== "") editor.setAccount(best.id);
        }}
        find={(text) => ({
          list: accountsFor(editor, text).map(({ id, name: one, currency_code }) => ({
            key: id,
            text: one,
            note: currency_code,
            choose: () => {
              editor.setAccount(id);
              setTyped(null);
            },
          })),
          isFirstTaken: text.trim() !== "",
        })}
      />
    </div>
  );
}

interface EntryCellProps {
  column: ColumnId;
  label: string;
  state: EntryState;
  editor: EntryEditor;
  /** Opens the window with all details. */
  onDetails: () => void;
}

/** A field of the row that is typed. */
export function EntryCell({ column, label, state, editor, onDetails }: EntryCellProps) {
  const dialogs = useDialogs();
  const { entry, mistakes } = state;
  const { account } = editor;
  const createCategory = (name: string) => {
    const choose = (id: number) => {
      editor.chooseCreated(0, id);
    };
    dialogs.open(<NewCategoryDialog name={name} isIncome={!isGoingOut(state)} onCreated={choose} />);
  };
  const field = (...places: (keyof Mistakes)[]) => {
    const isWrong = places.some((place) => mistakes[place] !== undefined);
    return { "aria-label": label, className: FIELD, ...(isWrong && { "aria-invalid": true, "aria-describedby": EXPLANATION }) };
  };
  const line = entry.lines[0];
  // An empty row says what belongs into its fields, so that it is not taken for an empty space.
  const hint = (text: string) => (state.target === null && isEmpty(entry) ? text : undefined);
  switch (column) {
    case "date":
      return (
        <DateInput
          {...field("date")}
          value={entry.date}
          onChange={(text) => {
            editor.setText("date", text);
          }}
        />
      );
    case "reference":
    case "comment":
      return (
        <OneLine
          dir="auto"
          {...field(column)}
          placeholder={hint(label)}
          value={entry[column]}
          onChange={(text) => {
            editor.setText(column, text);
          }}
        />
      );
    case "payee":
      return (
        <Suggest
          {...field("payee")}
          arrowsBelongToTable
          placeholder={hint("New entry ...")}
          value={entry.payee}
          onChange={(text) => {
            editor.setText("payee", text);
          }}
          find={(typed) => payeesFor(editor, typed)}
        />
      );
    case "category":
      if (isSplit(entry)) {
        return (
          <button
            type="button"
            aria-label={`${label}: Split`}
            {...(mistakes.lines !== undefined && { "aria-describedby": EXPLANATION })}
            className="flex h-full w-full items-center gap-1 px-2 text-left outline-none focus:outline-2 focus:-outline-offset-2 focus:outline-accent"
            onKeyDown={(event) => {
              if (event.key === "Enter") event.stopPropagation(); // it opens the window, and does not save the row
            }}
            onClick={onDetails}
          >
            Split
            <Split aria-hidden="true" className="size-3.5 opacity-60" />
          </button>
        );
      }
      return (
        <Suggest
          {...field("side.0", "lines")}
          arrowsBelongToTable
          placeholder={hint(label)}
          opensWhenEmpty
          value={line?.text ?? ""}
          onChange={(text) => {
            editor.setLine(0, { text, category_id: null, account_id: null });
          }}
          find={(typed) => sidesFor(editor, 0, typed, false, createCategory)}
        />
      );
    case "transfer_account":
      if (isSplit(entry)) return null;
      return (
        <Suggest
          {...field("side.0", "lines")}
          arrowsBelongToTable
          value={withoutBrackets(line?.text ?? "")}
          onChange={(text) => {
            editor.setLine(0, { text: text === "" ? "" : inBrackets(text), category_id: null, account_id: null });
          }}
          find={(typed) => sidesFor(editor, 0, typed, true, createCategory)}
        />
      );
    case "outgoing":
    case "incoming":
      return (
        <AmountInput
          {...field(...(mistakes.amount !== undefined && entry[column] === "" && entry.outgoing !== entry.incoming ? [] : ["amount" as const]))}
          currency={account?.currency_code ?? ""}
          calculator="beside"
          isSuggested={state.filled?.amount != null}
          placeholder={hint("0.00")}
          value={entry[column]}
          onChange={(text) => {
            editor.setAmount(column, text);
          }}
        />
      );
    case "account":
      return <AccountCell label={label} editor={editor} />;
    case "currency":
      return <div className="px-2">{account?.currency_code}</div>;
    default:
      return null;
  }
}
