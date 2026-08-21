import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { OmaRoot } from "./oma/OmaRoot";
import "./styles.css";

// The Oma investor experience is the default surface. The original
// Concordia-Lite evidence instrument remains fully available at #instrument.
const showInstrument = window.location.hash.replace("#", "") === "instrument";

createRoot(document.getElementById("root")!).render(
  <StrictMode>{showInstrument ? <App /> : <OmaRoot />}</StrictMode>,
);
