import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import {
  ApiProblem, changeSchedule, createSchedule, type Rhythm, type Row, type Schedule, type ScheduleFields,
} from "../../api/client";
import { scheduleDatesQuery, useChange } from "../../api/queries";
import { DialogHost, useClose } from "../../components/dialogs";
import { CheckField, DateField, SelectField, TextField } from "../../components/fields";
import { FormDialog } from "../../components/FormDialog";
import { notify } from "../../components/Notices";
import { formatDay, moveDay, readDay, today } from "../../lib/dates";
import { textOf, textOfPlan } from "../register/entry";
import { EntryParts } from "../register/EntryParts";
import type { Sides } from "../register/sides";
import { beginNew, type EntryState, refused, useEntry } from "../register/useEntry";
import { FREQUENCIES, UNITS } from "./rhythm";

/** When it comes again, and what happens then. */
interface Plan {
  frequency: string;
  interval: string;
  unit: Schedule["unit"];
  ends: "never" | "date" | "times";
  end_date: string;
  times: string;
  is_variable: boolean;
  is_automatic: boolean;
  remind_days: string;
}

interface Start {
  entry: EntryState;
  plan: Plan;
  /** The recurring transaction that is changed. */
  schedule: Schedule | null;
  /** The day of the entry from which this was made. It is already in the register. */
  entered: string | null;
}

const MONTHLY: Plan = {
  frequency: "month-1", interval: "1", unit: "month", ends: "never", end_date: "", times: "12", is_variable: false, is_automatic: true,
  remind_days: "3",
};

export const newSchedule = (accountId: number): Start => ({
  entry: beginNew(accountId, today()), plan: MONTHLY, schedule: null, entered: null,
});

/** An entry that is in a register becomes the first one of many. */
export function repeating(row: Row, sidesFor: (accountId: number) => Sides): Start {
  const { accountId, entry } = textOf(row, sidesFor(row.entered_in ?? 0));
  const start = { ...entry, reference: "", rate: "", original_currency: "", original_amount: "" };
  return {
    entry: { ...beginNew(accountId, row.date), entry: start, start, payee: { id: row.payee_id, name: row.payee } },
    plan: MONTHLY, schedule: null, entered: row.date,
  };
}

export function existing(schedule: Schedule, sides: Sides): Start {
  const { unit, interval, end_date, times, is_variable, is_automatic, remind_days } = schedule;
  const entry = textOfPlan({ ...schedule, date: schedule.start_date }, sides);
  const frequency = `${unit}-${interval}`;
  return {
    entry: { ...beginNew(schedule.account_id, schedule.start_date), entry, start: entry, payee: { id: schedule.payee_id, name: schedule.payee } },
    plan: {
      frequency: FREQUENCIES.some(({ value }) => value === frequency) ? frequency : "custom",
      interval: String(interval), unit, ends: end_date !== null ? "date" : times !== null ? "times" : "never",
      end_date: end_date === null ? "" : formatDay(end_date), times: String(times ?? 12), is_variable, is_automatic,
      remind_days: String(remind_days),
    },
    schedule, entered: null,
  };
}

const count = (text: string, most: number) => {
  const number = /^\d{1,5}$/.test(text.trim()) ? Number.parseInt(text, 10) : 0;
  return number >= 1 && number <= most ? number : null;
};

type Mistakes = Partial<Record<"interval" | "end_date" | "times", string>>;

function readPlan(plan: Plan): { rhythm: Pick<Rhythm, "unit" | "interval" | "end_date" | "times"> } | { mistakes: Mistakes } {
  const [unit, usual] = plan.frequency.split("-") as [Schedule["unit"], string?];
  const interval = usual === undefined ? count(plan.interval, 1000) : Number.parseInt(usual, 10);
  const end_date = plan.ends === "date" ? readDay(plan.end_date) : null;
  const times = plan.ends === "times" ? count(plan.times, 10_000) : null;
  const mistakes: Mistakes = {
    ...(interval === null && { interval: "A number from 1 to 1000." }),
    ...(plan.ends === "date" && end_date === null && { end_date: "Enter a date." }),
    ...(plan.ends === "times" && times === null && { times: "A number from 1 to 10000." }),
  };
  if (interval === null || Object.keys(mistakes).length > 0) return { mistakes };
  return { rhythm: { unit: usual === undefined ? plan.unit : unit, interval, end_date, times } };
}

const REMINDERS = [["0", "On the day"], ["1", "1 day before"], ["3", "3 days before"], ["7", "1 week before"], ["14", "2 weeks before"], ["30", "30 days before"]];

