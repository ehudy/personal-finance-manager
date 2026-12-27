import { X } from "lucide-react";
import type { EntryText, LineText } from "../../api/client";
import { AmountInput } from "../../components/AmountInput";
import { Button, IconButton } from "../../components/Button";
import { useDialogs } from "../../components/dialogs";
import { AmountField, DateField, Field, SelectField, TextField } from "../../components/fields";
import { OneLine } from "../../components/inputs";
import { Suggest } from "../../components/Suggest";
import { cn } from "../../lib/cn";
import { readDay } from "../../lib/dates";
import { formatMoney, isZero, readMoney } from "../../lib/money";
import { actualRate, equation, type Pair } from "../../lib/rates";
import { RateField, usePair } from "../rates/RateField";
import { divide, type Field as FieldName, isUnused, type Mistakes, needsRate, newLine, otherCurrency, type Place } from "./entry";
import { useRegisterColumns } from "./layout";
import { NewCategoryDialog } from "./NewCategoryDialog";
import { OtherAmount } from "./OtherAmount";
import { payeesFor, sidesFor } from "./suggestions";
import type { EntryEditor, EntryState } from "./useEntry";

const CELL = "px-1 py-0.5 align-top";
const HEAD = "px-1 pb-0.5 text-left text-sm font-medium text-slate-600";

/** What is wrong with the lines, in the order of the lines. The one with "lines" concerns all of them. */
function lineProblems(mistakes: Mistakes): string[] {
  return (Object.entries(mistakes) as [Place, string][]).flatMap(([place, text]) => {
    const number = place.split(".")[1];
    if (number === undefined) return place === "lines" ? [text] : [];
    return [`Line ${Number.parseInt(number, 10) + 1}: ${text}`];
  });
}

/** What the two amounts of a purchase abroad say about the rate of the bank. */
function originalRate(pair: Pair, own: string, entry: EntryText): string | undefined {
  const [paid, charged] = [readMoney(entry.original_amount), readMoney(entry.outgoing.trim() || entry.incoming)];
  if ("problem" in paid || "problem" in charged) return undefined;
  const rate = pair[0] === own ? actualRate(charged.amount, paid.amount) : actualRate(paid.amount, charged.amount);
  return rate === null ? undefined : equation(pair, rate);
}

interface EntryPartsProps {
  state: EntryState;
  editor: EntryEditor;
  /** Where the keyboard begins. */
  first: FieldName;
  /** It will be entered on several dates. What is different each time, such as a rate, is not asked now. */
  isPlan?: boolean;
}

/**
 * All fields of an entry. Its amount can be divided between several categories and accounts, for example a salary
 * between income, taxes and a pension fund.
 */
