import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { type ComponentProps, useState } from "react";
import { expect, test, vi } from "vitest";
import { formatDay, today } from "../lib/dates";
import { AmountField, DateField, SearchField, SelectField, TextField } from "./fields";

const Shekels = (props: ComponentProps<typeof TextField>) => <AmountField {...props} currency="ILS" />;

function Example({ field: Field, initial }: { field: typeof TextField; initial: string }) {
  const [value, setValue] = useState(initial);
  return <Field label="Field" value={value} onChange={setValue} />;
}

async function typing(field: typeof TextField, initial: string, keys: string) {
  const user = userEvent.setup();
  render(<Example field={field} initial={initial} />);
  await user.tab();
  await user.keyboard(keys);
  return screen.getByRole<HTMLInputElement>("textbox").value;
}

test.each([
  ["05/01/2026", "+", "06/01/2026"],
  ["05/01/2026", "--", "03/01/2026"],
  ["05/01/2026", "mm", "01/12/2025"],
  ["05/01/2026", "h", "31/01/2026"],
  ["05/01/2026", "yR", "31/12/2026"],
  ["05/01/2026", "x", "x"],
  ["", "t", formatDay(today())],
  // The minus sign separates day and month until the date is complete.
  ["05/01/2026", "7-2-26", "7-2-26"],
  ["05/01/2026", "7-2-26{Tab}", "07/02/2026"],
  ["05/01/2026", "31/02/2026{Tab}", "31/02/2026"],
])("in the date %j, the keys %s give %s", async (initial, keys, expected) => {
  expect(await typing(DateField, initial, keys)).toBe(expected);
});

const calendar = () => screen.queryByRole("group", { name: "Calendar" });

test("a click opens a calendar, and the cursor stays in the field", async () => {
  const user = userEvent.setup();
  render(<Example field={DateField} initial="05/01/2026" />);
  const input = screen.getByRole<HTMLInputElement>("textbox");
  await user.tab();
  expect(calendar()).toBeNull(); // the keyboard alone does not open it
  await user.click(input);
  expect(screen.getByText("January 2026")).toBeVisible();
  expect(screen.getByRole("button", { name: "Monday, 5 January 2026" })).toHaveAttribute("aria-pressed", "true");
  await user.click(screen.getByRole("button", { name: "One month on" }));
  await user.click(screen.getByRole("button", { name: "Saturday, 14 February 2026" }));
  expect(input).toHaveValue("14/02/2026");
  expect(input).toHaveFocus();
  expect(calendar()).toBeNull();

  await user.click(input);
  await user.click(screen.getByRole("button", { name: "Today" }));
  expect(input).toHaveValue(formatDay(today()));
});

test("the calendar follows what is typed, and has keys of its own", async () => {
  const user = userEvent.setup();
  render(<Example field={DateField} initial="05/01/2026" />);
  const input = screen.getByRole<HTMLInputElement>("textbox");
  await user.tab();
  await user.keyboard("{Alt>}{ArrowDown}{/Alt}");
  expect(screen.getByText("January 2026")).toBeVisible();
  await user.keyboard("3-4-25");
  expect(screen.getByText("April 2025")).toBeVisible();
  await user.keyboard("{ArrowDown}");
  expect(input).toHaveValue("10/04/2025");
  await user.keyboard("{PageUp}{ArrowUp}+");
  expect(input).toHaveValue("04/03/2025");
  await user.keyboard("{Escape}");
  expect(calendar()).toBeNull();
  await user.keyboard("{ArrowDown}");
  expect(input).toHaveValue("04/03/2025");
  await user.click(input);
  await user.tab(); // leaving the field closes it
  expect(calendar()).toBeNull();
});

test("the keys of a date also work while the Hebrew keyboard is switched on", () => {
  render(<Example field={DateField} initial="05/01/2026" />);
  const input = screen.getByRole<HTMLInputElement>("textbox");
  fireEvent.keyDown(input, { key: "י", code: "KeyH" });
  expect(input.value).toBe("31/01/2026");
  fireEvent.keyDown(input, { key: "y", code: "KeyZ" }); // a German keyboard
  expect(input.value).toBe("01/01/2026");
});

