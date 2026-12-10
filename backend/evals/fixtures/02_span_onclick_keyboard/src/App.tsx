import React from "react";

export function App({ toggleFilter }: { toggleFilter: () => void }) {
  return (
    <main><h1>Appointments</h1>
      <span className="pill" onClick={toggleFilter}>Filter</span>
    </main>
  );
}
