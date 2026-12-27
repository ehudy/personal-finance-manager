import { useQueryClient, useSuspenseQuery } from "@tanstack/react-query";
import { useCallback, useMemo, useState } from "react";
import { type Account, type Columns, resetColumns, saveColumns } from "../../api/client";
import { accountTypesQuery, columnsQuery, preferencesQuery } from "../../api/queries";
import { notify } from "../../components/Notices";
import { type Column, investmentColumns, type Layout, registerColumns } from "./columns";

/** The width inside of an element, also after the window has changed. The returned function is for its `ref`. */
export function useWidth(): [(element: HTMLElement) => () => void, number] {
  const [width, setWidth] = useState(0);
  const measure = useCallback((element: HTMLElement) => {
    setWidth(element.clientWidth);
    const observer = new ResizeObserver(() => {
      setWidth(element.clientWidth);
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
    };
  }, []);
  return [measure, width];
}

/** The columns of a register, with the names that fit to the type of its account. A foreign currency needs rates. */
export function useRegisterColumns(account: Account | null): readonly Column[] {
  const { data: types } = useSuspenseQuery(accountTypesQuery);
  const { data: { base_currency: base } } = useSuspenseQuery(preferencesQuery);
  const type = types.find(({ id }) => id === account?.account_type_id);
  const [isDebt, isInvestment] = [type?.ledger_class === "liability", type?.behavior === "investment"];
  const isValued = type?.behavior === "valued";
  const isForeign = account !== null && account.currency_code !== base;
  return useMemo(
    () => (isInvestment ? investmentColumns() : registerColumns(isDebt, isForeign, isValued)),
    [isDebt, isForeign, isInvestment, isValued],
  );
}

/** While a column is being dragged, its width changes with every movement. */
const DELAY = 400;
let waiting: { accountId: number; layout: Columns | null; timer: ReturnType<typeof setTimeout> } | null = null;

function send() {
  if (waiting === null) return;
  const { accountId, layout, timer } = waiting;
  clearTimeout(timer);
  waiting = null;
  const sent = layout === null ? resetColumns(accountId) : saveColumns(accountId, layout);
  sent.catch((problem: unknown) => {
    notify(problem as Error);
  });
}

window.addEventListener("pagehide", send);

function sendSoon(accountId: number, layout: Columns | null) {
  if (waiting?.accountId === accountId) clearTimeout(waiting.timer);
  else send(); // the last change of another account
  waiting = { accountId, layout, timer: setTimeout(send, DELAY) };
}

/** How the columns of a register are arranged. Every change is remembered for this account. */
export function useOwnLayout(accountId: number): [Layout | null, (layout: Layout | null) => void] {
  const client = useQueryClient();
  const { data } = useSuspenseQuery(columnsQuery(accountId));

  function change(layout: Layout | null) {
    client.setQueryData(columnsQuery(accountId).queryKey, layout as Columns | null);
    sendSoon(accountId, layout as Columns | null);
  }

  return [data, change];
}
