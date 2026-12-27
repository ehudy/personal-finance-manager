import { QueryObserver } from "@tanstack/react-query";
import { expect, test } from "vitest";
import { loadAgain, newQueryClient } from "./queries";

/** A question to a server whose data changes. The answers come only when the test wants it. */
function question() {
  const waiting: (() => void)[] = [];
  let data = "old";
  let times = 0;
  return {
    ask: () => {
      times += 1;
      const answer = data; // the server reads its data before the change
      return new Promise<string>((resolve) => {
        waiting.push(() => { resolve(answer); });
      });
    },
    change: () => { data = "new"; },
    arrive: async () => {
      waiting.shift()?.();
      await new Promise((done) => setTimeout(done, 5));
    },
    times: () => times,
  };
}

test("a first answer that was on its way during a change is not kept", async () => {
  const client = newQueryClient();
  const { ask, change, arrive } = question();
  const observer = new QueryObserver(client, { queryKey: ["rows"], queryFn: ask });
  observer.subscribe(() => undefined);
  change();
  let isFinished = false;
  void loadAgain(client).then(() => { isFinished = true; });
  await arrive();
  expect(observer.getCurrentResult().data).toBe("old");
  expect(isFinished).toBe(false); // whoever saved something still waits
  await arrive();
  expect(observer.getCurrentResult().data).toBe("new");
  expect(isFinished).toBe(true);
});

test("the same for something that nobody on the screen needs yet", async () => {
  const client = newQueryClient();
  const { ask, change, arrive, times } = question();
  const options = { queryKey: ["remembered"], queryFn: ask, staleTime: 60_000 };
  const first = client.query(options);
  change();
  const again = loadAgain(client);
  await arrive();
  expect(await first).toBe("old"); // it still arrives where it was asked for
  await again;
  expect(times()).toBe(1);
  const second = client.query(options);
  await arrive();
  expect(await second).toBe("new");
});

test("everything else is asked once more, and nothing twice", async () => {
  const client = newQueryClient();
  const { ask, change, arrive, times } = question();
  const observer = new QueryObserver(client, { queryKey: ["accounts"], queryFn: ask });
  observer.subscribe(() => undefined);
  await arrive();
  change();
  const again = loadAgain(client);
  await arrive();
  await again;
  expect(observer.getCurrentResult().data).toBe("new");
  expect(times()).toBe(2);
});

test("a question that fails does not stop the others", async () => {
  const client = newQueryClient();
  const { ask, change, arrive } = question();
  const failing = client.query({ queryKey: ["broken"], queryFn: () => Promise.reject(new Error("no")) }).catch(() => "failed");
  const observer = new QueryObserver(client, { queryKey: ["rows"], queryFn: ask });
  observer.subscribe(() => undefined);
  change();
  const again = loadAgain(client);
  await arrive();
  await arrive();
  await again;
  expect(await failing).toBe("failed");
  expect(observer.getCurrentResult().data).toBe("new");
});