export function EntryParts({ state, editor, first, isPlan = false }: EntryPartsProps) {
  const dialogs = useDialogs();
  const pairOf = usePair();
  const { account, accounts, currencies } = editor;
  const names = new Map(useRegisterColumns(account).map(({ id, name }) => [id, name]));
  const { accountId, entry, mistakes } = state;
  const currency = account?.currency_code ?? "";
  const { parts, sum, rest } = divide(entry, currency);
  // There is always an empty line for the next category. As long as nothing is typed there, it does not count.
  const last = entry.lines.at(-1);
  const lines = last && isUnused(last) ? entry.lines : [...entry.lines, newLine()];
  const others = lines.map((line) => (account ? otherCurrency(line, { account, accounts, sides: editor.sides }) : null));
  const isExchange = others.some((other) => other !== null);
  const original = entry.original_currency === currency ? "" : entry.original_currency;
  const day = readDay(entry.date);
  const isOutgoing = entry.incoming.trim() === "";
  const problems = lineProblems(mistakes);
  const offered = accounts.filter((one) => !one.is_archived || one.id === accountId);

  function setLine(index: number, changes: Partial<LineText>) {
    if (index < entry.lines.length) editor.setLine(index, changes);
    else editor.setLines([...entry.lines, { ...newLine(), ...changes }]);
  }

  return (
    <>
      <div className="grid grid-cols-[14rem_8rem_7rem_1fr] gap-3 max-md:grid-cols-2">
        <SelectField
          label="Account"
          value={String(accountId)}
          options={offered.map((one) => ({ value: String(one.id), label: `${one.name} (${one.currency_code})` }))}
          onChange={(value) => {
            editor.setAccount(Number.parseInt(value, 10));
          }}
        />
        <DateField
          label={isPlan ? "First date" : "Date"}
          autoFocus={first === "date"}
          error={mistakes.date}
          value={entry.date}
          onChange={(text) => {
            editor.setText("date", text);
          }}
        />
        <TextField
          label="Ref"
          autoFocus={first === "reference"}
          error={mistakes.reference}
          value={entry.reference}
          onChange={(text) => {
            editor.setText("reference", text);
          }}
        />
        <Field label="Payee" error={mistakes.payee}>
          {(attributes) => (
            <Suggest
              {...attributes}
              autoFocus={first === "payee"}
              value={entry.payee}
              onChange={(text) => {
                editor.setText("payee", text);
              }}
              find={(typed) => payeesFor(editor, typed)}
            />
          )}
        </Field>
      </div>
      <div className="grid grid-cols-[1fr_9rem_9rem] gap-3 max-md:grid-cols-2">
        <TextField
          label="Comment"
          autoFocus={first === "comment"}
          error={mistakes.comment}
          value={entry.comment}
          onChange={(text) => {
            editor.setText("comment", text);
          }}
        />
        {(["outgoing", "incoming"] as const).map((side) => (
          <AmountField
            key={side}
            label={names.get(side) ?? ""}
            autoFocus={first === side}
            error={(side === "outgoing") === isOutgoing ? mistakes.amount : undefined}
            currency={currency}
            isSuggested={state.filled?.amount != null}
            value={entry[side]}
            onChange={(text) => {
              editor.setAmount(side, text);
            }}
          />
        ))}
      </div>
      {!isExchange && !isPlan && (
        <div className="grid grid-cols-[14rem_9rem_1fr] gap-3 max-md:grid-cols-2">
          <SelectField
            label="Paid in"
            value={original}
            error={mistakes.original_currency}
            options={[
              { value: "", label: `${currency}, like the account` },
              ...currencies.filter(({ code }) => code !== currency).map(({ code, name }) => ({ value: code, label: `${code} - ${name}` })),
            ]}
            onChange={(code) => {
              editor.setText("original_currency", code);
            }}
          />
          {original !== "" && (
            <AmountField
              label={`Amount in ${original}`}
              error={mistakes.original_amount}
              hint={originalRate(pairOf(currency, original), currency, entry)}
              currency={original}
              value={entry.original_amount}
              onChange={(text) => {
                editor.setText("original_amount", text);
              }}
            />
          )}
        </div>
      )}
      {!isPlan && needsRate(currency, others, editor.base) && (
        <RateField
          currency={currency}
          base={editor.base}
          day={day}
          recorded={state.recorded && state.recorded.day === day ? state.recorded.rate : null}
          error={mistakes.rate}
          value={entry.rate}
          onChange={(text) => {
            editor.setText("rate", text);
          }}
        />
      )}
      <table className="w-full table-fixed border-t border-slate-200">
        <thead>
          <tr>
            <th className={cn(HEAD, "w-9 pt-3")}>
              <span className="sr-only">Line</span>
            </th>
            <th className={cn(HEAD, "pt-3")}>Category or account</th>
            <th className={cn(HEAD, "pt-3")}>Comment</th>
            <th className={cn(HEAD, "w-34 pt-3 text-right")}>Amount</th>
            {isExchange && <th className={cn(HEAD, "w-52 pt-3 text-right")}>In the other currency</th>}
            <th className="w-8" />
          </tr>
        </thead>
        <tbody>
          {lines.map((line, index) => {
            const part = parts[index];
            const number = index + 1;
            const other = others[index] ?? null;
            return (
              <tr key={index}>
                <td className="pt-1.5 text-right align-top text-slate-500 tabular-nums">{number}</td>
                <td className={CELL}>
                  <Suggest
                    aria-label={`Category or account, line ${number}`}
                    aria-invalid={mistakes[`side.${index}`] !== undefined}
                    autoFocus={index === 0 && first === "side"}
                    opensWhenEmpty={index === 0}
                    value={line.text}
                    onChange={(text) => {
                      setLine(index, { text, category_id: null, account_id: null });
                    }}
                    find={(typed) =>
                      sidesFor({ ...editor, setLine }, index, typed, false, (name) => {
                        dialogs.open(
                          <NewCategoryDialog
                            name={name}
                            isIncome={!isOutgoing}
                            onCreated={(id) => {
                              editor.chooseCreated(index, id);
                            }}
                          />,
                        );
                      })
                    }
                  />
                </td>
                <td className={CELL}>
                  <OneLine
                    dir="auto"
                    aria-label={`Comment, line ${number}`}
                    value={line.comment}
                    onChange={(comment) => {
                      setLine(index, { comment });
                    }}
                  />
                </td>
                <td className={CELL}>
                  <AmountInput
                    aria-label={`Amount, line ${number}`}
                    aria-invalid={mistakes[`amount.${index}`] !== undefined}
                    currency={currency}
                    isSuggested={state.filled?.lines?.[index]?.amount === line.amount}
                    placeholder={line.amount === "" && part && "amount" in part ? formatMoney(part.amount) : ""}
                    value={line.amount}
                    onChange={(amount) => {
                      setLine(index, { amount });
                    }}
                  />
                </td>
                {isExchange && (
                  <td className={CELL}>
                    {other !== null && (
                      <OtherAmount
                        label={`Amount in ${other}, line ${number}`}
                        isWrong={mistakes[`other_amount.${index}`] !== undefined}
                        own={currency}
                        currency={other}
                        amount={part && "amount" in part ? part.amount : null}
                        day={day}
                        value={line.other_amount}
                        onChange={(other_amount) => {
                          setLine(index, { other_amount });
                        }}
                      />
                    )}
                  </td>
                )}
                <td className="pt-0.5 align-top">
                  {index < entry.lines.length && (
                    <IconButton
                      label={`Remove line ${number}`}
                      tabIndex={-1} // with the keyboard, emptying the line does the same
                      onClick={() => {
                        editor.setLines(entry.lines.length === 1 ? [newLine()] : entry.lines.filter((_, at) => at !== index));
                      }}
                    >
                      <X />
                    </IconButton>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <div className="flex flex-wrap items-center justify-end gap-3 pr-9">
        <div role="alert" className="mr-auto text-red-700">
          {problems.map((text) => (
            <p key={text}>{text}</p>
          ))}
        </div>
        {(rest === null || !isZero(rest)) && !isZero(sum) && (
          <Button
            size="small"
            onClick={() => {
              editor.setAmount(isOutgoing ? "outgoing" : "incoming", formatMoney(sum));
            }}
          >
            Use {formatMoney(sum)} as the amount
          </Button>
        )}
        <p className="tabular-nums">
          Remaining: <strong className={cn(rest !== null && !isZero(rest) && "text-red-700")}>{rest === null ? "-" : formatMoney(rest)}</strong>
        </p>
      </div>
    </>
  );
}
