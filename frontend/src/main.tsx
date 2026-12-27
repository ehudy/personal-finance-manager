import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { connect } from "./api/client";
import { newQueryClient } from "./api/queries";
import { App } from "./app/App";
import "./index.css";

// Only once and outside of React, because the key works only once.
const connection = connect().then(
  () => null,
  (problem: unknown) => problem,
);

const root = document.getElementById("root");
if (root === null) throw new Error("The page has no root element");
createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={newQueryClient()}>
      <App connection={connection} />
    </QueryClientProvider>
  </StrictMode>,
);
