import { useState } from "react";
import { flushSync } from "react-dom";
import type { Account, Completion, Statement } from "../../api/client";
import { useClose } from "../../components/dialogs";
import { CheckField, type Choice, ChoiceField, LongTextField } from "../../components/fields";
import { FormDialog } from "../../components/FormDialog";
import { Money } from "../../components/Money";
import { type Errors, useForm } from "../../components/useForm";
import { formatDay } from "../../lib/dates";
import { formatMoney, isZero } from "../../lib/money";
import { quoted } from "../../lib/names";
import { ADJUSTMENT } from "../register/sides";

type Way = "continue" | "document" | "adjust";

/** The entry that the third way makes, exactly as it will stand in the register. */
function Proposal({ statement, account }: { statement: Statement; account: Account }) {
  const { needed_adjustment, statement_end, adjustment, closing_balance } = statement;
  return (
    <div className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2">
      <p className="mb-1 font-medium">
        {adjustment ? `The adjustment of ${formatMoney(adjustment.amount, account.currency_code)} becomes this entry:` : "This entry will be added:"}
      </p>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-0.5 text-sm">
        <dt className="text-slate-600">Account</dt>
        <dd><bdi>{account.name}</bdi></dd>
        <dt className="text-slate-600">Date</dt>
        <dd className="tabular-nums">{formatDay(statement_end)}</dd>
        <dt className="text-slate-600">Category</dt>
        <dd>{ADJUSTMENT}</dd>
        <dt className="text-slate-600">Amount</dt>
        <dd className="font-semibold tabular-nums"><Money amount={needed_adjustment} currency={account.currency_code} /></dd>
        <dt className="text-slate-600">New balance</dt>
        <dd className="tabular-nums"><Money amount={closing_balance} currency={account.currency_code} />, as on the statement</dd>
      </dl>
    </div>
  );
}

/**
 * A statement that does not add up. The user goes on looking, or records the difference with its reason, or balances
 * it with an entry. That entry is made only after the user has seen it and agreed.
 */
export function DifferenceDialog({ statement, account, send, onSaved }: {
  statement: Statement; account: Account; send: (seen: Completion) => Promise<null>; onSaved: () => void;
}) {
  const close = useClose();
  const [way, setWay] = useState<Way>("continue");
  const { difference, needed_adjustment, adjustment, status, is_latest } = statement;
  const isOpen = status === "in_progress";
  const isExplained = isZero(needed_adjustment); // an earlier adjustment is no longer needed
  const money = (amount: string) => formatMoney(amount, account.currency_code);

  const initial: { note: string; agreed: boolean } = { note: statement.note ?? adjustment?.reason ?? "", agreed: false };
  const form = useForm({
    initial,
    read: ({ note, agreed }): { fields: Completion } | { errors: Errors } => {
      const isAdjusted = way === "adjust";
      if (note.trim() === "" && !(isAdjusted && isExplained)) {
        return { errors: { note: "Say why there is a difference, so that you still know it later." } };
      }
      if (isAdjusted && !agreed) return { errors: { agreed: "Confirm the change of the register first." } };
      return { fields: { difference, note: note.trim() || null, adjustment: isAdjusted ? needed_adjustment : null } };
    },
    send,
    onSaved: () => {
      flushSync(close); // at once, so that the form does not ask whether it may be left
      onSaved();
    },
  });

  const choices: Choice<Way>[] = [
    {
      value: "continue", label: "Continue reconciliation",
      explanation: "Go back to the entries. Usually one is missing, was entered twice, or has another amount.",
    },
    {
      value: "document", label: "Complete with a documented discrepancy",
      explanation: "The difference and your reason are recorded with the statement. No entry is added.",
    },
    ...(!isOpen ? [] : [isExplained ? {
      value: "adjust" as const, label: "Remove the adjustment and complete",
      explanation: "The other ticked entries already lead to the closing balance, so the earlier adjustment is no longer needed.",
    } : {
      value: "adjust" as const, label: `${adjustment ? "Change the" : "Create a"} balance adjustment and complete`,
      explanation: "An entry in the register balances the difference. Reports show it apart from income and expenses.",
    }]),
  ];
  const agreement = isExplained
    ? `Move the adjustment of ${money(adjustment?.amount ?? "0.00")} to the recycle bin`
    : `${adjustment ? "Change the entry in" : "Add this entry to"} the register of ${quoted(account.name)}`;
  const label = {
    continue: "Continue", document: "Complete with the discrepancy",
    adjust: isExplained ? "Remove and complete" : adjustment ? "Change and complete" : "Create and complete",
  }[way];

  return (
    <FormDialog
      title="The statement does not match yet"
      submitLabel={label}
      help="reconciliation#when-a-difference-remains"
      form={way === "continue" ? { ...form, submit: close } : form}
    >
      <p>
        The ticked entries lead to <strong className="font-semibold">{money(statement.cleared_balance)}</strong>, but
        the statement ends with <strong className="font-semibold">{money(statement.closing_balance)}</strong>. The remaining
        difference is <strong className="font-semibold">{money(difference)}</strong>.
      </p>
      <ChoiceField label="How do you want to go on?" name="way" choices={choices} value={way} onChange={setWay} />
      {way === "adjust" && (isExplained ? null : <Proposal statement={statement} account={account} />)}
      {way !== "continue" && !(way === "adjust" && isExplained) && (
        <LongTextField label={way === "adjust" ? "Reason for the adjustment" : "Reason for the difference"} {...form.text("note")} />
      )}
      {way === "adjust" && (
        <div>
          <CheckField label={agreement} checked={form.values.agreed} onChange={(agreed) => { form.set({ agreed }); }} />
          {form.text("agreed").error && <p role="alert" className="mt-0.5 text-sm text-red-700">{form.text("agreed").error}</p>}
        </div>
      )}
      {!isOpen && is_latest && (
        <p className="text-sm text-slate-600">
          To balance the difference with an entry instead, choose &quot;Open again&quot; on the page of the statement first.
        </p>
      )}
    </FormDialog>
  );
}
