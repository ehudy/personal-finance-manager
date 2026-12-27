import { useRef, useState } from "react";
import { type Account, ApiProblem, type LotDetails, type TradeFields, type TradePreview } from "../../api/client";
import { ConfirmChanges } from "../../components/ConfirmChanges";
import { DialogHost, useClose, useDialogs } from "../../components/dialogs";
import { AmountField, CalculatedField, CheckField, DateField, Field, SelectField, TextField } from "../../components/fields";
import { FormDialog } from "../../components/FormDialog";
import { OneLine } from "../../components/inputs";
import { Money } from "../../components/Money";
import { Suggest } from "../../components/Suggest";
import { useForm } from "../../components/useForm";
import { cn } from "../../lib/cn";
import { formatDay, readDay } from "../../lib/dates";
import { formatMoney, formatNumber, isNegative, negate } from "../../lib/money";
import { describeRate } from "../../lib/rates";
import { byName } from "../../lib/sort";
import { RateField } from "../rates/RateField";
import { NewCategoryDialog } from "../register/NewCategoryDialog";
import { suggestSides } from "../register/sides";
import { SecurityDialog, unitOf } from "./SecurityDialog";
import { SecurityInput } from "./SecurityInput";
import {
  type Action, ACTIONS, type ChosenLots, type Figure, FIGURES, has, type Method, METHODS, readTrade, type TypedTrade,
} from "./trade";
import { useSaveTrade, useTradeLists, useTradePreview } from "./useTrade";

export interface TradeTarget {
  transactionId: number;
  version: number;
  /** What it takes now, if the shares were chosen one by one. */
  lots: ChosenLots;
}

interface TradeDialogProps {
  initial: TypedTrade;
  /** The transaction that is changed. Without it, a new one is entered. */
  target?: TradeTarget | null;
  onSaved: (transactionId: number, fields: TradeFields) => void;
}

const HEAD = "px-2 py-1 text-right font-medium text-slate-600";
const CELL = "px-2 py-0.5 text-right tabular-nums";

