import React from "react";

export function App({ navigate }: { navigate: () => void }) {
  return (
    <main><h1>Records</h1>
      <div className="legacy-card" onClick={navigate}>View Record</div>
    </main>
  );
}
