import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { createMemoryRouter, Link, Outlet } from "react-router";
import { RouterProvider } from "react-router/dom";
import { expect, test, vi } from "vitest";
import { LeavingHost, useGuard } from "./leaving";

function Guard({ name, isChanged = true }: { name: string; isChanged?: boolean }) {
  const { isLeaving, stay, leave } = useGuard(() => isChanged);
  return (
    isLeaving && (
      <p>
        {name}?<button onClick={stay}>Stay</button>
        <button onClick={leave}>Leave</button>
      </p>
    )
  );
}

function Start({ guards }: { guards: readonly (readonly [string, boolean])[] }) {
  const [isShown, setIsShown] = useState(true);
  return (
    <>
      <h1>Start</h1>
      {isShown && guards.map(([name, isChanged]) => <Guard key={name} name={name} isChanged={isChanged} />)}
      <button onClick={() => { setIsShown(false); }}>Remove</button>
    </>
  );
}

function open(...guards: [string, boolean][]) {
  const warning = vi.spyOn(console, "warn");
  const layout = (
    <LeavingHost>
      <Link to="/next">Go</Link>
      <Outlet />
    </LeavingHost>
  );
  const router = createMemoryRouter(
    [{ element: layout, children: [{ path: "/", element: <Start guards={guards} /> }, { path: "/next", element: <h1>Next</h1> }] }],
    { initialEntries: ["/next", "/"] },
  );
  render(<RouterProvider router={router} />);
  const user = userEvent.setup();
  return { warning, router, click: (name: string) => user.click(screen.getByText(name)), at: () => screen.getByRole("heading").textContent };
}

test("leaves at once if nothing would be lost", async () => {
  const { click, at } = open(["row", false]);
  await click("Go");
  expect(at()).toBe("Next");
});

test("asks each of them, the latest first", async () => {
  const { click, at, warning } = open(["row", true], ["clean form", false], ["form", true]);
  await click("Go");
  expect(screen.getByText("form?")).toBeVisible();
  expect(screen.queryByText("row?")).toBeNull();
  await click("Leave");
  expect(at()).toBe("Start");
  expect(screen.getByText("row?")).toBeVisible();
  await click("Leave");
  expect(at()).toBe("Next");
  expect(warning).not.toHaveBeenCalled(); // the router knows of only one
});

test("staying forgets every answer that was given before", async () => {
  const { click, at } = open(["row", true], ["form", true]);
  await click("Go");
  await click("Leave");
  await click("Stay");
  expect(screen.queryByText(/\?$/)).toBeNull();
  await click("Go");
  expect(screen.getByText("form?")).toBeVisible();
  expect(at()).toBe("Start");
});

test("also asks for the button of the browser that goes back", async () => {
  const { router, click, at } = open(["row", true]);
  await router.navigate(-1);
  expect(await screen.findByText("row?")).toBeVisible();
  await click("Leave");
  expect(await screen.findByText("Next")).toBeVisible();
  expect(at()).toBe("Next");
});

test("the user stays if the reason disappears without an answer", async () => {
  const { click, at } = open(["row", true]);
  await click("Go");
  await click("Remove");
  expect(at()).toBe("Start");
  await click("Go");
  expect(at()).toBe("Next");
});
