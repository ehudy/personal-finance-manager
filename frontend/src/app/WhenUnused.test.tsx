import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { account, payee, show } from "../test-tools";

afterEach(() => {
  vi.useRealTimers();
});

const POST = "POST /api/activity";
const reports = (sent: { to: string }[]) => sent.filter(({ to }) => to === POST).length;

test("one minute before the end it asks, above a form that is being filled in", async () => {
  let left = 1200;
  const { user, sent, router } = show("/payees", {
    "GET /api/payees": [payee(1, "Shop")], "GET /api/activity": () => ({ seconds_left: left }),
    [POST]: () => {
      left = 1200;
      return { seconds_left: left };
    },
  });
  await user.click(await screen.findByRole("button", { name: "New payee" }));
  await user.type(screen.getByLabelText("Name"), "Half a na");
  expect(screen.queryByText(/Are you still there/)).toBeNull();
  left = 58;
  act(() => {
    window.dispatchEvent(new Event("focus"));
  });
  const warning = await screen.findByRole("dialog", { name: "Are you still there?" });
  expect(warning).toHaveTextContent(/stops in 5\d seconds/);
  const before = reports(sent);
  fireEvent.pointerDown(warning); // looking at it is not an answer yet
  expect(reports(sent)).toBe(before);
  await user.click(within(warning).getByRole("button", { name: "Continue working" }));
  await waitFor(() => {
    expect(screen.queryByRole("dialog", { name: "Are you still there?" })).toBeNull();
  });
  expect(reports(sent)).toBeGreaterThan(before);
  expect(screen.getByLabelText("Name")).toHaveValue("Half a na");
  expect(router.state.location.pathname).toBe("/payees");
});

test("says so when it has stopped", async () => {
  let isRunning = true;
  show("/accounts", {
    "GET /api/accounts": [account],
    "GET /api/activity": () => (isRunning ? { seconds_left: 3 } : Promise.reject(new TypeError("Failed to fetch"))),
  });
  await screen.findByRole("dialog", { name: "Are you still there?" });
  isRunning = false;
  act(() => {
    window.dispatchEvent(new Event("focus"));
  });
  const ended = await screen.findByRole("dialog", { name: "The application has stopped" }, { timeout: 8000 });
  expect(ended).toHaveTextContent("Your data is safe.");
}, 15_000);

test("what a person does is told at once, and then twice a minute at most", async () => {
  const { sent } = show("/accounts", { "GET /api/accounts": [account], [POST]: { seconds_left: 1200 } });
  await screen.findByRole("heading", { name: "Accounts" });
  expect(reports(sent)).toBe(0); // loading data alone is no use
  vi.useFakeTimers();
  fireEvent.keyDown(document.body, { key: "a" });
  fireEvent.keyDown(document.body, { key: "b" });
  fireEvent.wheel(document.body);
  expect(reports(sent)).toBe(1);
  await vi.advanceTimersByTimeAsync(30_000);
  expect(reports(sent)).toBe(2); // the last of them counts too
  await vi.advanceTimersByTimeAsync(60_000);
  expect(reports(sent)).toBe(2);
  fireEvent.pointerDown(document.body);
  expect(reports(sent)).toBe(3);
});

test("a page that moves below a mouse that lies still is no use", async () => {
  const { sent } = show("/accounts", { "GET /api/accounts": [account], [POST]: { seconds_left: 1200 } });
  await screen.findByRole("heading", { name: "Accounts" });
  const move = (x: number) => {
    window.dispatchEvent(new MouseEvent("pointermove", { screenX: x, screenY: 5 }));
  };
  move(5);
  move(5);
  expect(reports(sent)).toBe(0);
  move(6);
  expect(reports(sent)).toBe(1);
});
