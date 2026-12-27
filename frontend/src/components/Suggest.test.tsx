import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { expect, test, vi } from "vitest";
import { Suggest, type Suggestion } from "./Suggest";

const FRUITS = ["Apple", "Apricot", "Banana"];

interface Options {
  fruits?: readonly string[];
  isFirstTaken?: boolean;
  arrowsBelongToTable?: boolean;
  opensWhenEmpty?: boolean;
  text?: string;
}

/** A field for fruits. Unknown ones can be created with a command at the end of the list. */
function open({ fruits = FRUITS, isFirstTaken = true, text = "", ...options }: Options = {}) {
  const [create, prepare, onKeyDown] = [vi.fn(), vi.fn(), vi.fn()];
  function Field() {
    const [value, setValue] = useState(text);
    const find = (typed: string) => {
      const fitting = fruits.filter((one) => one.toLowerCase().startsWith(typed.toLowerCase()));
      const list: Suggestion[] = fitting.map((one) => ({
        key: one,
        text: one,
        prepare: () => { prepare(one); },
        choose: () => { setValue(one); },
      }));
      if (typed !== "" && !fruits.includes(typed)) {
        list.push({ key: "new", text: `New ${typed} ...`, isCommand: true, choose: () => { create(typed); } });
      }
      return { list, isFirstTaken };
    };
    return <Suggest aria-label="Fruit" value={value} onChange={setValue} find={find} onKeyDown={onKeyDown} {...options} />;
  }
  render(
    <>
      <Field />
      <button>Next</button>
    </>,
  );
  const field = screen.getByRole("combobox", { name: "Fruit" });
  return { user: userEvent.setup(), field, create, prepare, onKeyDown };
}

const offered = () => screen.queryAllByRole("option").map(({ textContent }) => textContent);
const highlighted = () => screen.queryByRole("option", { selected: true })?.textContent;

test("looking into another window does not choose anything", async () => {
  const { user, field } = open();
  await user.tab();
  await user.keyboard("ap");
  fireEvent.blur(field); // the page still has the cursor there
  expect(field).toHaveValue("ap");
  expect(offered()).toEqual(["Apple", "Apricot", "New ap ..."]);
});

test("leaving the field takes what is highlighted", async () => {
  const { user, field, prepare } = open();
  await user.tab();
  expect(offered()).toEqual([]);
  await user.keyboard("ap");
  expect(offered()).toEqual(["Apple", "Apricot", "New ap ..."]);
  expect(highlighted()).toBe("Apple");
  expect(field).toHaveAttribute("aria-activedescendant", screen.getByRole("option", { selected: true }).id);
  expect(prepare).toHaveBeenLastCalledWith("Apple");
  await user.keyboard("{ArrowDown}");
  expect(prepare).toHaveBeenLastCalledWith("Apricot");
  await user.tab();
  expect(field).toHaveValue("Apricot");
  expect(offered()).toEqual([]);
  expect(screen.getByText("Next")).toHaveFocus();
});

test("Enter takes it too, and does nothing else", async () => {
  const { user, field, onKeyDown } = open();
  await user.type(field, "b{Enter}");
  expect(field).toHaveValue("Banana");
  expect(field).toHaveFocus();
  expect(onKeyDown).not.toHaveBeenCalledWith(expect.objectContaining({ key: "Enter" }));
  await user.keyboard("{Enter}"); // now it belongs to what surrounds the field
  expect(onKeyDown).toHaveBeenCalledWith(expect.objectContaining({ key: "Enter" }));
});

test("Esc closes only the list, and what was typed stays", async () => {
  const { user, field, onKeyDown } = open();
  await user.type(field, "ap{Escape}");
  expect(offered()).toEqual([]);
  expect(onKeyDown).not.toHaveBeenCalledWith(expect.objectContaining({ key: "Escape" }));
  await user.tab();
  expect(field).toHaveValue("ap");
});

