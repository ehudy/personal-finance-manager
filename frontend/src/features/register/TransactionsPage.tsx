import { useSuspenseQueries } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { type KeyboardEvent, useCallback, useEffect, useEffectEvent, useLayoutEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { getTransactions, type Row } from "../../api/client";
import { accountsQuery, accountTypesQuery, currenciesQuery, preferencesQuery } from "../../api/queries";
import { Button } from "../../components/Button";
import { useDialogs } from "../../components/dialogs";
import { useGuard } from "../../components/leaving";
import { Page } from "../../components/Page";
import { useShortcuts } from "../../components/useShortcuts";
import { formatDay, today } from "../../lib/dates";
import { isAlt, isCommand } from "../../lib/keys";
import { AccountDialog } from "../accounts/AccountDialog";
import { statedIn, ValueDialog } from "../accounts/ValueDialog";
import { useOpenTrade } from "../investments/TradeRow";
import { type Column, type ColumnId, columnsOf, type Layout } from "./columns";
import { repeating, ScheduleDialog } from "../recurring/ScheduleDialog";
import { DeleteEntryDialog } from "./DeleteEntryDialog";
import { type Field, fieldOf, hasForeignAmount } from "./entry";
import { columnToCorrect, EntryCell } from "./EntryCell";
import { EntryDialog } from "./EntryDialog";
import { Count, EntryTable, HiddenNote, TypingBar } from "./EntryTable";
import { RowButtons } from "./RowButtons";
import { rowMenu } from "./rowMenu";
import type { Source } from "./rows";
import { describe, Shown } from "./Shown";
import { useSides, useSidesFor } from "./sides";
import { UnsavedDialog, UnsavedEntries } from "./Unsaved";
import { beginChange, beginCopy, type EntryState, isChanged, withDateKey } from "./useEntry";
import { useList } from "./useList";
import { useTyping } from "./useTyping";

const COLUMNS = columnsOf(
  "date", "account", "reference", "payee", "category", "comment", "outgoing", "incoming", "currency",
  "exchange_rate",
);
const EVERYTHING: Source = {
  key: ["transactions"], load: getTransactions, usual: { column: "date", descending: true },
};

/**
 * The entries of all accounts, the latest first. A new one is typed in the row at the bottom, as in a register, but with
 * its account. Existing ones are changed in the window with all details, because they can have different currencies.
 */
export function TransactionsPage() {
  const navigate = useNavigate();
  const dialogs = useDialogs();
  // The window needs all of this. It has to open at once, because the letter that opens it already belongs into it.
  const [{ data: accounts }] = useSuspenseQueries({
    queries: [accountsQuery, accountTypesQuery, currenciesQuery, preferencesQuery],
  });
  const sides = useSides(null); // here, only the names are needed
  const sidesFor = useSidesFor();
  const [layout, onLayout] = useState<Layout | null>(null);
  const list = useList({ source: EVERYTHING, all: COLUMNS, layout, onLayout, hasEntry: true });
  const [saved, setSaved] = useState<number | null>(null);
  const openTrade = useOpenTrade();

  // The settings lead to the entries without an exchange rate.
  const { key, state } = useLocation() as { key: string; state: { rate?: "missing" } | null };
  const begin = useEffectEvent(() => {
    if (state?.rate) list.filter.show({ rate: state.rate });
  });
  useEffect(() => {
    begin();
  }, [key]);
  const usable = accounts.filter(({ is_archived }) => !is_archived);
  const first = usable.find(({ is_favorite }) => is_favorite) ?? usable[0];

  const typing = useTyping(first?.id ?? 0);
  const { fresh, editor } = typing;
  const { isLeaving, stay, leave } = useGuard(() => isChanged(fresh));
  const [question, setQuestion] = useState<{ next: () => void } | null>(null);
  const goToNew = (column: ColumnId = list.first) => {
    list.goTo({ index: null, column });
  };

  /** Opens the window with all details. What was typed in the row for a new entry is also there. */
  function openDetails(state: EntryState, field: Field | null = null) {
    const isInRow = state.id === fresh.id;
    dialogs.open(
      <EntryDialog
        initial={state}
        isInRow={isInRow}
        field={field}
        onSaved={(number, { date }) => {
          setSaved(number);
          list.reveal(number);
          if (isInRow) {
            typing.goOnAfter(date);
            goToNew();
          } else list.focus();
        }}
      />,
    );
  }

  /** The user begins to change a row, perhaps with a letter that already belongs into the field. */
  function edit(row: Row, column?: ColumnId, key?: KeyboardEvent) {
    if (row.trade !== null) {
      key?.preventDefault();
      openTrade(row, (number) => {
        setSaved(number);
        list.reveal(number);
        list.focus();
      });
      return;
    }
    const account = accounts.find(({ id }) => id === row.entered_in);
    if (row.kind === "valuation" && account) {
      key?.preventDefault();
      dialogs.open(<ValueDialog account={account} stated={statedIn(row)} onSaved={list.reveal} />);
      return;
    }
    const field = column ? fieldOf(row, column) : null;
    if (key && (field === null || row.kind !== "ordinary")) key.preventDefault(); // there is no field for it
    else if (row.kind === "ordinary") {
      const state = beginChange(row, sides);
      openDetails(key && field === "date" ? withDateKey(state, key) : state, field);
    } else if (account) dialogs.open(<AccountDialog account={account} beginsAtBalance />);
  }

  /** Saves the typed row. Afterwards, `next` happens instead of the usual, unless something was wrong. */
  function saveNew(next: () => void = goToNew) {
    const giveUp = () => {
      setQuestion(null);
      stay();
    };
    if (hasForeignAmount(fresh.entry)) {
      giveUp();
      openDetails(fresh); // the row does not show the second amount
      return;
    }
    void typing.submit({
      onFree: next,
      onSaved: (number) => {
        setSaved(number);
        list.reveal(number);
      },
      onRefused: (state) => {
        giveUp();
        if (Object.keys(state.mistakes).length === 0) return;
        const wrong = columnToCorrect(state, list.columns);
        if (wrong === null) openDetails(state);
        else goToNew(wrong);
      },
    });
  }

  function cancelNew() {
    if (editor.hasChanged) setQuestion({ next: goToNew });
    else goToNew();
  }

  /** Puts an entry that was not saved back into the row. */
  function continueWith(take: () => EntryState) {
    typing.setFresh(take());
    goToNew();
  }

  /** The user has decided what becomes of the typed entry. */
  function goOn() {
    if (question === null) leave();
    else {
      setQuestion(null);
      question.next();
    }
  }

  function remove(row: Row) {
    dialogs.open(<DeleteEntryDialog row={row} sides={sides} onDeleted={list.focus} />);
  }

  const latest = useRef<() => void>(() => undefined);
  useLayoutEffect(() => {
    latest.current = () => {
      openDetails(fresh);
    };
  });
  const { row: active } = list;
  useShortcuts([
    {
      fits: (event) => isAlt(event, "N"),
      run: () => {
        if (first) goToNew();
      },
    },
    {
      fits: (event) => isCommand(event, "S"),
      run: () => {
        if (active) edit(active);
        // A suggestion was perhaps just taken. The window needs its text, and what a payee brings.
        else if (first) void editor.whenFilled().then(() => setTimeout(() => { latest.current(); }));
      },
    },
    {
      fits: (event) => isCommand(event, "D"),
      run: () => {
        if (active && active.kind !== "opening_balance") remove(active);
      },
    },
  ]);

  const content = useCallback((row: Row, { id }: Column) => <Shown row={row} column={id} sides={sides} />, [sides]);
  return (
    <Page
      title="Transactions"
      help="finding-transactions"
      fillsWindow
      actions={
        <Button
          disabled={first === undefined}
          onClick={() => {
            openDetails(fresh);
          }}
        >
          <Plus aria-hidden="true" />
          New entry
        </Button>
      }
    >
      <EntryTable
        list={list}
        label="Entries of all accounts"
        nothing={first ? "There are no entries." : "Create an account first. Then you can enter transactions here."}
        content={content}
        onGo={list.goTo}
        onOpen={edit}
        entry={
          first && {
            key: fresh.id,
            cell: ({ id, name }) => (
              <EntryCell
                column={id}
                label={name}
                state={fresh}
                editor={editor}
                onDetails={() => {
                  openDetails(fresh);
                }}
              />
            ),
          }
        }
        end={editor.hasChanged && <RowButtons onSave={saveNew} onCancel={cancelNew} />}
        onSave={() => {
          if (editor.hasChanged) saveNew();
        }}
        onCancel={cancelNew}
        menu={(row) =>
          rowMenu(row, sides, undefined, {
            edit: () => {
              edit(row);
            },
            duplicate: () => {
              if (row.trade !== null) openTrade(row, list.reveal, true);
              else openDetails(beginCopy(row, formatDay(today()), sidesFor));
            },
            repeat: () => {
              dialogs.open(<ScheduleDialog initial={repeating(row, sidesFor)} />);
            },
            goTo: (id) => void navigate(`/accounts/${id}`, { state: { transactionId: row.transaction_id } }),
            remove: () => {
              remove(row);
            },
          })
        }
        saved={saved}
      >
        Every entry is shown once, as seen from the account in which it was entered.
      </EntryTable>
      <TypingBar
        state={fresh}
        columns={list.columns}
        onDetails={() => {
          openDetails(fresh);
        }}
      >
        <HiddenNote list={list} saved={saved} />
        <Count list={list} />
      </TypingBar>
      <UnsavedEntries
        accountId={null}
        onDiscarded={list.focus}
        onContinue={(take, isNew) => {
          if (!isNew) openDetails(take());
          else if (editor.hasChanged) setQuestion({ next: () => { continueWith(take); } });
          else continueWith(take);
        }}
      />
      {(question !== null || isLeaving) && (
        <UnsavedDialog
          key={fresh.id}
          what={describe(fresh.entry)}
          onKeep={() => {
            setQuestion(null);
            stay();
            list.focus();
          }}
          onDiscard={() => {
            typing.discard();
            goOn();
          }}
          onSave={() => {
            saveNew(goOn);
          }}
        />
      )}
    </Page>
  );
}
