import { expect, test } from "vitest";
import type { Trade } from "../../api/client";
import { formatNumber, readNumber } from "../../lib/money";
import { row } from "../../test-tools";
import { beginTrade, describeTrade, isUntouched, readTrade, textOfTrade } from "./trade";

const buy = { ...beginTrade("buy", 5, "03/02/2026"), security: "7", security_text: "Alpha", quantity: "1,000", price: "10.5" };

test("quantities and prices keep every digit that was typed", () => {
  expect(readNumber("1,234.56780000", "a price")).toEqual({ number: "1234.56780000" });
  expect(readNumber(".5", "a price")).toEqual({ number: "0.5" });
  expect(readNumber("007", "a price")).toEqual({ number: "7" });
  for (const wrong of ["", "0", "0.00", "-3", "1,23", "1.123456789", "ten", "1e5"]) {
    expect(readNumber(wrong, "a price"), wrong).toHaveProperty("problem");
  }
  expect([formatNumber("1234567.12345678"), formatNumber("100"), formatNumber("0.5")]).toEqual(["1,234,567.12345678", "100", "0.5"]);
});

test("only the fields of the action are sent", () => {
  const typed = { ...buy, commission: "5", tax_withheld: "9", split_new: "2", category: "3", cost_method: "lifo" };
  expect(readTrade(typed)).toEqual({
    fields: {
      kind: "buy", date: "2026-02-03", account_id: 5, security_id: 7, to_account_id: null, quantity: "1000", price: "10.5",
      amount: null, commission: "5.00", tax_withheld: "0.00", cost_method: null, lots: [], chooses_again: false,
      acquired_on: null, split_new: null, split_old: null, cash_account_id: null, cash_amount: null, category_id: null,
      reference: "", comment: "", rate: null, total: null, calculated: null, fee_account_id: null, fee_amount: null,
    },
  });
  const split = readTrade({ ...beginTrade("split", 5, "3/2/26"), security: "7", split_new: "2", split_old: "1", quantity: "x" });
  expect(split).toMatchObject({ fields: { account_id: null, split_new: 2, split_old: 1, quantity: null } });
});

test("every missing or wrong field is named", () => {
  expect(readTrade(beginTrade("buy", 5, "31/02/2026"))).toEqual({
    errors: {
      date: expect.any(String) as string, security: "Choose a security.", quantity: "Type the number of shares.",
      price: "Type the price or the amount.",
    },
  });
  expect(readTrade({ ...buy, security: "", security_text: "Alpa" })).toEqual({ errors: { security: "There is no such security." } });
  expect(readTrade({ ...buy, commission: "-5" })).toEqual({ errors: { commission: "Type this amount without a minus sign." } });
  expect(readTrade(beginTrade("fee", 5, "03/02/2026"))).toMatchObject({ errors: { amount: "Type an amount.", category: "Choose a category." } });
});

test("one of the four values is calculated, and never read", () => {
  const typed = { ...buy, calculated: "price", total: "10,505", commission: "5", amount: "3" } as const;
  expect(readTrade(typed)).toMatchObject({
    fields: { calculated: "price", quantity: "1000", price: null, amount: null, commission: "5.00", total: "10505.00" },
  });
  expect(readTrade({ ...typed, calculated: "quantity", quantity: "x" })).toMatchObject({ fields: { quantity: null, price: "10.5" } });
  expect(readTrade({ ...typed, calculated: "commission", commission: "x" })).toMatchObject({ fields: { commission: "0.00" } });
  expect(readTrade({ ...typed, calculated: "total", total: "x", amount: "" })).toMatchObject({ fields: { total: null, calculated: null } });
  expect(readTrade({ ...typed, calculated: "quantity", price: "", total: "" })).toEqual({
    errors: { price: "Type the price.", total: "Type the total." },
  });
});

test("another account pays the commission", () => {
  const typed = { ...buy, fee_account: "3", fee_amount: "36.5" };
  expect(readTrade(typed)).toMatchObject({ fields: { fee_account_id: 3, fee_amount: "36.50", commission: "0.00" } });
  expect(readTrade({ ...typed, kind: "reinvest" })).toMatchObject({ fields: { fee_account_id: null, fee_amount: null } });
  const paid = { ...trade, fee_account_id: 3, fee_amount: "36.50", commission: "9.86", commission_follows: true };
  expect(textOfTrade(row({ kind: "buy", trade: paid }), paid, () => "")).toMatchObject({ fee_account: "3", fee_amount: "36.50", commission: "" });
  expect(textOfTrade(row({ kind: "buy", trade: paid }), { ...paid, commission_follows: false }, () => "").commission).toBe("9.86");
});

test("shares can be chosen purchase by purchase", () => {
  const sale = { ...buy, kind: "sell", quantity: "30", cost_method: "specific" } as const;
  expect(readTrade(sale, { 11: "20", 12: " ", 13: "10" })).toMatchObject({
    fields: { cost_method: "specific", lots: [{ lot_id: 11, quantity: "20" }, { lot_id: 13, quantity: "10" }] },
  });
  expect(readTrade(sale, { 11: "many" })).toMatchObject({ errors: { quantity: expect.stringContaining("list of purchases") as string } });
  expect(readTrade({ ...sale, cost_method: "fifo" }, { 11: "20" })).toMatchObject({ fields: { lots: [] } });
});

const trade: Trade = {
  account_id: 5, to_account_id: null, security_id: 7, security: "Alpha", currency_code: "USD", quantity: "100", price: "10.00",
  amount: "1000.00", commission: "5.00", tax_withheld: "0.00", cash_account_id: 5, cash_amount: null, cost_method: null,
  acquired_on: null, split_new: null, split_old: null, category_id: null, cost: null, gain: null, lots: [],
  fee_account_id: null, fee_amount: null, commission_follows: false,
};

test("an amount that only follows from the price is not kept, so that a new price counts", () => {
  const bought = row({ kind: "buy", trade, date: "2026-02-03" });
  expect(textOfTrade(bought, trade, () => "")).toMatchObject({ quantity: "100", price: "10.00", amount: "", commission: "5.00", tax_withheld: "" });
  expect(textOfTrade(bought, { ...trade, price: "1000.00" }, () => "").amount).toBe(""); // in agorot
  expect(textOfTrade(bought, { ...trade, amount: "1000.01" }, () => "").amount).toBe("1,000.01"); // as the broker rounded it
});

test("an empty row is told apart from a begun one", () => {
  expect(isUntouched(beginTrade("buy", 5, "03/02/2026"))).toBe(true);
  expect(isUntouched(buy)).toBe(false);
  expect(describeTrade(buy)).toBe("03/02/2026, Buy, 1,000 Alpha");
});
