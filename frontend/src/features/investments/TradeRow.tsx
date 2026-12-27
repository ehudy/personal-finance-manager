import { type ReactNode, useState } from "react";
import { type Account, ApiProblem, type Row, type TradeFields } from "../../api/client";
import { useChange } from "../../api/queries";
import { useDialogs } from "../../components/dialogs";
import { DateInput } from "../../components/DateInput";
import { AmountInput } from "../../components/AmountInput";
import { OneLine } from "../../components/inputs";
import { notify } from "../../components/Notices";
import { Suggest } from "../../components/Suggest";
import type { Errors } from "../../components/useForm";
import { formatMoney, isNegative, negate } from "../../lib/money";
import { comparable, fit } from "../../lib/sort";
import type { Column, ColumnId } from "../register/columns";
import { EXPLANATION } from "../register/EntryCell";
import { suggestSides } from "../register/sides";
import { SecurityDialog } from "./SecurityDialog";
import { SecurityInput } from "./SecurityInput";
import {
  type Action, actionName, ACTIONS, beginTrade, describeTrade, has, isUntouched, readTrade, textOfTrade, type TypedTrade,
} from "./trade";
import { TradeDialog } from "./TradeDialog";
import { useSaveTrade, useTradeLists, useTradePreview } from "./useTrade";

const FIELD =
  "h-full rounded-none border-0 bg-transparent px-2 focus:bg-white aria-invalid:outline-2 aria-invalid:-outline-offset-2 aria-invalid:outline-red-600";
/** These fit into a row. The others have fields for which there is no column, so they open the window. */
const IN_ROW: readonly Action[] = ["buy", "sell", "dividend", "interest", "fee"];
/** In which column each mistake can be corrected. */
const COLUMN_OF: Readonly<Record<string, ColumnId>> = {
  date: "date", security: "payee", quantity: "quantity", price: "price", commission: "commission", category: "category",
};

/** Opens the window for an existing investment transaction. */
export function useOpenTrade() {
  const dialogs = useDialogs();
  const { sidesFor } = useTradeLists();
  return (row: Row, onSaved: (transactionId: number, fields: TradeFields) => void, isCopy = false) => {
    if (row.trade === null) return;
    const kind = row.kind as Action;
    const typed = textOfTrade(row, row.trade, (id) => sidesFor(kind).name({ category_id: id, account_id: null }));
    const lots = Object.fromEntries(row.trade.cost_method === "specific" ? row.trade.lots.map((lot) => [lot.lot_id, lot.taken ?? ""]) : []);
    dialogs.open(
      <TradeDialog
        initial={typed}
        target={isCopy ? null : { transactionId: row.transaction_id, version: row.version, lots }}
        onSaved={onSaved}
      />,
    );
  };
}

interface Options {
  account: Account;
  /** The date of the entry that is typed, as long as it is no investment transaction. */
  date: string;
  onSaved: (transactionId: number, day: string) => void;
  /** The keyboard goes to the first mistake. */
  onMistake: (column: ColumnId) => void;
}

/**
 * The row for new entries in the register of an investment account. As long as no action is chosen, it is a payment
 * like in every other account. With an action, its fields are those of an investment transaction.
 */