/** The purchases from which the shares are taken. With the last method, the user chooses them here. */
function Lots({ lots, chosen, onChoose }: {
  lots: readonly LotDetails[]; chosen: ChosenLots | null; onChoose: (lot: string, text: string) => void;
}) {
  if (lots.length === 0) return null;
  return (
    <div className="max-h-52 overflow-y-auto rounded-md border border-slate-200">
      <table className="w-full text-sm">
        <thead className="sticky top-0 bg-slate-100">
          <tr>
            <th className={cn(HEAD, "text-left")}>Bought on</th>
            <th className={HEAD}>Shares held</th>
            <th className={HEAD}>Their cost</th>
            <th className={cn(HEAD, "w-32")}>Taken</th>
            <th className={HEAD}>Cost of these</th>
          </tr>
        </thead>
        <tbody>
          {lots.map((lot) => (
            <tr key={lot.lot_id} className="border-t border-slate-100">
              <td className="px-2 py-0.5 tabular-nums">{formatDay(lot.acquired_on)}</td>
              <td className={CELL}>{formatNumber(lot.quantity)}</td>
              <td className={CELL}>
                <Money amount={lot.cost} />
              </td>
              <td className={CELL}>
                {chosen === null ? lot.taken && formatNumber(lot.taken) : (
                  <OneLine
                    aria-label={`Taken from the purchase of ${formatDay(lot.acquired_on)}`}
                    inputMode="decimal"
                    className="h-7 text-right tabular-nums"
                    value={chosen[lot.lot_id] ?? ""}
                    onChange={(text) => {
                      onChoose(String(lot.lot_id), text);
                    }}
                  />
                )}
              </td>
              <td className={CELL}>{lot.taken_cost && <Money amount={lot.taken_cost} />}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Result({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-slate-600">{label}</dt>
      <dd className="font-medium tabular-nums">{children}</dd>
    </div>
  );
}

/** Which one of the four values follows from the others. */
function ChooseFigure({ value, onChoose }: { value: Figure; onChoose: (figure: Figure) => void }) {
  return (
    <div role="radiogroup" aria-label="Which value is calculated" className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
      <span className="font-medium text-slate-600">Calculate</span>
      {FIGURES.map(({ id, name }) => (
        <label key={id} className="flex items-center gap-1.5">
          <input
            type="radio"
            name="calculated"
            className="size-4 accent-accent"
            aria-label={`Calculate: ${name}`} // the field itself has the same name
            checked={id === value}
            onChange={() => {
              onChoose(id);
            }}
          />
          {name}
        </label>
      ))}
      <span className="text-slate-600">from the other three</span>
    </div>
  );
}

/** What another account pays for the commission, and how much that is for the shares. */
function Fee({ preview, currency, payer }: { preview: TradePreview; currency: string; payer: Account }) {
  if (preview.fee_amount === null || preview.commission === null) return null;
  return (
    <Result label={`Commission from ${payer.name}`}>
      <Money amount={preview.fee_amount} currency={payer.currency_code} />
      {preview.fee_rate !== null && (
        <span className="ml-2 text-sm font-normal text-slate-600" title={describeRate(preview.fee_rate)}>
          = <Money amount={preview.commission} currency={currency} />
        </span>
      )}
    </Result>
  );
}

/** What follows from the typed transaction, before it is saved. */
function Results({ preview, kind, currency, cash, payer }: {
  preview: TradePreview | null; kind: Action; currency: string;
  /** The accounts that pay for the shares and for the commission, if they are not the same. */
  cash: Account | undefined; payer: Account | undefined;
}) {
  const before = preview?.quantity_before ?? null;
  const place = payer && cash && payer.id !== cash.id ? cash.name : null;
  return (
    <section aria-label="What it means" className="sticky bottom-0 rounded-md border border-slate-300 bg-slate-50 px-3 py-2">
      {preview === null ? (
        <p className="text-sm text-slate-600">The result appears here as soon as everything is filled in.</p>
      ) : (
        <dl className="flex flex-wrap gap-x-8 gap-y-2">
          {has(kind, "price") && preview.amount !== null && preview.price !== null && (
            <Result label="Shares × price">
              <Money amount={preview.amount} currency={currency} />
              <span className="ml-2 text-sm font-normal text-slate-600">at {formatNumber(preview.price)}</span>
            </Result>
          )}
          {payer && <Fee preview={preview} currency={currency} payer={payer} />}
          {has(kind, "total") && preview.total !== null && (
            <Result label={kind === "sell" ? "Total after commission" : "Total cost"}>
              <Money amount={preview.total} currency={currency} />
            </Result>
          )}
          {preview.net !== null && (
            <Result label={isNegative(preview.net) ? `To pay ${place ? `from ${place}` : "in all"}` : `To receive ${place ? `in ${place}` : "in all"}`}>
              <Money amount={isNegative(preview.net) ? negate(preview.net) : preview.net} currency={currency} />
            </Result>
          )}
          {preview.cost !== null && (
            <Result label="Cost of these shares">
              <Money amount={preview.cost} currency={currency} />
            </Result>
          )}
          {preview.gain !== null && (
            <Result label={isNegative(preview.gain) ? "Loss, after commission" : "Gain, after commission"}>
              <Money amount={preview.gain} currency={currency} />
            </Result>
          )}
          {before !== null && preview.quantity_after !== null && (
            <Result label="Shares held">
              {formatNumber(before)} → {formatNumber(preview.quantity_after)}
            </Result>
          )}
        </dl>
      )}
      {preview?.left_over != null && (
        <p className="mt-1 text-sm text-slate-600">
          Only whole shares: <Money amount={preview.left_over} currency={currency} /> of the total {kind === "sell" ? "are missing" : "are left over"}.
        </p>
      )}
      {preview?.rounding != null && (
        <p className="mt-1 text-sm text-slate-600">
          Rounding: the amount is <Money amount={isNegative(preview.rounding) ? negate(preview.rounding) : preview.rounding} currency={currency} />{" "}
          {isNegative(preview.rounding) ? "less" : "more"} than shares × price.
        </p>
      )}
      {preview !== null && preview.effects.length > 0 && (
        <div className="mt-2 border-t border-amber-200 pt-2 text-sm text-amber-900">
          <p className="font-medium">This also changes later transactions. You will be asked before it is saved.</p>
          <ul className="max-h-32 list-disc overflow-y-auto pl-5">
            {preview.effects.map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function TradeForm({ initial, target = null, onSaved }: TradeDialogProps) {
  const close = useClose();
  const dialogs = useDialogs();
  const lists = useTradeLists();
  const { accounts, brokers, preferences, accountOf, securityOf, sidesFor } = lists;
  const [firstLots] = useState<ChosenLots>(target?.lots ?? {});
  const [lots, setLots] = useState(firstLots);
  const confirmed = useRef<string | null>(null);
  const [question, setQuestion] = useState<ApiProblem | null>(null);
  const save = useSaveTrade(target);
  const form = useForm({
    initial: { ...initial },
    read: (values) => readTrade(values, lots),
    send: async (fields: TradeFields) => {
      try {
        return { id: await save(fields, confirmed.current), fields };
      } catch (problem) {
        if (problem instanceof ApiProblem && problem.confirmation !== null) setQuestion(problem);
        throw problem;
      } finally {
        confirmed.current = null; // the user agreed only with these consequences
      }
    },
    onSaved: ({ id, fields }) => {
      close();
      onSaved(id, fields);
    },
  });
  const typed = form.values as unknown as TypedTrade;
  const { text, set } = form;
  const { kind } = typed;
  const uses = (part: Parameters<typeof has>[1]) => has(kind, part);
  const { preview, problem: previewProblem } = useTradePreview(typed, lots, target?.transactionId ?? null);

  const own = accountOf(typed.account);
  const security = securityOf(typed.security);
  const currency = security?.currency_code ?? own?.currency_code ?? preferences.base_currency;
  const isUsable = (id: string) => (account: { id: number; is_archived: boolean }) => !account.is_archived || String(account.id) === id;
  const usualCash = own?.linked_account_id == null ? own : accountOf(String(own.linked_account_id));
  const cash = typed.cash_account === "" ? usualCash : accountOf(typed.cash_account);
  const isExchange = uses("cash_account") && cash !== undefined && cash.currency_code !== currency;
  const payer = uses("fee_account") && typed.fee_account !== "" ? accountOf(typed.fee_account) : undefined;
  const isForeignFee = payer !== undefined && payer.currency_code !== currency;
  const usualMethod: Method = own?.cost_method ?? preferences.cost_method;
  const method = typed.cost_method === "" ? usualMethod : (typed.cost_method as Method);
  const takes = uses("cost_method");
  const isChanged = form.isChanged || JSON.stringify(lots) !== JSON.stringify(firstLots);
  const nameOf = (one: { name: string; currency_code: string }) => `${one.name} (${one.currency_code})`;
  const standard = accounts.filter(({ id, account_type_id }) =>
    id !== own?.id && lists.types.find((type) => type.id === account_type_id)?.behavior === "standard");

  /** What was calculated until now becomes a typed value, and can be changed from now on. */
  function setCalculated(next: Figure) {
    if (next === typed.calculated) return;
    const known: Record<Figure, string> = {
      quantity: preview?.quantity ? formatNumber(preview.quantity) : "", price: preview?.price ? formatNumber(preview.price) : "",
      commission: preview?.commission ? formatMoney(preview.commission) : "", total: preview?.total ? formatMoney(preview.total) : "",
    };
    const figures = { quantity: typed.quantity, price: typed.price || known.price, commission: typed.commission, total: typed.total };
    set({ ...figures, [typed.calculated]: known[typed.calculated], [next]: "", calculated: next, amount: "" });
  }

  /** With another action, some fields disappear. What was typed there must not come back unseen. */
  function setKind(next: Action) {
    const isOtherCategory = has(next, "category") && (next === "interest") !== (kind === "interest");
    set({ kind: next, ...(isOtherCategory && { category: "", category_text: "" }), ...(!has(next, "cost_method") && { cost_method: "" }) });
  }

  /** One of the four values: a field, or what follows from the others. */
  function figure(id: Figure, name: string) {
    if (typed.calculated === id) {
      const value = preview?.[id] ?? null;
      const isMoney = id === "commission" || id === "total";
      return <CalculatedField key={id} label={name} value={value === null ? "" : isMoney ? formatMoney(value) : formatNumber(value)} />;
    }
    if (id === "commission" || id === "total") {
      const follows = id === "commission" && isForeignFee && typed.commission === "" ? preview?.commission : null;
      return <AmountField key={id} label={name} currency={currency} placeholder={follows ? formatMoney(follows) : ""} {...text(id)} />;
    }
    const follows = id === "price" && typed.price === "" ? preview?.price : null;
    return (
      <Field key={id} label={name} error={text(id).error}>
        {(attributes) => (
          <OneLine
            {...attributes}
            inputMode="decimal"
            className="text-right tabular-nums"
            placeholder={follows ? formatNumber(follows) : ""}
            value={typed[id]}
            onChange={text(id).onChange}
          />
        )}
      </Field>
    );
  }

  return (
    <FormDialog
      title={target === null ? "New investment transaction" : "Edit investment transaction"}
      className="w-200"
      help="investments#calculating-one-value-from-the-others"
      form={{ ...form, isChanged, problem: question === null ? form.problem : null }}
    >
      <div className="grid grid-cols-3 gap-3">
        <SelectField
          label="Action"
          value={kind}
          disabled={target !== null}
          options={ACTIONS.map(({ id, name }) => ({ value: id, label: name }))}
          onChange={(value) => {
            setKind(value as Action);
          }}
        />
        {uses("account") ? (
          <SelectField
            label={kind === "share_transfer" ? "From account" : "Investment account"}
            {...text("account")}
            options={brokers.filter(isUsable(typed.account)).map((one) => ({ value: String(one.id), label: nameOf(one) }))}
          />
        ) : (
          <p className="pt-6 text-sm text-slate-600">A split applies to every account.</p>
        )}
        <DateField label="Date" {...text("date")} />
      </div>
      <div className="grid grid-cols-6 gap-3">
        <div className={uses("total") ? "col-span-2" : uses("quantity") ? "col-span-4" : "col-span-6"}>
          <Field
            label={kind === "interest" || kind === "fee" ? "Security, if it belongs to one" : "Security"}
            error={text("security").error}
            hint={security && `Prices in ${unitOf(security)}`}
          >
            {(attributes) => (
              <SecurityInput
                {...attributes}
                autoFocus={typed.security === ""}
                value={typed.security_text}
                onChoose={(security_text, id) => {
                  set({ security_text, security: id, rate: "" });
                }}
                onCreate={(name) => {
                  dialogs.open(
                    <SecurityDialog
                      name={name}
                      onCreated={(id, own_name) => {
                        set({ security: String(id), security_text: own_name });
                      }}
                    />,
                  );
                }}
              />
            )}
          </Field>
        </div>
        {uses("total") && FIGURES.map(({ id, name }) => figure(id, name))}
        {uses("quantity") && !uses("total") && <div className="col-span-2">{figure("quantity", "Shares")}</div>}
      </div>
      {uses("total") && <ChooseFigure value={typed.calculated} onChoose={setCalculated} />}
      {uses("to_account") && (
        <SelectField
          label="To account"
          {...text("to_account")}
          options={brokers
            .filter((one) => one.id !== own?.id && isUsable(typed.to_account)(one))
            .map((one) => ({ value: String(one.id), label: nameOf(one) }))}
          hint="The shares keep their purchase dates and their cost. There is no gain or loss."
        />
      )}
      {uses("split_new") && (
        <div className="grid grid-cols-3 gap-3">
          <TextField label="New shares" {...text("split_new")} />
          <TextField label="for old shares" {...text("split_old")} hint="A 2-for-1 split has 2 new shares for 1 old one." />
        </div>
      )}
      <div className="grid grid-cols-3 gap-3">
        {uses("total") && typed.calculated === "total" && (
          <AmountField label="Amount before fees" hint="Instead of the price" currency={currency} {...text("amount")} />
        )}
        {uses("amount") && !uses("price") && (
          <AmountField
            label={kind === "shares_in" ? "Original cost of all these shares" : `Amount${uses("tax_withheld") ? " before tax" : ""}`}
            currency={currency}
            {...text("amount")}
          />
        )}
        {uses("tax_withheld") && (
          <AmountField label="Tax withheld" hint="Already deducted by the broker" currency={currency} {...text("tax_withheld")} />
        )}
        {uses("acquired_on") && (
          <DateField label="Originally bought on" {...text("acquired_on")} hint="Empty means the date above." />
        )}
        {uses("category") && (
          <Field label={kind === "interest" ? "Income category" : "Expense category"} error={text("category").error}>
            {(attributes) => (
              <Suggest
                {...attributes}
                opensWhenEmpty
                value={typed.category_text}
                onChange={(category_text) => {
                  set({ category_text, category: "" });
                }}
                find={(name) => ({
                  list: [
                    ...suggestSides(sidesFor(kind), name).map((choice) => ({
                      key: choice.text,
                      text: choice.text,
                      choose: () => {
                        set({ category_text: choice.text, category: String(choice.category_id) });
                      },
                    })),
                    {
                      key: "new", text: "New category ...", isCommand: true,
                      choose: () => {
                        dialogs.open(
                          <NewCategoryDialog
                            name={name}
                            isIncome={kind === "interest"}
                            onCreated={(id) => {
                              set({ category: String(id), category_text: name });
                            }}
                          />,
                        );
                      },
                    },
                  ],
                  isFirstTaken: name.trim() !== "" && suggestSides(sidesFor(kind), name).length > 0,
                })}
              />
            )}
          </Field>
        )}
        {uses("cash_account") && (
          <SelectField
            label={kind === "buy" || kind === "fee" || kind === "reinvest" ? "Paid from" : "Paid to"}
            {...text("cash_account")}
            options={[
              { value: "", label: usualCash ? nameOf(usualCash) : "The cash of this account" },
              ...standard
                .filter((one) => one.id !== usualCash?.id && isUsable(typed.cash_account)(one))
                .sort(byName)
                .map((one) => ({ value: String(one.id), label: nameOf(one) })),
              // An older transaction can still use the cash of the account itself.
              ...(own && own.id !== usualCash?.id && typed.cash_account === String(own.id) ? [{ value: String(own.id), label: nameOf(own) }] : []),
            ]}
          />
        )}
        {isExchange && (
          <AmountField label={`Amount in ${cash.currency_code}`} hint="As the bank calculated it" currency={cash.currency_code} {...text("cash_amount")} />
        )}
        {uses("fee_account") && (
          <SelectField
            label="Commission paid from"
            value={typed.fee_account}
            error={text("fee_account").error}
            onChange={(fee_account) => {
              set({ fee_account, fee_amount: "" });
            }}
            options={[
              { value: "", label: kind === "sell" ? "The money for the shares" : "The same account as the shares" },
              ...[...standard, ...(own?.linked_account_id === null ? [own] : [])]
                .filter((one) => (one.id !== cash?.id || isExchange) && isUsable(typed.fee_account)(one))
                .sort(byName)
                .map((one) => ({ value: String(one.id), label: nameOf(one) })),
            ]}
          />
        )}
        {isForeignFee && (
          <AmountField
            label={`Commission in ${payer.currency_code}`}
            hint={preview?.fee_rate ? describeRate(preview.fee_rate) : `What ${payer.name} pays`}
            currency={payer.currency_code}
            placeholder={typed.fee_amount === "" && preview?.fee_amount ? formatMoney(preview.fee_amount) : ""}
            {...text("fee_amount")}
          />
        )}
      </div>
      {currency !== preferences.base_currency && kind !== "split" && (
        <RateField
          currency={currency}
          base={preferences.base_currency}
          day={readDay(typed.date)}
          error={text("rate").error}
          value={typed.rate}
          onChange={text("rate").onChange}
        />
      )}
      {takes && (
        <>
          <SelectField
            label="Cost method"
            {...text("cost_method")}
            options={[
              { value: "", label: `${METHODS[usualMethod].name}, the usual one` },
              ...Object.entries(METHODS)
                .filter(([value]) => value !== usualMethod)
                .map(([value, { name }]) => ({ value, label: name })),
              ...(typed.cost_method === usualMethod ? [{ value: usualMethod, label: METHODS[usualMethod].name }] : []),
            ]}
            hint={METHODS[method].note}
          />
          {target !== null && method !== "specific" && (
            <CheckField
              label="Choose the shares again. Otherwise, it keeps those that it has taken before."
              checked={typed.chooses_again}
              onChange={(chooses_again) => {
                set({ chooses_again });
              }}
            />
          )}
          <LotsOf
            preview={preview}
            typed={typed}
            transactionId={target?.transactionId ?? null}
            chosen={method === "specific" ? lots : null}
            onChoose={(lot, value) => {
              setLots((old) => ({ ...old, [lot]: value }));
            }}
          />
        </>
      )}
      <div className="grid grid-cols-3 gap-3">
        <div className="col-span-2">
          <TextField label="Comment" {...text("comment")} />
        </div>
        <TextField label="Ref" {...text("reference")} />
      </div>
      <Results preview={preview} kind={kind} currency={currency} cash={cash} payer={payer} />
      {previewProblem !== null && form.problem === null && previewProblem.code !== "lots_wrong" && (
        <p className="text-sm text-amber-800">
          {previewProblem.message} {previewProblem.advice}
        </p>
      )}
      {question !== null && (
        <ConfirmChanges
          problem={question}
          action="Save"
          isBusy={form.isSaving}
          onClose={() => {
            setQuestion(null);
          }}
          onConfirm={() => {
            confirmed.current = question.confirmation;
            setQuestion(null);
            form.submit();
          }}
        />
      )}
    </FormDialog>
  );
}

/** While the user is still choosing the purchases, the usual method shows which ones there are. */
function LotsOf({ preview, typed, transactionId, chosen, onChoose }: {
  preview: TradePreview | null; typed: TypedTrade; transactionId: number | null; chosen: ChosenLots | null;
  onChoose: (lot: string, text: string) => void;
}) {
  const isChoosing = chosen !== null && preview === null;
  const { preview: possible } = useTradePreview(isChoosing ? { ...typed, cost_method: "fifo", chooses_again: true } : null, {}, transactionId);
  const found = preview?.lots ?? possible?.lots ?? [];
  const shown = isChoosing ? found.map((lot) => ({ ...lot, taken: null, taken_cost: null })) : found;
  return <Lots lots={shown} chosen={chosen} onChoose={onChoose} />;
}

/** An investment transaction with all its details, and what it means. */
export function TradeDialog(props: TradeDialogProps) {
  return (
    // The windows for a new security and a new category can open above this one.
    <DialogHost>
      <TradeForm {...props} />
    </DialogHost>
  );
}
