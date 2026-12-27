import { useSuspenseQuery } from "@tanstack/react-query";
import { type KeyboardEvent, type ReactNode, useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { useNavigate } from "react-router";
import { type Account, getRegister, moveEntry, type Row } from "../../api/client";
import { accountTypesQuery, useChange } from "../../api/queries";
import { useDialogs } from "../../components/dialogs";
import { useGuard } from "../../components/leaving";
import { notify } from "../../components/Notices";
import { useShortcuts } from "../../components/useShortcuts";
import { isAlt, isCommand } from "../../lib/keys";
import { quoted } from "../../lib/names";
import { AccountDialog } from "../accounts/AccountDialog";
import { statedIn, ValueDialog } from "../accounts/ValueDialog";
import { holdsSecurities } from "../investments/trade";
import { useOpenTrade, useTradeRow } from "../investments/TradeRow";
import { type Column, type ColumnId, isChangeable } from "./columns";
import { DeleteEntryDialog } from "./DeleteEntryDialog";
import { type Field, fieldOf, fitsInRow, hasForeignAmount } from "./entry";
import { columnToCorrect, EntryCell } from "./EntryCell";
import { EntryDialog } from "./EntryDialog";
import { Count, EntryTable, HiddenNote, TypingBar } from "./EntryTable";
import { useOwnLayout, useRegisterColumns } from "./layout";
import type { Cell } from "./moves";
import { repeating, ScheduleDialog } from "../recurring/ScheduleDialog";
import { RowButtons } from "./RowButtons";
import { rowMenu } from "./rowMenu";
import type { Source } from "./rows";
import { describe, Shown, typedText } from "./Shown";
import { useSidesFor, withoutBrackets } from "./sides";
import { useTypeAhead } from "./typeAhead";
import { UnsavedDialog, UnsavedEntries } from "./Unsaved";
import { beginChange, beginCopy, type EntryState, isChanged, withDateKey } from "./useEntry";
import { useList } from "./useList";
import { useTyping } from "./useTyping";
import { isFiltered } from "./view";

interface RegisterProps {
  account: Account;
  /** A transaction to begin with. */
  wanted: number | null;
  /** What stands above the table, beside the search. */
  children: ReactNode;
}

/** The entries of an account, with a row for new ones at the bottom. */
export function Register({ account, wanted, children }: RegisterProps) {
  const navigate = useNavigate();
  const dialogs = useDialogs();

  const typing = useTyping(account.id);
  const { fresh, change, current, editor, isSaving, setFresh, setChange, discard, submit } = typing;
  const { sides, hasChanged } = editor;
  const sidesFor = useSidesFor();
  const [question, setQuestion] = useState<{ next: () => void } | null>(null);
  const isTradeTyped = useRef(false);
  const { isLeaving, stay, leave } = useGuard(() => isChanged(fresh) || isTradeTyped.current || (change !== null && hasChanged && !isSaving));
  const [saved, setSaved] = useState<number | null>(null);
  const move = useChange((to: { id: number; step: -1 | 1 }) => moveEntry(to.id, { account_id: account.id, step: to.step }));

  /** What the user clicked while a change was being saved. */
  const clicked = useRef<(() => void) | null>(null);
  /** The answer to a new entry can come while the user already changes another one. */
  const latest = useRef<{ isChanging: boolean; split: () => void }>({ isChanging: false, split: () => undefined });
  useLayoutEffect(() => {
    latest.current = {
      isChanging: change !== null,
      split: () => {
        if (change === null && isTrade) trade.openDetails();
        else openDetails(current);
      },
    };
    isTradeTyped.current = hasTrade;
  });

  /** Does something that ends the change of a row. If something was typed there, the user decides first. */
  function afterChange(next: () => void) {
    if (isSaving) clicked.current = next;
    else if (change !== null && hasChanged) setQuestion({ next });
    else {
      setChange(null);
      next();
    }
  }

  const [layout, onLayout] = useOwnLayout(account.id);
  const list = useList({
    source: useMemo(
      (): Source => ({
        key: ["register", account.id], load: getRegister(account.id), usual: { column: "date", descending: false },
      }),
      [account.id],
    ),
    all: useRegisterColumns(account),
    layout, onLayout, wanted, hasEntry: true, beginsAtEntry: true, before: afterChange,
  });
  const { columns, index, column, row, rows, reveal, goTo } = list;
  const keys = useTypeAhead(change !== null, rows !== null);
  const newEntry: Cell = { index: null, column: list.first };
  // In the register of an investment account, the row for new entries can also be a purchase, a sale, and so on.
  const { data: types } = useSuspenseQuery(accountTypesQuery);
  const isInvestment = holdsSecurities(account, types);
  const openTrade = useOpenTrade();
  const showSaved = (number: number) => {
    setSaved(number);
    reveal(number);
  };
  const trade = useTradeRow({
    account, date: fresh.entry.date,
    onSaved: (number) => {
      showSaved(number);
      goTo(newEntry);
    },
    onMistake: (column) => {
      goTo({ index: null, column });
    },
  });
  const isTrade = isInvestment && trade.isOn;
  const hasTrade = isInvestment && trade.hasChanged;

  /** The keyboard goes on after an entry: with the next new one, or in the row that was changed. */
  const goBack = () => {
    if (change === null) goTo(newEntry);
    else list.focus();
  };
  const nameOf = (id: number) => quoted(withoutBrackets(sides.name({ category_id: null, account_id: id })));

  /** Puts something else into the row of the new entry. */
  function replaceFresh(create: () => EntryState) {
    const replace = () => {
      setFresh(create());
      goTo(newEntry);
    };
    afterChange(() => {
      if (isChanged(fresh)) setQuestion({ next: replace });
      else replace();
    });
  }

  /** Opens the window with all details. What was typed in the row is also there. */
  function openDetails(state: EntryState, field: Field | null = null) {
    if (isSaving) return;
    const isInRow = state.id === current.id;
    dialogs.open(
      <EntryDialog
        initial={state}
        isInRow={isInRow}
        field={field}
        onSaved={(number, fields) => {
          if (isInRow && change === null) {
            typing.goOnAfter(fields.date);
            goTo(newEntry);
          }
          setChange(null);
          list.focus();
          if ([fields, ...fields.lines].some(({ account_id }) => account_id === account.id)) {
            setSaved(number);
            reveal(number);
          } else notify(`The entry is now in ${nameOf(fields.account_id)}.`);
        }}
      />,
    );
  }

  /** The user begins to change a row, perhaps with a letter that already belongs into the field. */
  function open(wantedRow: Row, to: ColumnId, key?: KeyboardEvent) {
    if (wantedRow.trade !== null) {
      key?.preventDefault(); // the letter would end up in a field that the user did not mean
      openTrade(wantedRow, showSaved);
      return;
    }
    if (wantedRow.kind === "valuation") {
      key?.preventDefault();
      dialogs.open(<ValueDialog account={account} stated={statedIn(wantedRow)} onSaved={showSaved} />);
      return;
    }
    const isOpening = wantedRow.kind === "opening_balance";
    const isInRow = !isOpening && fitsInRow(wantedRow);
    const field = fieldOf(wantedRow, to);
    if (key && (isInRow ? !isChangeable(to) : isOpening || field === null)) {
      key.preventDefault(); // there is no field for this letter, and it must not end up in another one
      return;
    }
    if (isOpening) {
      dialogs.open(<AccountDialog account={account} beginsAtBalance />);
      return;
    }
    const begun = beginChange(wantedRow, sides);
    const state = key && to === "date" ? withDateKey(begun, key) : begun;
    // At once, because the letter goes into the field that has the keyboard when this function ends.
    flushSync(() => {
      if (isInRow) {
        setChange(state);
        goTo({ index, column: isChangeable(to) ? to : list.first });
      } else openDetails(state, field);
    });
  }

  /** The keyboard goes to the first mistake. The window opens if one of them cannot be corrected in the row. */
  function showMistakes(state: EntryState) {
    if (Object.keys(state.mistakes).length === 0) return;
    const wrong = columnToCorrect(state, columns);
    if (wrong === null) openDetails(state);
    else goTo({ index: change === null ? null : index, column: wrong });
  }

  /** Saves what is typed now. Afterwards, `next` happens instead of the usual, unless something was wrong. */
  function saveCurrent(next?: () => void) {
    if (hasForeignAmount(current.entry)) {
      setQuestion(null);
      stay();
      openDetails(current); // the row does not show the second amount
      return;
    }
    if (change !== null) keys.hold();
    void submit({
      onFree: () => {
        const go = next ?? clicked.current ?? goBack;
        clicked.current = null;
        go();
      },
      onSaved: (number) => {
        setSaved(number);
        const isElsewhere = change === null ? latest.current.isChanging : next !== undefined || clicked.current !== null;
        if (!isElsewhere) reveal(number);
      },
      onRefused: (state) => {
        keys.forget();
        clicked.current = null;
        setQuestion(null);
        stay();
        showMistakes(state);
      },
    });
  }

  function cancel() {
    if (isSaving) return;
    if (change === null && hasTrade) {
      setQuestion({ next: goBack });
      return;
    }
    if (hasChanged) setQuestion({ next: goBack });
    else {
      discard();
      list.focus();
    }
  }

  /** The user has decided what becomes of the typed entry. */
  function goOn() {
    if (question !== null) {
      setQuestion(null);
      question.next();
    } else if (change === null || !isChanged(fresh)) leave(); // otherwise the new entry needs a decision too
  }

  function remove(one: Row) {
    const onDeleted = () => {
      if (change !== null) discard();
      list.focus();
    };
    dialogs.open(<DeleteEntryDialog row={one} sides={sides} shownIn={account.id} onDeleted={onDeleted} />);
  }

  const isTradeLeft = change === null && hasTrade;
  const isInOrder = rows !== null && !isFiltered(rows.view) && !rows.view.sort && !rows.view.descending;
  const menu = (one: Row) =>
    rowMenu(one, sides, account.id, {
      edit: () => {
        if (change === null) open(one, column);
      },
      split: () => {
        openDetails(change ?? beginChange(one, sides)); // while a row is edited, there is no menu for the others
      },
      duplicate: () => {
        if (one.trade !== null) {
          openTrade(one, showSaved, true);
          return;
        }
        const copy = beginCopy(one, fresh.entry.date, sidesFor);
        if (copy.accountId === account.id && !hasForeignAmount(copy.entry)) replaceFresh(() => copy);
        else openDetails(copy);
      },
      repeat: () => {
        dialogs.open(<ScheduleDialog initial={repeating(one, sidesFor)} />);
      },
      move: isInOrder
        ? (step) => {
            const onSuccess = () => {
              reveal(one.transaction_id);
            };
            move.start({ id: one.transaction_id, step }, { onSuccess, onError: notify });
          }
        : undefined,
      goTo: (accountId) => void navigate(`/accounts/${accountId}`, { state: { transactionId: one.transaction_id } }),
      remove: () => {
        remove(one);
      },
    });

  useShortcuts([
    {
      fits: (event) => isAlt(event, "N"),
      run: () => {
        afterChange(() => {
          goTo(newEntry);
        });
      },
    },
    {
      fits: (event) => isCommand(event, "S"),
      run: () => {
        // A suggestion was perhaps just taken. The window needs its text, and what a payee brings.
        if (change !== null || row === undefined) void editor.whenFilled().then(() => setTimeout(() => { latest.current.split(); }));
        else if (row.trade !== null) openTrade(row, showSaved);
        else if (row.kind === "ordinary") openDetails(beginChange(row, sides));
      },
    },
    {
      fits: (event) => isCommand(event, "D"),
      run: () => {
        if (row && row.kind !== "opening_balance") remove(row);
      },
    },
  ]);

  const content = useCallback((one: Row, { id }: Column) => (
    <Shown row={one} column={id} sides={sides} account={account.id} />
  ), [sides, account.id]);
  const field = ({ id, name }: Column) => (
    <EntryCell
      column={id}
      label={name}
      state={current}
      editor={editor}
      onDetails={() => {
        openDetails(current);
      }}
    />
  );

  const saveOrLeave = () => {
    if (change === null && hasTrade) trade.save();
    else if (change === null && isTrade) return;
    else if (hasChanged) saveCurrent();
    else cancel();
  };

  return (
    <>
      <EntryTable
        list={list}
        label={`Register of ${account.name}`}
        nothing="There are no entries."
        content={content}
        onGo={(to) => {
          const go = () => {
            goTo(to);
          };
          if (to.index === index) go();
          else afterChange(go);
        }}
        onOpen={open}
        menu={menu}
        editor={
          change === null
            ? undefined
            : (one) => (isChangeable(one.id) ? field(one) : <div className="px-2">{row && content(row, one)}</div>)
        }
        entry={{
          key: fresh.id,
          cell: (one) => {
            if (one.id === "currency") return <div className="px-2">{account.currency_code}</div>;
            if (change === null && isTrade) return trade.cell(one);
            if (change === null && one.id === "action") return trade.actionCell(one, !hasChanged);
            if (change === null) return field(one);
            return <div className="truncate px-2 text-slate-500">{typedText(fresh.entry, one.id)}</div>;
          },
        }}
        end={(hasChanged || hasTrade || change !== null) && <RowButtons isBusy={isSaving || trade.isSaving} onSave={saveOrLeave} onCancel={cancel} />}
        onSave={saveOrLeave}
        onCancel={cancel}
        onKeyDownCapture={keys.onKeyDownCapture}
        saved={saved}
      >
        {children}
      </EntryTable>
      <TypingBar
        state={current}
        columns={columns}
        {...(change === null && isTrade && { explanation: trade.explanation })}
        onDetails={() => {
          if (change === null && isTrade) trade.openDetails();
          else openDetails(current);
        }}
      >
        <HiddenNote list={list} saved={saved} />
        <Count list={list} currency={account.currency_code} />
      </TypingBar>
      <UnsavedEntries
        accountId={account.id}
        onDiscarded={list.focus}
        onContinue={(take, isNew) => {
          if (isNew) replaceFresh(take);
          else {
            afterChange(() => {
              openDetails(take());
            });
          }
        }}
      />
      {(question !== null || isLeaving) && !isSaving && (
        <UnsavedDialog
          key={current.id} // the next question begins with its first button again
          what={isTradeLeft ? trade.description : describe(current.entry)}
          onKeep={() => {
            setQuestion(null);
            stay();
            list.focus(); // the question can come from a link in the sidebar
          }}
          onDiscard={() => {
            if (isTradeLeft) trade.discard();
            else discard();
            goOn();
          }}
          onSave={() => {
            if (!isTradeLeft) saveCurrent(goOn);
            else {
              setQuestion(null);
              stay();
              trade.save();
            }
          }}
        />
      )}
    </>
  );
}
