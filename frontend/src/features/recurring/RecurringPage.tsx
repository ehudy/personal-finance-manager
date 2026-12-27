import { useSuspenseQuery } from "@tanstack/react-query";
import { Ban, CalendarClock, Check, CircleOff, FilePenLine, History, Pause, Pencil, Play, Plus, SkipForward, Trash2, TriangleAlert, Undo2 } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import {
  acknowledge, deleteSchedule, enterOccurrence, type Occurrence, type Schedule, setScheduleStatus, skipOccurrence,
} from "../../api/client";
import { accountsQuery, recurringQuery, useChange } from "../../api/queries";
import { Button } from "../../components/Button";
import { DeleteDialog } from "../../components/DeleteDialog";
import { ConfirmDialog } from "../../components/Dialog";
import { useClose, useCloseUnless, useDialogs } from "../../components/dialogs";
import { Menu, type MenuItem } from "../../components/Menu";
import { Money } from "../../components/Money";
import { notify } from "../../components/Notices";
import { Page } from "../../components/Page";
import { Section } from "../../components/Section";
import { sortedByText, SortHead, useOrder } from "../../components/SortHead";
import { BODY_ROW, CELL, CELL_MENU, HEAD, HEAD_AMOUNT, HEAD_MENU, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDay, today } from "../../lib/dates";
import { textOfPlan } from "../register/entry";
import { EntryDialog } from "../register/EntryDialog";
import { type Sides, useSidesFor } from "../register/sides";
import { beginNew } from "../register/useEntry";
import { HistoryDialog, OccurrenceDialog } from "./OccurrenceDialogs";
import { describeDay, describeDistance, describeRhythm, describeSides, nameOf } from "./rhythm";
import { existing, newSchedule, ScheduleDialog } from "./ScheduleDialog";

/** The names of the account and of everything else that belongs to a schedule. */
function useNames() {
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const sidesFor = useSidesFor();
  return (schedule: Schedule) => {
    const sides = sidesFor(schedule.account_id);
    return {
      sides, name: nameOf(schedule, sides), category: describeSides(schedule, sides),
      account: accounts.find(({ id }) => id === schedule.account_id)?.name ?? "",
    };
  };
}

/** What can be done with one date. */
function useDateActions() {
  const dialogs = useDialogs();
  const enter = useChange(enterOccurrence);
  const skip = useChange(({ one, skipped }: { one: Occurrence; skipped: boolean }) => skipOccurrence(one, skipped));

  function openEntry(schedule: Schedule, one: Occurrence, sides: Sides) {
    const entry = textOfPlan({ ...schedule, date: one.date, amount: one.amount, comment: one.comment }, sides);
    dialogs.open(
      <EntryDialog
        title="Enter the recurring transaction"
        field={schedule.is_variable ? "outgoing" : null}
        initial={{
          ...beginNew(schedule.account_id, one.date), id: one.key, entry, start: entry,
          payee: { id: schedule.payee_id, name: schedule.payee },
        }}
        onSaved={() => { notify("The transaction was entered."); }}
      />,
    );
  }

  return {
    openEntry,
    /** A fixed amount is entered at once. A variable one has to be confirmed or corrected first. */
    enter: (schedule: Schedule, one: Occurrence, sides: Sides) => {
      if (schedule.is_variable && !one.is_changed) openEntry(schedule, one, sides);
      else enter.start(one, { onSuccess: () => { notify("The transaction was entered."); }, onError: notify });
    },
    items: (schedule: Schedule, one: Occurrence, sides: Sides): MenuItem[] =>
      one.state === "skipped"
        ? [{
          label: "Do not skip", icon: Undo2,
          onSelect: () => { skip.start({ one, skipped: false }, { onError: notify }); },
        }]
        : [
          { label: "Enter with changes ...", icon: FilePenLine, onSelect: () => { openEntry(schedule, one, sides); } },
          {
            label: "Change this date ...", icon: Pencil,
            onSelect: () => { dialogs.open(<OccurrenceDialog schedule={schedule} occurrence={one} />); },
          },
          { label: "Skip", icon: SkipForward, onSelect: () => { skip.start({ one, skipped: true }, { onError: notify }); } },
        ],
  };
}

