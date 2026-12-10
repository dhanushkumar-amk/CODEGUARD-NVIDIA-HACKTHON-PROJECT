import React from "react";

export function App({ dismissBanner }: { dismissBanner: () => void }) {
  return (
    <main><h1>Alerts</h1>
      <button onClick={dismissBanner}><svg aria-hidden="true" /></button>
    </main>
  );
}
