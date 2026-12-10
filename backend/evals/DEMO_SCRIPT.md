# CodeGuard V2 — 2-Minute Portfolio Demo Script

This runbook walks through the complete end-to-end CodeGuard V2 workflow:
**Detect → Bounded Revision (Fail → Pass) → Human Bundle Approval → Draft GitHub PR → Read-Only MCP Inspection**.

## 0. Launch Local Services
1. Backend API (from `backend/`):
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
2. Frontend Dashboard (from `frontend/`):
   ```powershell
   npm run dev
   ```
3. Optional: Seed a deterministic failed-then-revised scan (`Attempt 1 failed -> Attempt 2 verified`) for instant walkthrough:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/test_mcp_server.py -k two_attempt
   ```

---

## Walkthrough Timeline (2:00 Total)

### 0:00 – 0:25 | Scan Start & Software Factory Live View
- Paste a demo repository URL (`https://github.com/dhanushkumar-amk/Clinic-Application`) on `/`.
- Show live WebSocket progress on `/scan/:scanId` inside the **Software Factory** visualization (`WORK QUEUE` → `HARNESSED LOOPS` → `review gate` → `Verified Output` + `4 SELF-HEAL` loop).

### 0:25 – 0:55 | Failed First Patch → Bounded Revision → Verified Second Patch
- Open the audit report `/report/:scanId`.
- Expand a finding's **Attempt History**:
  - **Attempt 1:** Failed sandbox verification (`TARGET_VIOLATION_PERSISTS`), showing the failing `axe-core` check and original diff.
  - **Attempt 2:** `RepairAgent` revised using the structured failure category + original `RepairBrief`, resolving the target violation with `0` regressions.

### 0:55 – 1:35 | Bundle Verification Lock & Idempotent Draft PR
- Select verified fixes with checkboxes and click **Verify bundle**.
- Explain how CodeGuard applies all selected diffs together in a fresh sandbox against `source_commit_sha` to catch multi-patch conflicts.
- Click **Approve bundle** (locking `bundle_hash` + `source_commit_sha`) and click **Create draft PR** (`draft=True`, idempotent on repeat submissions).

### 1:35 – 2:00 | Read-Only MCP Inspection
- Run an MCP client connected to `python -m app.mcp_server` (`codeguard-audit-evidence`).
- Call:
  1. `list_findings(scan_id=...)`
  2. `get_patch_diff(scan_id=..., finding_id="viol_01", attempt_number=1)`
  3. `get_verification_evidence(scan_id=..., finding_id="viol_01")`
- Highlight that the MCP client answers **"Why did the first fix fail?"** from the exact same PostgreSQL/SQLite evidence rendered in the React dashboard.
