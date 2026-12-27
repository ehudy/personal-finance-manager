import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { expect, test, vi } from "vitest";
import { AmountInput, type AmountOptions } from "./AmountInput";

const onKey = vi.fn();

function Example({ initial, ...options }: { initial: string } & AmountOptions) {
  const [value, setValue] = useState(initial);
  return (
    <div onKeyDown={onKey}>
      <AmountInput aria-label="Amount" currency="ILS" {...options} value={value} onChange={setValue} />
      <input aria-label="Next" />
    </div>
  );
}

const field = () => screen.getByLabelText<HTMLInputElement>("Amount");
const calculation = () => screen.getByLabelText<HTMLInputElement>("Calculation");
const calculator = () => screen.queryByRole("dialog", { name: "Calculator" });

function begin(initial: string, options: AmountOptions = {}) {
  onKey.mockClear();
  render(<Example initial={initial} {...options} />);
  return userEvent.setup();
}

test.each([
  ["7", "7"],
  [".5", ".5"],
  ["12.34", "12.34"],
])("the keys %s replace a suggested amount after a click", async (keys, expected) => {
  const user = begin("1,234.50", { isSuggested: true });
  await user.click(field());
  await user.keyboard(keys);
  expect(field()).toHaveValue(expected);
});

test("a suggested amount stays if nothing is typed", async () => {
  const user = begin("1,234.50", { isSuggested: true });
  await user.click(field());
  await user.tab();
  expect(field()).toHaveValue("1,234.50");
});

test("a second click puts the cursor into a suggested amount, and so do the arrow keys", async () => {
  const user = begin("54.90", { isSuggested: true });
  await user.click(field());
  await user.pointer({ keys: "[MouseLeft]", target: field(), offset: 2 });
  await user.keyboard("1");
  expect(field()).toHaveValue("541.90");
  await user.keyboard("{Backspace}{ArrowLeft}3");
  expect(field()).toHaveValue("534.90");
});

test("without a word about it, an amount counts as filled in until the user types here", async () => {
  const user = begin("0.00");
  await user.click(field());
  await user.keyboard("5");
  expect(field()).toHaveValue("5");
});

test("a sign opens the calculator with the amount, and Enter uses the result", async () => {
  const user = begin("1,200.00");
  await user.tab();
  await user.keyboard("+");
  expect(calculation()).toHaveValue("1200.00+");
  await user.keyboard("35.5*2");
  expect(calculator()).toHaveTextContent("= 1,271.00");
  onKey.mockClear();
  await user.keyboard("{Enter}");
  expect(onKey).not.toHaveBeenCalled(); // it would save the row
  expect(calculator()).toBeNull();
  expect(field()).toHaveValue("1271.00"); // without the comma, because the cursor is there
  expect(field()).toHaveFocus();
  await user.tab();
  expect(field()).toHaveValue("1,271.00");
});

test("the calculator works with the mouse alone", async () => {
  const user = begin("");
  await user.click(screen.getByRole("button", { name: "Calculator" }));
  for (const name of ["Open bracket", "1", "0", "Add", "5", "Close bracket", "Divide", "7", "Backspace", "4", "Decimal point"]) {
    await user.click(screen.getByRole("button", { name }));
  }
  expect(calculation()).toHaveValue("(10+5)÷4.");
  await user.click(screen.getByRole("button", { name: "Equals" }));
  expect(calculation()).toHaveValue("3.75");
  await user.click(screen.getByRole("button", { name: "Multiply" })); // goes on with the result
  await user.click(screen.getByRole("button", { name: "2" }));
  await user.click(screen.getByRole("button", { name: "Use result" }));
  expect(field()).toHaveValue("7.50");

  await user.click(screen.getByRole("button", { name: "Calculator" }));
  await user.keyboard("9"); // begins again
  expect(calculation()).toHaveValue("9");
  await user.click(screen.getByRole("button", { name: "Clear" }));
  expect(calculation()).toHaveValue("");
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(field()).toHaveValue("7.50");
  expect(field()).toHaveFocus();
});

test("what has no result is explained and not used", async () => {
  const user = begin("5.00");
  await user.tab();
  await user.keyboard("/0{Enter}");
  expect(calculation()).toBeInvalid();
  expect(calculation()).toHaveAccessibleDescription("A division by zero has no result.");
  await user.keyboard("{Backspace}3");
  expect(calculation()).toBeValid();
  expect(calculator()).toHaveTextContent("= 1.67Rounded to two decimals");
  await user.keyboard("{Escape}");
  expect(calculator()).toBeNull();
  expect(field()).toHaveValue("5.00");
  expect(field()).toHaveFocus();
});

test("there is none in a filter, and a minus sign belongs to the amount", async () => {
  const user = begin("", { calculator: "none" });
  expect(screen.queryByRole("button", { name: "Calculator" })).toBeNull();
  await user.tab();
  await user.keyboard("-5");
  expect(field()).toHaveValue("-5");
  fireEvent.keyDown(field(), { key: "+" });
  expect(calculator()).toBeNull();
});
