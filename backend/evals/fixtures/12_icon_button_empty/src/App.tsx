import React from "react";

export function App({ onDelete }: { onDelete: () => void }) {
  return (
    <main><h1>Manage Visits</h1>
      <button onClick={onDelete}><svg aria-hidden="true" /></button>
    </main>
  );
}