/** The payee, and the comment behind it in a quieter color. */
function What({ payee, comment }: { payee: string | null; comment: string | null }) {
  return (
    <>
      {payee !== null && <bdi className="mr-2">{payee}</bdi>}
      {comment !== null && <bdi className="text-slate-500">{comment}</bdi>}
    </>
  );
}

interface DatesProps {
  label: string;
  dates: readonly Occurrence[];
  schedules: readonly Schedule[];
  /** What the last column says or offers. */
  children: (schedule: Schedule, one: Occurrence, sides: Sides) => ReactNode;
  hasMenu?: boolean;
}

function Dates({ label, dates, schedules, children, hasMenu = true }: DatesProps) {
  const namesOf = useNames();
  const actions = useDateActions();
  return (
    <table className={TABLE} aria-label={label}>
      <thead>
        <tr>
          <th className={cn(HEAD, "w-28")}>Date</th>
          <th className={cn(HEAD, "w-28 max-md:hidden")} />
          <th className={HEAD}>Payee</th>
          <th className={cn(HEAD, "max-md:hidden")}>Category</th>
          <th className={cn(HEAD, "max-md:hidden")}>Account</th>
          <th className={HEAD_AMOUNT}>Amount</th>
          <th className={cn(HEAD, "w-40")} />
          {hasMenu && (
            <th className={HEAD_MENU}>
              <span className="sr-only">Actions</span>
            </th>
          )}
        </tr>
      </thead>
      <tbody>
        {dates.map((one) => {
          const schedule = schedules.find(({ id }) => id === one.schedule_id);
          if (!schedule) return null;
          const { sides, name, category, account } = namesOf(schedule);
          const isSkipped = one.state === "skipped";
          return (
            <tr key={one.key} className={BODY_ROW}>
              <td className={cn(CELL, "tabular-nums", isSkipped && "text-slate-500 line-through")} title={describeDay(one)}>
                {formatDay(one.date)}
              </td>
              <td className={cn(CELL, "max-md:hidden", one.is_soon ? "font-medium text-accent-dark" : "text-slate-500")}>
                {describeDistance(one.date, today())}
              </td>
              <td className={CELL}>
                <What payee={schedule.payee} comment={one.comment} />
                {one.is_changed && <span className="mx-2 text-slate-500">(changed for this date)</span>}
                {one.problem !== null && (
                  <span className="flex items-start gap-1 text-amber-800">
                    <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
                    Not entered automatically. {one.problem}
                  </span>
                )}
              </td>
              <td className={cn(CELL, "max-md:hidden")}>
                <bdi>{category}</bdi>
              </td>
              <td className={cn(CELL, "max-md:hidden")}>
                <bdi>{account}</bdi>
              </td>
              <td className={cn(CELL, NUMBER)}>
                {schedule.is_variable && one.state !== "entered" && !one.is_changed && <span className="text-slate-500">about </span>}
                <Money amount={one.amount} currency={schedule.currency_code} />
              </td>
              <td className="px-2 py-0.5 text-right align-top">{children(schedule, one, sides)}</td>
              {hasMenu && (
                <td className={CELL_MENU}>
                  <Menu label={`Actions for ${name}, ${formatDay(one.date)}`} items={actions.items(schedule, one, sides)} />
                </td>
              )}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function EndDialog({ schedule, name }: { schedule: Schedule; name: string }) {
  const close = useClose();
  const change = useChange(() => setScheduleStatus(schedule.id, { version: schedule.version, status: "cancelled" }));
  const cancel = useCloseUnless(change.isRunning);
  return (
    <ConfirmDialog
      title="End this recurring transaction?"
      action="End it"
      problem={change.error}
      isBusy={change.isPending}
      onClose={cancel}
      onConfirm={() => {
        change.start(undefined, {
          onSuccess: () => {
            close();
            notify("The recurring transaction was ended.");
          },
        });
      }}
    >
      <bdi className="font-semibold">{name}</bdi> will not be entered again, and dates that still wait for your approval are
      skipped. Everything that was entered stays. To stop it only for a while, use &quot;Pause&quot;.
    </ConfirmDialog>
  );
}

const STATUS: Readonly<Record<Schedule["status"], string>> = {
  active: "", paused: "Paused", cancelled: "Ended", finished: "Finished",
};

type Column = "name" | "category" | "account" | "rhythm" | "next" | "status";

function Schedules({ schedules }: { schedules: readonly Schedule[] }) {
  const dialogs = useDialogs();
  const namesOf = useNames();
  const { order, sortBy } = useOrder<Column>();
  const change = useChange(({ schedule, status }: { schedule: Schedule; status: "active" | "paused" }) =>
    setScheduleStatus(schedule.id, { version: schedule.version, status }));

  const lines = schedules
    .map((schedule) => ({
      schedule, ...namesOf(schedule), rhythm: describeRhythm(schedule),
      next: schedule.next_date ?? "9999", // those without a next date come last
      status: STATUS[schedule.status] || (schedule.is_automatic ? "Automatic" : "With approval"),
    }))
    .sort((one, other) => one.next.localeCompare(other.next));

  const items = (schedule: Schedule, name: string, sides: Sides): MenuItem[] => {
    const isOver = schedule.status === "cancelled";
    const set = (status: "active" | "paused") => () => {
      change.start({ schedule, status }, {
        onSuccess: () => { notify(status === "paused" ? "Paused. Dates that pass now are skipped." : "It goes on from today."); },
        onError: notify,
      });
    };
    return [
      ...(isOver ? [] : [{
        label: "Change ...", icon: Pencil,
        onSelect: () => { dialogs.open(<ScheduleDialog initial={existing(schedule, sides)} />); },
      }]),
      ...(schedule.status === "active" ? [{ label: "Pause", icon: Pause, onSelect: set("paused") }] : []),
      ...(schedule.status === "paused" ? [{ label: "Resume", icon: Play, onSelect: set("active") }] : []),
      { label: "History ...", icon: History, onSelect: () => { dialogs.open(<HistoryDialog schedule={schedule} name={name} />); } },
      ...(isOver ? [] : [{ label: "End ...", icon: CircleOff, onSelect: () => { dialogs.open(<EndDialog schedule={schedule} name={name} />); } }]),
      {
        label: "Delete ...", icon: Trash2, danger: true,
        onSelect: () => {
          dialogs.open(
            <DeleteDialog what="recurring transaction" name={name} send={() => deleteSchedule(schedule)}>
              <p className="mt-2">The {schedule.entered} entries that came from it stay in your accounts.</p>
            </DeleteDialog>,
          );
        },
      },
    ];
  };

  return (
    <table className={TABLE} aria-label="All recurring transactions">
      <thead>
        <tr>
          <SortHead column="name" order={order} onSort={sortBy}>Payee</SortHead>
          <SortHead column="category" order={order} onSort={sortBy} className="max-md:hidden">Category</SortHead>
          <SortHead column="account" order={order} onSort={sortBy} className="max-md:hidden">Account</SortHead>
          <th className={HEAD_AMOUNT}>Amount</th>
          <SortHead column="rhythm" order={order} onSort={sortBy} className="w-36">Repeats</SortHead>
          <SortHead column="next" order={order} onSort={sortBy} className="w-28">Next date</SortHead>
          <SortHead column="status" order={order} onSort={sortBy} className="w-32 max-md:hidden">State</SortHead>
          <th className={HEAD_MENU}>
            <span className="sr-only">Actions</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {sortedByText(lines, order, (line, column) => line[column]).map(({ schedule, sides, name, category, account, rhythm, status }) => (
          <tr key={schedule.id} className={cn(BODY_ROW, schedule.status !== "active" && "text-slate-500")}>
            <td className={CELL}>
              <What payee={schedule.payee} comment={schedule.comment} />
            </td>
            <td className={cn(CELL, "max-md:hidden")}>
              <bdi>{category}</bdi>
            </td>
            <td className={cn(CELL, "max-md:hidden")}>
              <bdi>{account}</bdi>
            </td>
            <td className={cn(CELL, NUMBER)}>
              {schedule.is_variable && <span className="text-slate-500">about </span>}
              <Money amount={schedule.amount} currency={schedule.currency_code} />
            </td>
            <td className={CELL}>{rhythm}</td>
            <td className={cn(CELL, "tabular-nums")}>{schedule.next_date === null ? "" : formatDay(schedule.next_date)}</td>
            <td className={cn(CELL, "max-md:hidden")}>{status}</td>
            <td className={CELL_MENU}>
              <Menu label={`Actions for ${name}`} items={items(schedule, name, sides)} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** What comes again and again: what waits for the user, what comes next, and the plans behind it. */
export function RecurringPage() {
  const { data: { schedules, waiting, upcoming, unseen } } = useSuspenseQuery(recurringQuery);
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const dialogs = useDialogs();
  const actions = useDateActions();
  const seen = useChange(acknowledge);
  const first = accounts.find(({ is_archived, is_favorite }) => !is_archived && is_favorite) ?? accounts.find(({ is_archived }) => !is_archived);
  return (
    <Page
      title="Recurring transactions"
      help="recurring-transactions"
      actions={first && (
        <Button look="primary" onClick={() => { dialogs.open(<ScheduleDialog initial={newSchedule(first.id)} />); }}>
          <Plus aria-hidden="true" />
          New recurring transaction
        </Button>
      )}
    >
      {unseen.length > 0 && (
        <Section
          title="Entered automatically"
          isWide
          actions={
            <Button
              size="small"
              isBusy={seen.isPending}
              onClick={() => { seen.start(unseen.map(({ key }) => key), { onError: notify }); }}
            >
              <Check aria-hidden="true" />
              OK, I have seen it
            </Button>
          }
        >
          <Dates label="Entered automatically" dates={unseen} schedules={schedules} hasMenu={false}>
            {(schedule, one) => (
              <Link
                to={`/accounts/${schedule.account_id}`}
                state={{ transactionId: one.transaction_id }}
                className="inline-block py-0.5 text-accent hover:underline"
              >
                Show in the register
              </Link>
            )}
          </Dates>
        </Section>
      )}
      {waiting.length > 0 && (
        <Section title="Waiting for your approval" isWide>
          <p className="mb-2 text-slate-600">These dates have come, but nothing is entered yet. They change no balance.</p>
          <Dates label="Waiting for your approval" dates={waiting} schedules={schedules}>
            {(schedule, one, sides) => (
              <Button size="small" look="primary" onClick={() => { actions.enter(schedule, one, sides); }}>
                {schedule.is_variable && !one.is_changed ? "Enter ..." : "Enter"}
              </Button>
            )}
          </Dates>
        </Section>
      )}
      <Section title="Coming in the next 60 days" isWide>
        {upcoming.length === 0 ? (
          <p className="text-slate-600">
            {schedules.length === 0
              ? "Nothing yet. Rent, salary or a monthly transfer: whatever comes again can be planned here. You can also open the menu of an entry in a register and choose \"Make recurring ...\"."
              : "Nothing is planned for the next 60 days."}
          </p>
        ) : (
          <Dates label="Coming" dates={upcoming} schedules={schedules}>
            {(schedule, one) => (
              <span className="inline-flex items-center gap-1 py-0.5 text-slate-600">
                {one.state === "skipped" ? <Ban aria-hidden="true" className="size-4" /> : <CalendarClock aria-hidden="true" className="size-4" />}
                {one.state === "skipped" ? "Skipped" : schedule.is_automatic ? "Automatic" : "With approval"}
              </span>
            )}
          </Dates>
        )}
      </Section>
      {schedules.length > 0 && (
        <Section title="All recurring transactions" isWide>
          <Schedules schedules={schedules} />
        </Section>
      )}
    </Page>
  );
}
