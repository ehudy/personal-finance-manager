import { focusManager, QueryClient, queryOptions, useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";
import {
  getAccounts, getAccountTypes, getBackups, getBudget, getBudgets, getCandidates, getCategories, getColumns, getCurrencies, getDashboard, getDrafts, getEntryLines, getExpectedValue, getFolder, getHistory,
  getImport, getImports, getMissingRates, getPayees, getPerformance, getPortfolio, getPreferences, getPrices, getProposal, getQuickenImport, getQuickenImports, getRates, getReconciliations,
  getRecurring, getRemembered, getReport, getReports, getScheduleDates, getSecurities, getStatement, getStatements, getStatus, getTemplates, getTimeLeft, getValuations, type LinesWanted, previewBaseCurrency, type Rhythm, type Wish,
} from "./client";

export const statusQuery = queryOptions({ queryKey: ["status"], queryFn: getStatus, refetchInterval: 30_000 });
/** Asked rarely, until the end is near. A hidden page does not ask at all. */
export const timeLeftQuery = queryOptions({
  queryKey: ["activity"], queryFn: getTimeLeft,
  refetchInterval: ({ state }) => {
    const left = state.data?.seconds_left ?? null;
    return 1000 * (left === null ? 300 : left <= 70 ? 5 : Math.min(300, left - 62));
  },
});
export const accountsQuery = queryOptions({ queryKey: ["accounts"], queryFn: getAccounts });
export const valuationsQuery = (account: number) =>
  queryOptions({ queryKey: ["valuations", account], queryFn: () => getValuations(account) });
export const expectedValueQuery = (account: number, day: string, without: number | null) =>
  queryOptions({ queryKey: ["expected-value", account, day, without], queryFn: () => getExpectedValue(account, day, without) });
export const accountTypesQuery = queryOptions({ queryKey: ["account-types"], queryFn: getAccountTypes });
export const currenciesQuery = queryOptions({ queryKey: ["currencies"], queryFn: getCurrencies });
export const preferencesQuery = queryOptions({ queryKey: ["settings"], queryFn: getPreferences });
export const categoriesQuery = queryOptions({ queryKey: ["categories"], queryFn: getCategories });
export const payeesQuery = queryOptions({ queryKey: ["payees"], queryFn: getPayees });
export const backupsQuery = queryOptions({ queryKey: ["backups"], queryFn: getBackups });
export const folderQuery = (path: string | null) =>
  queryOptions({ queryKey: ["folder", path], queryFn: () => getFolder(path) });
export const draftsQuery = queryOptions({ queryKey: ["drafts"], queryFn: getDrafts });
export const ratesQuery = (currency: string, limit: number) =>
  queryOptions({ queryKey: ["rates", currency, limit], queryFn: () => getRates(currency, limit) });
export const missingRatesQuery = queryOptions({ queryKey: ["missing-rates"], queryFn: getMissingRates });
export const basePreviewQuery = (currency: string) =>
  queryOptions({ queryKey: ["base-currency", currency], queryFn: () => previewBaseCurrency(currency) });
export const proposalQuery = (from: string, to: string, date: string, amount: string | null = null) =>
  queryOptions({ queryKey: ["proposal", from, to, date, amount], queryFn: () => getProposal(from, to, date, amount) });
export const securitiesQuery = queryOptions({ queryKey: ["securities"], queryFn: getSecurities });
export const pricesQuery = (id: number) => queryOptions({ queryKey: ["prices", id], queryFn: () => getPrices(id) });
export const portfolioQuery = (day: string, account: number | null) =>
  queryOptions({ queryKey: ["portfolio", day, account], queryFn: () => getPortfolio(day, account) });
export const performanceQuery = (from: string | null, to: string, account: number | null) =>
  queryOptions({ queryKey: ["performance", from, to, account], queryFn: () => getPerformance(from, to, account) });
export const reconciliationsQuery = queryOptions({ queryKey: ["reconciliations"], queryFn: getReconciliations });
export const statementsQuery = (account: number) =>
  queryOptions({ queryKey: ["statements", account], queryFn: () => getStatements(account) });
export const statementQuery = (id: number) => queryOptions({ queryKey: ["statement", id], queryFn: () => getStatement(id) });
export const budgetsQuery = queryOptions({ queryKey: ["budgets"], queryFn: getBudgets });
export const budgetQuery = (year: number) => queryOptions({ queryKey: ["budget", year], queryFn: () => getBudget(year) });
export const entryLinesQuery = (wanted: LinesWanted) =>
  queryOptions({ queryKey: ["entry-lines", wanted], queryFn: () => getEntryLines(wanted) });
export const dashboardQuery = queryOptions({ queryKey: ["dashboard"], queryFn: getDashboard });
/** They change only with a new version. */
export const reportsQuery = queryOptions({ queryKey: ["reports"], queryFn: getReports, staleTime: "static" });
/** While another period is on its way, the page still shows the one before. */
export const reportQuery = (name: string, wish: Wish) =>
  queryOptions({
    queryKey: ["report", name, wish], queryFn: () => getReport(name, wish),
    placeholderData: (before, query) => (query?.queryKey[1] === name ? before : undefined),
  });
export const recurringQuery = queryOptions({ queryKey: ["recurring"], queryFn: getRecurring });
export const historyQuery = (schedule: number) => queryOptions({ queryKey: ["history", schedule], queryFn: () => getHistory(schedule) });
export const scheduleDatesQuery = (rhythm: Rhythm) =>
  queryOptions({ queryKey: ["schedule-dates", rhythm], queryFn: () => getScheduleDates(rhythm) });
export const templatesQuery = queryOptions({ queryKey: ["import-templates"], queryFn: getTemplates });
export const importsQuery = queryOptions({ queryKey: ["imports"], queryFn: getImports });
export const quickenImportsQuery = queryOptions({ queryKey: ["quicken"], queryFn: getQuickenImports });
export const quickenImportQuery = (id: number) =>
  queryOptions({ queryKey: ["quicken", id], queryFn: () => getQuickenImport(id) });
export const importQuery = (id: number) => queryOptions({ queryKey: ["import", id], queryFn: () => getImport(id) });
export const candidatesQuery = (id: number, row: number) =>
  queryOptions({ queryKey: ["candidates", id, row], queryFn: () => getCandidates(id, row) });
/** Loaded only once, because an answer that is on its way must not undo what the user moves in the meantime. */
export const columnsQuery = (accountId: number) =>
  queryOptions({ queryKey: ["columns", accountId], queryFn: () => getColumns(accountId), staleTime: "static" });
/** It is asked for as soon as a payee is highlighted, and used when it is chosen. */
export const rememberedQuery = (accountId: number, payeeId: number) =>
  queryOptions({
    queryKey: ["remembered", accountId, payeeId], queryFn: () => getRemembered(accountId, payeeId), staleTime: 60_000,
  });

/** Load the data again after working in another window too, not only when a hidden tab is shown again. */
focusManager.setEventListener((notice) => {
  const events = ["visibilitychange", "focus"];
  const listener = () => {
    notice();
  };
  for (const event of events) window.addEventListener(event, listener);
  return () => {
    for (const event of events) window.removeEventListener(event, listener);
  };
});

/** The server is on this computer. "always" also works without an internet connection. */
export function newQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: { queries: { networkMode: "always", retry: false }, mutations: { networkMode: "always" } },
  });
}

