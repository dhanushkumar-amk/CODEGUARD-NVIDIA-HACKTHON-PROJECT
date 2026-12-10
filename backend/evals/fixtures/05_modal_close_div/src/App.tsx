import React from "react";

export function App({ onClose }: { onClose: () => void }) {
  return (
    <main><h1>Confirm Booking</h1>
      <div className="close-modal" onClick={onClose}>Close</div>
    </main>
  );
}
