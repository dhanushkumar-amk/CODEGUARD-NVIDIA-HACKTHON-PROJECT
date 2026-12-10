import React from "react";

export function App({ openMenu }: { openMenu: () => void }) {
  return (
    <main><h1>Dashboard</h1>
      <div className="menu-trigger" onClick={openMenu}>Open Menu</div>
    </main>
  );
}