function ScheduleForm({ initial }: { initial: Start }) {
  const { schedule, entered } = initial;
  const close = useClose();
  const [state, setState] = useState(initial.entry);
  const [plan, setPlan] = useState(initial.plan);
  const [withPassed, setWithPassed] = useState(false);
  const [mistakes, setMistakes] = useState<Mistakes>({});
  const [refusals, setRefusals] = useState(0);
  // A draft of an entry would be offered in the register, but this is no entry.
  const editor = useEntry(state, setState, true);
  const change = useChange((send: () => Promise<unknown>) => send());

  const now = today();
  const yesterday = moveDay(now, "-") ?? now;
  const first = readDay(state.entry.date);
  const result = readPlan(plan);
  // For a change, everything up to today is already decided. Otherwise, only the entry from which this was made.
  const done = schedule === null ? entered : now;
  const rhythm: Rhythm | null = first !== null && "rhythm" in result ? { ...result.rhythm, start_date: first, after: done } : null;
  const { data: dates } = useQuery({
    ...scheduleDatesQuery(rhythm ?? { start_date: now, unit: "month", interval: 1, end_date: null, times: null, after: null }),
    enabled: rhythm !== null,
    placeholderData: (old) => old,
  });

  const set = (changes: Partial<Plan>) => {
    setPlan((old) => ({ ...old, ...changes }));
    setMistakes({});
  };
  const text = (name: "interval" | "end_date" | "times") => ({
    value: plan[name], error: mistakes[name], onChange: (value: string) => { set({ [name]: value }); },
  });

  function submit() {
    const read = editor.read();
    if ("mistakes" in result) setMistakes(result.mistakes);
    if ("mistakes" in read || "mistakes" in result) {
      setRefusals((old) => old + 1);
      return;
    }
    const fields: ScheduleFields = {
      ...read.fields, ...result.rhythm, is_variable: plan.is_variable, is_automatic: plan.is_automatic,
      remind_days: Number.parseInt(plan.remind_days, 10),
    };
    const passedAreDone = !withPassed && (entered === null || entered < yesterday) ? yesterday : entered;
    change.start(
      () => schedule === null
        ? createSchedule({ ...fields, entered_until: passedAreDone })
        : changeSchedule(schedule.id, { ...fields, version: schedule.version }),
      {
        onSuccess: () => {
          close();
          notify(schedule === null ? "The recurring transaction was created." : "The change is saved, for all later dates.");
        },
        onError: (problem) => {
          if (problem instanceof ApiProblem && problem.field === "end_date") setMistakes({ end_date: problem.message });
          else setState((old) => refused(old, problem));
          setRefusals((old) => old + 1);
        },
      },
    );
  }

  const passed = schedule === null && rhythm !== null && dates ? dates.passed : 0;
  const isPlanChanged = Object.entries(initial.plan).some(([name, value]) => plan[name as keyof Plan] !== value);
  return (
    <FormDialog
      title={schedule === null ? "New recurring transaction" : "Change the recurring transaction"}
      className="w-220"
      form={{
        refusals, submit, isSaving: change.isPending, problem: state.problem,
        isChanged: editor.hasChanged || isPlanChanged || state.accountId !== initial.entry.accountId,
      }}
    >
      <EntryParts state={state} editor={editor} first={schedule === null && entered === null ? "account" : "date"} isPlan />
      <div className="grid grid-cols-4 items-start gap-3 border-t border-slate-200 pt-3 max-md:grid-cols-2">
        <SelectField
          label="Repeats"
          value={plan.frequency}
          options={[...FREQUENCIES, { value: "custom", label: "Custom ..." }]}
          onChange={(frequency) => { set({ frequency }); }}
        />
        {plan.frequency === "custom" && (
          <div className="grid grid-cols-2 gap-2">
            <TextField label="Every" {...text("interval")} />
            <SelectField label="Unit" value={plan.unit} options={UNITS} onChange={(unit) => { set({ unit: unit as Plan["unit"] }); }} />
          </div>
        )}
        <SelectField
          label="Ends"
          value={plan.ends}
          options={[
            { value: "never", label: "Never" }, { value: "date", label: "On a date" },
            { value: "times", label: "After a number of times" },
          ]}
          onChange={(ends) => { set({ ends: ends as Plan["ends"] }); }}
        />
        {plan.ends === "date" && <DateField label="Last date" {...text("end_date")} />}
        {plan.ends === "times" && <TextField label="Number of times" {...text("times")} />}
      </div>
      <div className="grid grid-cols-4 items-start gap-3 max-md:grid-cols-2">
        <SelectField
          label="Amount"
          value={plan.is_variable ? "variable" : "fixed"}
          options={[{ value: "fixed", label: "Always the same" }, { value: "variable", label: "Varies, this is an estimate" }]}
          onChange={(value) => { set({ is_variable: value === "variable", is_automatic: value === "fixed" }); }}
        />
        <SelectField
          label="On its date"
          value={plan.is_automatic ? "automatic" : "approve"}
          options={[{ value: "automatic", label: "Enter it automatically" }, { value: "approve", label: "Wait for my approval" }]}
          onChange={(value) => { set({ is_automatic: value === "automatic" }); }}
        />
        <SelectField
          label="Remind me"
          value={plan.remind_days}
          options={[
            ...REMINDERS.map(([value = "", label = ""]) => ({ value, label })),
            ...(REMINDERS.some(([value]) => value === plan.remind_days)
              ? [] : [{ value: plan.remind_days, label: `${plan.remind_days} days before` }]),
          ]}
          onChange={(remind_days) => { set({ remind_days }); }}
        />
      </div>
      {plan.is_variable && plan.is_automatic && (
        <p className="text-sm text-amber-800">The estimate will be entered. You have to correct the amount yourself afterwards.</p>
      )}
      <div className="rounded-md bg-slate-50 px-3 py-2 text-sm text-slate-700">
        <p aria-live="polite">
          {rhythm === null || !dates
            ? "The next dates appear here."
            : dates.next.length === 0
              ? "There is no date left."
              : `Next: ${dates.next.map(formatDay).join(", ")}${dates.next.length === 4 ? " ..." : ""}`}
        </p>
        {passed > 0 && (
          <div className="mt-1">
            <CheckField
              label={passed === 1 ? "Also enter the one date that has already passed" : `Also enter the ${passed} dates that have already passed`}
              checked={withPassed}
              onChange={setWithPassed}
            />
          </div>
        )}
      </div>
    </FormDialog>
  );
}

export function ScheduleDialog({ initial }: { initial: Start }) {
  return (
    // A window for a new category can open above this one.
    <DialogHost>
      <ScheduleForm initial={initial} />
    </DialogHost>
  );
}