/**
 * Loads everything on the screen again, because something was changed.
 *
 * An answer that was already on its way can still be without the change. If it is the first one for its question,
 * TanStack Query would wait for it and keep it. These questions are therefore asked once more.
 */
export async function loadAgain(client: QueryClient): Promise<void> {
  const early = client.getQueryCache().getAll()
    .filter(({ state }) => state.data === undefined && state.fetchStatus === "fetching");
  const answers = Promise.allSettled(early.map((query) => query.fetch())); // starts nothing while it is on its way
  await client.invalidateQueries();
  await answers;
  if (early.length > 0) await client.invalidateQueries({ predicate: (query) => early.includes(query) });
}

interface Reactions<Result> {
  onSuccess?: (result: Result) => void;
  onError?: (problem: Error) => void;
}

/**
 * Sends a change. Afterwards everything on the screen is loaded again, whether it succeeded or not, because a
 * refusal often means that something changed in another tab. The change is finished when the new data is here.
 *
 * Starting it again before that does nothing, so a double click never changes anything twice. The reactions come
 * even if the component has disappeared by then, like the row of an account that was just archived.
 */
export function useChange<Input, Result>(send: (input: Input) => Promise<Result>) {
  const queryClient = useQueryClient();
  const running = useRef(false);
  const { mutateAsync, error, isPending, variables } = useMutation<Result, Error, Input>({
    mutationFn: send,
    onSettled: () => loadAgain(queryClient),
  });

  function start(input: Input, { onSuccess, onError }: Reactions<Result> = {}) {
    if (running.current) return;
    running.current = true;
    const change = mutateAsync(input).finally(() => {
      running.current = false;
    });
    void change.then(onSuccess, (problem: unknown) => onError?.(problem as Error));
  }

  return { start, error, isPending, variables, isRunning: () => running.current };
}