export function useTradeRow({ account, date, onSaved, onMistake }: Options) {
  const dialogs = useDialogs();
  const { sidesFor } = useTradeLists();
  const isLinked = account.linked_account_id !== null; // then there is no cash here, so there are no payments
  const begin = (day: string) => (isLinked ? beginTrade("buy", account.id, day) : null);
  const [typed, setTyped] = useState<TypedTrade | null>(() => begin(date));
  const [action, setAction] = useState<string | null>(null); // while its name is typed
  const [errors, setErrors] = useState<Errors>({});
  const [refusal, setRefusal] = useState<string | null>(null);
  const [round, setRound] = useState(0); // another number for each transaction, so that it is saved only once
  const { preview } = useTradePreview(typed);
  const hasChanged = typed !== null && !(isLinked && isUntouched(typed));

  function set(changes: Partial<TypedTrade>) {
    setTyped((old) => old && { ...old, ...changes });
    setErrors((old) => Object.fromEntries(Object.entries(old).filter(([name]) => !(name in changes))));
    setRefusal(null);
  }

  function reset(day: string) {
    setTyped(begin(day));
    setErrors({});
    setRefusal(null);
    setAction(null);
    setRound((old) => old + 1);
  }

  function openDetails(from: TypedTrade) {
    dialogs.open(
      <TradeDialog
        initial={from}
        onSaved={(id, fields) => {
          reset(from.date);
          onSaved(id, fields.date);
        }}
      />,
    );
  }

  function choose(kind: Action) {
    setAction(null);
    const next = { ...(typed ?? beginTrade(kind, account.id, date)), kind };
    if (IN_ROW.includes(kind)) {
      setTyped(has(kind, "category") ? { ...next, category: "", category_text: "" } : next);
      setErrors({});
      setRefusal(null);
      // After a click into another field, that field has just been replaced by one of the transaction.
      requestAnimationFrame(() => {
        if (document.activeElement === document.body) onMistake("payee");
      });
    } else {
      reset(next.date);
      openDetails(next);
    }
  }

  function actionCell({ name }: Column, isIdle: boolean): ReactNode {
    const shown = typed === null ? "" : (actionName(typed.kind) ?? "");
    return (
      <div
        className="contents"
        onBlur={() => {
          setAction(null);
        }}
      >
        <Suggest
          aria-label={name}
          className={FIELD}
          placeholder={isIdle ? "Buy, sell ..." : "Payment"}
          arrowsBelongToTable
          opensWhenEmpty
          value={action ?? shown}
          onChange={(text) => {
            setAction(text);
            if (text.trim() === "" && !isLinked) reset(typed?.date ?? date); // a payment again
          }}
          find={(text) => ({
            list: ACTIONS.flatMap(({ id, name: one }) => {
              const place = text === "" ? 0 : fit(comparable(one), comparable(text));
              return place === null ? [] : [{ id, one, place }];
            })
              .sort((a, b) => a.place - b.place)
              .map(({ id, one }) => ({
                key: id,
                text: IN_ROW.includes(id) ? one : `${one} ...`,
                ...(!IN_ROW.includes(id) && { isCommand: true, opensWindow: true }),
                choose: () => {
                  choose(id);
                },
              })),
            isFirstTaken: text.trim() !== "",
          })}
        />
      </div>
    );
  }

  function cell(column: Column): ReactNode {
    if (column.id === "action") return actionCell(column, false);
    if (typed === null) return null;
    const { kind } = typed;
    const field = (name: string) => ({
      "aria-label": column.name, className: FIELD, ...(errors[name] !== undefined && { "aria-invalid": true, "aria-describedby": EXPLANATION }),
    });
    const change = (name: keyof TypedTrade) => (text: string) => {
      set({ [name]: text });
    };
    const net = preview?.net ?? null;
    const isTyped = !has(kind, "price"); // the amount of a purchase follows from the others
    switch (column.id) {
      case "date":
        return <DateInput {...field("date")} value={typed.date} onChange={change("date")} />;
      case "reference":
      case "comment":
        return <OneLine dir="auto" {...field(column.id)} value={typed[column.id]} onChange={change(column.id)} />;
      case "payee":
        return (
          <SecurityInput
            {...field("security")}
            arrowsBelongToTable
            placeholder={has(kind, "category") ? "" : "Security"}
            value={typed.security_text}
            onChoose={(security_text, security) => {
              set({ security_text, security });
            }}
            onCreate={(name) => {
              dialogs.open(
                <SecurityDialog
                  name={name}
                  onCreated={(id, own) => {
                    set({ security: String(id), security_text: own });
                  }}
                />,
              );
            }}
          />
        );
      case "quantity":
      case "price":
        if (!has(kind, column.id)) return null;
        return (
          <OneLine
            {...field(column.id)}
            inputMode="decimal"
            className={`${FIELD} text-right tabular-nums`}
            placeholder="0"
            value={typed[column.id]}
            onChange={change(column.id)}
          />
        );
      case "commission":
        if (!has(kind, "commission")) return null;
        return <AmountInput {...field("commission")} calculator="beside" placeholder="0.00" value={typed.commission} onChange={change("commission")} />;
      case "category":
        if (!has(kind, "category")) return null;
        return (
          <Suggest
            {...field("category")}
            arrowsBelongToTable
            opensWhenEmpty
            placeholder="Category"
            value={typed.category_text}
            onChange={(category_text) => {
              set({ category_text, category: "" });
            }}
            find={(text) => ({
              list: suggestSides(sidesFor(kind), text).map((choice) => ({
                key: choice.text,
                text: choice.text,
                choose: () => {
                  set({ category_text: choice.text, category: String(choice.category_id) });
                },
              })),
              isFirstTaken: text.trim() !== "",
            })}
          />
        );
      case "outgoing":
      case "incoming":
        if ((column.id === "outgoing") !== (kind === "buy" || kind === "fee")) return null;
        if (isTyped) return <AmountInput {...field("amount")} calculator="beside" placeholder="0.00" value={typed.amount} onChange={change("amount")} />;
        return (
          <div className="px-2 text-right text-slate-600 tabular-nums" title="Shares × price, with the commission">
            {net !== null && formatMoney(isNegative(net) ? negate(net) : net)}
          </div>
        );
      default:
        return null;
    }
  }

  const saving = useChange(useSaveTradeOnce(round));

  /** Saves the row. If it has consequences, or if a field is missing in the row, the window opens and explains it. */
  function save(next?: () => void) {
    if (typed === null) return;
    const reading = readTrade(typed);
    if ("errors" in reading) {
      setErrors(reading.errors);
      const [first] = Object.keys(reading.errors);
      onMistake(COLUMN_OF[first ?? ""] ?? (typed.kind === "fee" ? "outgoing" : "incoming"));
      return;
    }
    saving.start(reading.fields, {
      onSuccess: (id) => {
        reset(typed.date);
        onSaved(id, reading.fields.date);
        next?.();
      },
      onError: (problem) => {
        const known = problem instanceof ApiProblem ? problem : null;
        if (known === null) notify(problem);
        else if (known.confirmation !== null || (known.field !== null && !(known.field in COLUMN_OF) && known.field !== "amount")) openDetails(typed);
        else {
          setRefusal(`${known.message} ${known.advice}`.trim());
          if (known.field !== null) {
            setErrors({ [known.field]: known.message });
            onMistake(COLUMN_OF[known.field] ?? (typed.kind === "fee" ? "outgoing" : "incoming"));
          }
        }
      },
    });
  }

  return {
    /** The row is an investment transaction, and not a payment. */
    isOn: typed !== null,
    hasChanged,
    isSaving: saving.isPending,
    cell,
    /** The field for the action, while the row is still a payment. */
    actionCell,
    save,
    discard: () => {
      reset(typed?.date ?? date);
    },
    openDetails: () => {
      if (typed !== null) openDetails(typed);
    },
    explanation: refusal ?? Object.values(errors)[0] ?? null,
    description: typed === null ? "" : describeTrade(typed),
  };
}

export type TradeRow = ReturnType<typeof useTradeRow>;

/** The same number for the same transaction, so a repeated request never saves it twice. */
function useSaveTradeOnce(round: number) {
  const [ids, setIds] = useState({ round, id: crypto.randomUUID() });
  if (ids.round !== round) setIds({ round, id: crypto.randomUUID() });
  const save = useSaveTrade(null, ids.id);
  return (fields: TradeFields) => save(fields, null);
}
