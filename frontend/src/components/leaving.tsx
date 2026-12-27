import {
  createContext, type ReactNode, type RefObject, use, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState,
} from "react";
import { useBlocker } from "react-router";

/** Something on the page that must not be lost. It says whether the user cannot leave without a decision. */
type Guard = RefObject<() => boolean>;

interface Leaving {
  /** The one that asks the user now. */
  asking: Guard | null;
  add: (guard: Guard) => () => void;
  stay: () => void;
  leave: (guard: Guard) => void;
}

const Context = createContext<Leaving | null>(null);

/**
 * Asks before the user goes to another page and loses something. The router supports only one such question at a
 * time, but there can be several reasons: a half-typed row, and above it a form. The latest one asks first.
 */
export function LeavingHost({ children }: { children: ReactNode }) {
  const guards = useRef(new Set<Guard>());
  const released = useRef(new Set<Guard>());
  const current = useRef<Guard | null>(null);
  const [asking, setAsking] = useState<Guard | null>(null);

  const ask = useCallback((guard: Guard | null) => {
    current.current = guard;
    setAsking(guard);
    return guard !== null;
  }, []);
  const findNext = useCallback(
    () => [...guards.current].reverse().find((guard) => !released.current.has(guard) && guard.current()) ?? null,
    [],
  );
  const blocker = useBlocker(({ currentLocation, nextLocation }) => {
    released.current.clear();
    // Whoever chooses the page on which they already are loses nothing.
    return currentLocation.pathname !== nextLocation.pathname && ask(findNext());
  });
  const latest = useRef(blocker);
  useLayoutEffect(() => {
    latest.current = blocker;
  });

  const stay = useCallback(() => {
    ask(null);
    latest.current.reset?.();
  }, [ask]);
  const leave = useCallback(
    (guard: Guard) => {
      released.current.add(guard);
      if (!ask(findNext())) latest.current.proceed?.();
    },
    [ask, findNext],
  );
  const add = useCallback(
    (guard: Guard) => {
      guards.current.add(guard);
      return () => {
        guards.current.delete(guard);
        if (current.current === guard) stay(); // it has disappeared without an answer
      };
    },
    [stay],
  );

  const value = useMemo<Leaving>(() => ({ asking, add, stay, leave }), [asking, add, stay, leave]);
  return <Context value={value}>{children}</Context>;
}

/**
 * Keeps the user on the page as long as `blocks` returns true. When they want to leave it, `isLeaving` becomes true,
 * and the component asks what to do.
 */
export function useGuard(blocks: () => boolean): { isLeaving: boolean; stay: () => void; leave: () => void } {
  const leaving = use(Context);
  if (leaving === null) throw new Error("There is no LeavingHost around this component");
  const { asking, add, stay, leave } = leaving;
  const guard = useRef(blocks);
  useLayoutEffect(() => {
    guard.current = blocks;
  });
  useEffect(() => add(guard), [add]);
  return {
    isLeaving: asking === guard,
    stay,
    leave: () => {
      leave(guard);
    },
  };
}
