import { useState } from "react";
import { features } from "./features/registry";

export default function App() {
  const [activeId, setActiveId] = useState(features[0].id);
  const active = features.find((f) => f.id === activeId) ?? features[0];
  const { Page } = active;

  return (
    <>
      <header>
        <h1>Listing Assistant</h1>
        <nav>
          {features.map((f) => (
            <button
              key={f.id}
              className={`ghost${f.id === active.id ? " active" : ""}`}
              onClick={() => setActiveId(f.id)}
            >
              {f.label}
            </button>
          ))}
        </nav>
      </header>
      <main>
        <Page />
      </main>
    </>
  );
}