test("if the first one is only a guess, it is not taken without choosing it", async () => {
  const { user, field } = open({ isFirstTaken: false });
  await user.type(field, "ap");
  expect(highlighted()).toBeUndefined();
  await user.tab();
  expect(field).toHaveValue("ap");
  await user.type(field, "{Control>}a{/Control}ap{ArrowDown}{Enter}");
  expect(field).toHaveValue("Apple");
});

test("the arrow keys go around, also from the end", async () => {
  const { user, field } = open({ isFirstTaken: false });
  await user.type(field, "ap{ArrowUp}");
  expect(highlighted()).toBe("New ap ...");
  await user.keyboard("{ArrowDown}");
  expect(highlighted()).toBe("Apple");
});

test("a command never runs only because the user leaves the field", async () => {
  const { user, field, create } = open();
  await user.type(field, "kiwi");
  expect(highlighted()).toBe("New kiwi ...");
  await user.tab();
  expect(create).not.toHaveBeenCalled();
  expect(field).toHaveValue("kiwi");
  await user.tab({ shift: true });
  await user.keyboard("lemon{Enter}"); // the old text was marked, so this replaces it
  expect(create).toHaveBeenCalledExactlyOnceWith("lemon");
});

test("a click opens the whole list, and a click takes one", async () => {
  const { user, field } = open({ text: "Banana" });
  await user.click(field);
  expect(offered()).toEqual(FRUITS);
  expect(highlighted()).toBeUndefined();
  await user.click(screen.getByRole("option", { name: "Apricot" }));
  expect(field).toHaveValue("Apricot");
  expect(field).toHaveFocus();
});

test("in a table, the arrow keys belong to the table until the list is open", async () => {
  const { user, field, onKeyDown } = open({ arrowsBelongToTable: true });
  await user.tab();
  await user.keyboard("{ArrowDown}");
  expect(onKeyDown).toHaveBeenCalledWith(expect.objectContaining({ key: "ArrowDown" }));
  expect(offered()).toEqual([]);
  await user.keyboard("{Alt>}{ArrowDown}{/Alt}");
  expect(offered()).toEqual(FRUITS);
  await user.keyboard("{ArrowDown}{ArrowDown}{Enter}");
  expect(field).toHaveValue("Apricot");
});

test("an empty field can show its list at once, but nothing is taken by going through it", async () => {
  const { user, field } = open({ opensWhenEmpty: true });
  await user.tab();
  expect(offered()).toEqual(FRUITS);
  await user.tab();
  expect(field).toHaveValue("");
});

test("a very long list shows its beginning", async () => {
  const { user, field } = open({ fruits: Array.from({ length: 150 }, (_, index) => `Fruit ${index}`) });
  await user.click(field);
  expect(offered()).toHaveLength(100);
  expect(screen.getByText("50 more. Type to find them.")).toBeVisible();
});

test("after looking into another window, the user goes on typing where they were", async () => {
  const { user, field } = open();
  await user.click(field);
  await user.keyboard("Ap");
  fireEvent.blur(field);
  fireEvent.blur(window);
  fireEvent.focus(window);
  fireEvent.focus(field);
  await user.keyboard("r");
  expect(field).toHaveValue("Apr");
});

test("a click beside the suggestions takes nothing", async () => {
  const { user, field } = open({ fruits: Array.from({ length: 300 }, (_, number) => `Fruit ${number}`) });
  await user.click(field);
  await user.keyboard("fr");
  await user.click(screen.getByText(/more\. Type to find them/));
  expect(field).toHaveFocus();
  expect(field).toHaveValue("fr");
  await user.click(screen.getByRole("listbox"));
  expect(field).toHaveFocus();
});

test("the window for the same entry gets what is highlighted", async () => {
  const { user, field, onKeyDown } = open();
  await user.click(field);
  await user.keyboard("ban{Control>}s{/Control}");
  expect(field).toHaveValue("Banana");
  expect(onKeyDown).toHaveBeenCalled();
});
