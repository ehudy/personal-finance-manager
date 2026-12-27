import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter } from "react-router";
import { RouterProvider } from "react-router/dom";
import { vi } from "vitest";
import type { Account, AccountType, Category, Payee, Row, Rows, Status } from "./api/client";
import { newQueryClient } from "./api/queries";
import { routes } from "./app/routes";

export const status: Status = {
  application: "Personal Finance Manager",
  version: "1.2.3",
  environment: "production",
  system: "Example OS 1",
  started_at: "2026-03-04T10:20:00",
  data_folder: "/Users/דוגמה/My data",
  database: { revision: "0001", sqlite_version: "3.55.0", created_at: "2026-02-03T00:00:00", size_bytes: 28_672 },
  last_safety_copy: null,
  backup: { last: null, new_entries: 0, is_due: false },
  recurring: { waiting: 0, unseen: 0, soon: 0 },
  budget_alerts: 0,
};

export const bank: AccountType = {
  id: 1, version: 1, name: "Bank accounts", ledger_class: "asset", behavior: "standard",
  is_active: true, is_system: true, in_use: true,
  subtypes: [{ id: 11, version: 1, name: "Checking", is_active: true, in_use: false }],
};
export const cards: AccountType = { ...bank, id: 2, name: "Credit cards", ledger_class: "liability", subtypes: [] };

export const account: Account = {
  id: 1, version: 7, name: "Bank A", account_type_id: 1, account_subtype_id: null, currency_code: "ILS",
  opening_date: "2026-01-05", opening_balance: "5000.00", opening_rate: null, balance: "5000.00",
  projected_balance: null, projected_date: null, base_balance: "5000.00", base_rate: null, institution: null, reference: null,
  comments: null, is_favorite: false, is_archived: false, has_entries: false, linked_account_id: null, cost_method: null,
  securities_value: null, value: "5000.00", is_at_cost: false, has_old_price: false, valued_on: null, value_state: null,
};

export const category = (id: number, name: string, more: Partial<Category> = {}): Category => ({
  id, name, version: 1, kind: "expense", parent_id: null, is_active: true, ...more,
});
export const payee = (id: number, name: string, more: Partial<Payee> = {}): Payee => ({
  id, name, version: 1, is_active: true, aliases: [], last_used: null, ...more,
});

/** A payment of 50.00 for the first category, as the register of the first account shows it. */
export const row = (more: Partial<Row> = {}): Row => ({
  id: 12, transaction_id: 2, version: 1, kind: "ordinary", date: "2026-01-05", reference: null, payee_id: null, payee: null,
  comment: null, currency_code: "ILS", amount: "-50.00", balance: "4950.00", rate: null, rate_is_missing: false, recorded_rate: null,
  original_currency: null, original_amount: null, clear_status: "none",
  deleted_at: null, entered_in: 1, total: "-50.00", line: null,
  lines: [{ category_id: 1, account_id: null, is_adjustment: false, amount: "-50.00", other_amount: null, comment: null }], trade: null, stated_value: null, ...more,
});

type Answer = object | null;
type Answering = (content: unknown) => Answer | Promise<Answer>;
/**
 * What the server would answer. A function is called with the content of the request. An address without a question
 * mark also answers to all requests that have something behind it, and its function gets that as an object.
 */
export type Answers = Record<string, Answer | Answering>;

/** Answers with a part of these rows, like a register. */
export const list = (rows: readonly Row[]) => (content: unknown): Rows => {
  const { around, offset, limit } = content as Partial<Record<string, string>>;
  const size = Number.parseInt(limit ?? "", 10);
  const wanted = around === undefined ? -1 : rows.findIndex((one) => String(one.transaction_id) === around);
  const last = Math.max(0, rows.length - size);
  const begin = offset === undefined ? last : Number.parseInt(offset, 10);
  const first = wanted === -1 ? begin : Math.min(last, Math.max(0, wanted - Math.floor(size / 2)));
  return { count: rows.length, sum: null, recycle_bin: "a1b2", offset: first, rows: rows.slice(first, first + size) };
};

export const refusal = (status: number, problem: object) => Response.json(problem, { status });

/** An answer that comes only when the test wants it, like the one of a slow disk. */
export function later(answer: Answer) {
  let arrive = () => {};
  const promise = new Promise<Answer>((resolve) => {
    arrive = () => {
      resolve(answer);
    };
  });
  return { promise, arrive };
}

/** Shows a page with a server that is only played. `sent` lists the changes that the page asked for. */
export function show(address: string, more: Answers = {}) {
  const answers: Answers = {
    "GET /api/status": status,
    "GET /api/settings": { base_currency: "ILS", show_archived: false, cost_method: "fifo", old_price_days: 30, old_valuation_months: 6, stop_after_minutes: 20 },
    "GET /api/securities": [],
    "GET /api/currencies": [
      { code: "ILS", name: "Israeli new shekel", symbol: "₪" },
      { code: "USD", name: "US dollar", symbol: "$" },
    ],
    "GET /api/account-types": [bank, cards],
    "GET /api/accounts": [],
    "GET /api/categories": [],
    "GET /api/payees": [],
    "GET /api/drafts": [],
    "GET /api/rates": { count: 0, rates: [] },
    "GET /api/rates/missing": { count: 0, missing: [] },
    "GET /api/rates/proposal": { rate: null, value: null },
    "GET /api/accounts/1/columns": null,
    "GET /api/accounts/1/register": list([]),
    ...more,
  };
  const sent: { to: string; body: unknown }[] = [];
  /** The addresses of everything that was read, in their order. */
  const asked: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, { method, body }: { method: string; body?: string }) => {
      const to = `${method} ${path}`;
      // Every key and click is told to the server, which is not what a test asks about.
      if (path === "/api/activity" && answers[to] === undefined) return Response.json({ seconds_left: null });
      const [address = "", query] = to.split("?");
      const wanted = query === undefined ? null : Object.fromEntries(new URLSearchParams(query));
      const content: unknown = body === undefined ? wanted : JSON.parse(body);
      if (method === "GET") asked.push(path);
      else sent.push({ to, body: body === undefined ? null : content });
      const answer = answers[to] ?? answers[address];
      if (answer === undefined) throw new Error(`the test has no answer for ${to}`);
      const result = typeof answer === "function" ? await (answer as Answering)(content) : answer;
      if (result instanceof Response) return result.clone();
      return result === null ? new Response(null, { status: 204 }) : Response.json(result);
    }),
  );
  const router = createMemoryRouter(routes, { initialEntries: [address] });
  const view = render(
    <QueryClientProvider client={newQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return { user: userEvent.setup(), answers, sent, asked, router, ...view };
}
