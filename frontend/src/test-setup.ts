import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { afterEach, vi } from "vitest";

// The played browser has no layout, but a table draws only the rows for which there is space.
Object.defineProperty(HTMLElement.prototype, "clientWidth", { configurable: true, value: 1000 });
Object.defineProperty(HTMLElement.prototype, "clientHeight", { configurable: true, value: 600 });
window.ResizeObserver = vi.fn(function () {
  return { observe: () => undefined, unobserve: () => undefined, disconnect: () => undefined };
});
Element.prototype.scrollIntoView = () => undefined;
Object.defineProperty(HTMLElement.prototype, "scrollHeight", { configurable: true, value: 10_000_000 });
Element.prototype.scrollTo = function (this: Element, to?: ScrollToOptions | number) {
  this.scrollTop = typeof to === "object" ? (to.top ?? 0) : 0;
  setTimeout(() => this.dispatchEvent(new Event("scroll")));
};

// On a busy computer, the usual second is not always enough.
configure({ asyncUtilTimeout: 5000 });

afterEach(() => {
  cleanup();
  sessionStorage.clear();
  history.replaceState(null, "", "/");
});