test.each([
  ["0.00", "1234.5{Tab}", "1,234.50"],
  ["0.00", "420-{Tab}", "-420.00"],
  ["0.00", "1,23{Tab}", "1,23"],
  ["0.00", "₪5{Tab}", "5.00"],
  ["0.00", "$5{Tab}", "$5"],
])("in the amount %s, typing %s gives %s", async (initial, keys, expected) => {
  expect(await typing(Shekels, initial, keys)).toBe(expected);
});

test.each([
  // A browser would join the two rows of a spreadsheet to 3504650.00.
  ["amount", Shekels, "350\r\n4650.00\r\n", "350 4650.00"],
  ["amount", Shekels, " 350.00\n", "350.00"],
  ["text", TextField, "Bank A\nBank B", "Bank A Bank B"],
  ["search", SearchField, "corner\n  shop", "corner shop"],
])("line breaks that are pasted into an %s never join anything", async (_, field, pasted, expected) => {
  const user = userEvent.setup();
  render(<Example field={field} initial="" />);
  await user.tab();
  await user.paste(pasted);
  await user.tab();
  expect(screen.getByLabelText<HTMLInputElement>("Field").value).toBe(expected);
});

test("lines are pasted where the cursor is", async () => {
  const user = userEvent.setup();
  render(<Example field={TextField} initial="ab" />);
  const input = screen.getByLabelText<HTMLInputElement>("Field");
  await user.click(input);
  input.setSelectionRange(1, 1);
  await user.paste("1\n2");
  await user.keyboard("3");
  expect(input.value).toBe("a1 23b");
});

test.each([
  [Shekels, "1,234.50"],
  [Shekels, "1,23"],
  [DateField, "05/01/2026"],
  [DateField, "31/02/2026"],
])("passing by with the keyboard changes nothing, so an explanation at the input stays", async (Field, value) => {
  const user = userEvent.setup();
  const onChange = vi.fn();
  render(<Field label="Field" value={value} onChange={onChange} />);
  await user.tab();
  await user.tab();
  expect(onChange).not.toHaveBeenCalled();
});

test("a chosen value that is no longer offered is not shown as the first option", () => {
  const offered = [{ value: "", label: "Nothing" }, { value: "1", label: "Food" }];
  const { rerender } = render(<SelectField label="Field" value="1" onChange={vi.fn()} options={offered} />);
  expect(screen.getByLabelText("Field")).toHaveDisplayValue("Food");
  rerender(<SelectField label="Field" value="2" onChange={vi.fn()} options={offered} />);
  expect(screen.getByLabelText("Field")).toHaveDisplayValue("No longer available");
});

test.each([
  ["1,234.50", "{ArrowRight}{Backspace}{Backspace}{Backspace}9{Tab}", "12,349.00"],
  ["-1,234.50", "{ArrowRight}5{Tab}", "-1234.505"], // refused later, but never read as something else
  ["1,234.50", "{Tab}", "1,234.50"],
  ["1,234.50", "7{Tab}", "7.00"],
  ["1,23", "{ArrowRight}4{Tab}", "1,234.00"], // what the user typed is not touched
])("the amount %j can be changed in place with %s", async (initial, keys, expected) => {
  expect(await typing(Shekels, initial, keys)).toBe(expected);
});

test.each([[DateField, "05/01/2026", "05/01/202", "6"], [Shekels, "5", "12", "3"]] as const)(
  "after looking into another window, the user goes on typing where they were (%#)",
  async (field, initial, text, next) => {
    const user = userEvent.setup();
    render(<Example field={field} initial={initial} />);
    const input = screen.getByRole<HTMLInputElement>("textbox");
    await user.tab();
    await user.keyboard(text);
    fireEvent.blur(input);
    fireEvent.blur(window);
    fireEvent.focus(input);
    await user.keyboard(next);
    expect(input).toHaveValue(text + next);
  },
);
