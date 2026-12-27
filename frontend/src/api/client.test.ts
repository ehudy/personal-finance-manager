import { beforeEach, expect, test, vi } from "vitest";
import { ApiProblem, connect, getStatus } from "./client";

const fetching = vi.fn<typeof fetch>();

beforeEach(() => {
  fetching.mockReset();
  vi.stubGlobal("fetch", fetching);
});

function sentKey(call: number): string | null {
  return new Headers(fetching.mock.calls[call]?.[1]?.headers).get("X-PFM-Session");
}

test("the key leaves the address at once and is exchanged for a session key", async () => {
  history.replaceState(null, "", "/#key=one-time");
  fetching.mockResolvedValueOnce(Response.json({ session: "abc" })).mockResolvedValueOnce(Response.json({}));
  const connection = connect();
  expect(location.href).toBe("http://127.0.0.1:8080/");
  await connection;
  expect(fetching.mock.calls[0]?.[0]).toBe("/api/session");
  expect(fetching.mock.calls[0]?.[1]?.body).toBe('{"key":"one-time"}');

  await getStatus();
  expect(sentKey(1)).toBe("abc");
});

test("reloading the page uses the key of this tab again", async () => {
  sessionStorage.setItem("pfm-session", "kept");
  fetching.mockResolvedValue(Response.json({}));
  await connect();
  expect(fetching).not.toHaveBeenCalled();
  await getStatus();
  expect(sentKey(0)).toBe("kept");
});

test.each([
  ["a stopped server", () => Promise.reject(new TypeError("Failed to fetch")), "not_running"],
  ["an explained problem", () => Response.json({ code: "x", title: "T", advice: "A" }, { status: 409 }), "x"],
  ["an unknown answer", () => new Response("<html>", { status: 502 }), "unknown_answer"],
])("%s becomes a problem with an explanation", async (_, answer, code) => {
  fetching.mockImplementation(async () => answer());
  const problem = await getStatus().catch((error: unknown) => error);
  expect(problem).toBeInstanceOf(ApiProblem);
  expect(problem).toMatchObject({ code });
});
