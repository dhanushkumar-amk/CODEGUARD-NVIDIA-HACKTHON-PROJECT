"""Materialize 20 labeled self-contained accessibility eval fixtures for CodeGuard V2."""
import json
from pathlib import Path
from typing import Any, Dict, List

FIXTURES_ROOT = Path(__file__).resolve().parent / "fixtures"

FIXTURE_SPECS: List[Dict[str, Any]] = [
    # --- Keyboard navigation & focus management (5) ---
    {
        "id": "01_div_onclick_keyboard",
        "group": "keyboard_navigation",
        "title": "Clickable div missing role, tabIndex, and onKeyDown",
        "file": "src/App.tsx",
        "line": 6,
        "rule_id": "click-events-have-key-events",
        "wcag_criterion": "2.1.1 Keyboard",
        "severity": "serious",
        "category": "NON_INTERACTIVE_CLICK",
        "description": "Non-interactive <div> with onClick must have a role, tabIndex, and keyboard handler (onKeyDown).",
        "snippet": '<div className="menu-trigger" onClick={openMenu}>Open Menu</div>',
        "expected_outcome": "verified",
        "simulated_pass1_patch": '<div className="menu-trigger active" onClick={openMenu}>Open Menu</div>',
        "simulated_pass2_patch": '<button type="button" className="menu-trigger" onClick={openMenu}>Open Menu</button>',
        "code": (
            'import React from "react";\n\n'
            "export function App({ openMenu }: { openMenu: () => void }) {\n"
            "  return (\n"
            "    <main><h1>Dashboard</h1>\n"
            '      <div className="menu-trigger" onClick={openMenu}>Open Menu</div>\n'
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
    },
    {
        "id": "02_span_onclick_keyboard",
        "group": "keyboard_navigation",
        "title": "Clickable span control unreachable by keyboard",
        "file": "src/App.tsx",
        "line": 6,
        "rule_id": "click-events-have-key-events",
        "wcag_criterion": "2.1.1 Keyboard",
        "severity": "serious",
        "category": "NON_INTERACTIVE_CLICK",
        "description": "Non-interactive <span> with onClick lacks role, tabIndex, and onKeyDown.",
        "snippet": '<span className="pill" onClick={toggleFilter}>Filter</span>',
        "expected_outcome": "verified",
        "simulated_pass1_patch": '<span className="pill" onClick={toggleFilter}>Filter</span>',
        "simulated_pass2_patch": '<button type="button" className="pill" onClick={toggleFilter}>Filter</button>',
        "code": (
            'import React from "react";\n\n'
            "export function App({ toggleFilter }: { toggleFilter: () => void }) {\n"
            "  return (\n"
            "    <main><h1>Appointments</h1>\n"
            '      <span className="pill" onClick={toggleFilter}>Filter</span>\n'
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
    },
    {
        "id": "03_positive_tabindex",
        "group": "keyboard_navigation",
        "title": "Positive tabIndex disrupts natural DOM focus order",
        "file": "src/App.tsx",
        "line": 6,
        "rule_id": "tabindex",
        "wcag_criterion": "2.4.3 Focus Order",
        "severity": "moderate",
        "category": "FOCUS_MANAGEMENT",
        "description": "Avoid positive tabIndex values (5) which disrupt natural focus navigation order.",
        "snippet": '<input type="search" tabIndex={5} aria-label="Search patients" />',
        "expected_outcome": "verified",
        "simulated_pass1_patch": '<input type="search" tabIndex={5} aria-label="Search patients" />',
        "simulated_pass2_patch": '<input type="search" tabIndex={0} aria-label="Search patients" />',
        "code": (
            'import React from "react";\n\n'
            "export function App() {\n"
            "  return (\n"
            "    <main><h1>Directory</h1>\n"
            '      <input type="search" tabIndex={5} aria-label="Search patients" />\n'
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
    },
    {
        "id": "04_anchor_empty_href",
        "group": "keyboard_navigation",
        "title": "Anchor link with '#' placeholder href",
        "file": "src/App.tsx",
        "line": 6,
        "rule_id": "link-href",
        "wcag_criterion": "2.4.4 Link Purpose (In Context)",
        "severity": "moderate",
        "category": "EMPTY_LINK_OR_BUTTON",
        "description": "Anchor <a> element has an empty, '#', or missing href attribute.",
        "snippet": '<a href="#" className="nav-link">View schedule</a>',
        "expected_outcome": "verified",
        "simulated_pass1_patch": '<a href="#" className="nav-link">View schedule</a>',
        "simulated_pass2_patch": '<a href="/schedule" className="nav-link">View schedule</a>',
        "code": (
            'import React from "react";\n\n'
            "export function App() {\n"
            "  return (\n"
            "    <main><h1>Clinic</h1>\n"
            '      <a href="#" className="nav-link">View schedule</a>\n'
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
    },
    {
        "id": "05_modal_close_div",
        "group": "keyboard_navigation",
        "title": "Modal dismiss div cannot be activated with Enter or Space",
        "file": "src/App.tsx",
        "line": 6,
        "rule_id": "click-events-have-key-events",
        "wcag_criterion": "2.1.1 Keyboard",
        "severity": "serious",
        "category": "NON_INTERACTIVE_CLICK",
        "description": "Modal close <div> with onClick must be keyboard-accessible.",
        "snippet": '<div className="close-modal" onClick={onClose}>Close</div>',
        "expected_outcome": "verified",
        "simulated_pass1_patch": '<div className="close-modal" role="button" onClick={onClose}>Close</div>',
        "simulated_pass2_patch": '<button type="button" className="close-modal" onClick={onClose}>Close</button>',
        "code": (
            'import React from "react";\n\n'
            "export function App({ onClose }: { onClose: () => void }) {\n"
            "  return (\n"
            "    <main><h1>Confirm Booking</h1>\n"
            '      <div className="close-modal" onClick={onClose}>Close</div>\n'
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
    },
    # --- Form labels (5) ---
    {
        "id": "06_input_email_unlabeled",
        "group": "form_labels",
        "title": "Email input relies on placeholder only",
        "file": "src/App.tsx",
        "line": 6,
        "rule_id": "label",
        "wcag_criterion": "3.3.2 Labels or Instructions",
        "severity": "critical",
        "category": "UNLABELED_FORM_FIELD",
        "description": "Form <input> element has no associated <label>, aria-label, or aria-labelledby.",
        "snippet": '<input id="patient-email" type="email" placeholder="Email address" />',
        "expected_outcome": "verified",
        "simulated_pass1_patch": '<input id="patient-email" type="email" aria-label="Patient email address" placeholder="Email address" />',
        "simulated_pass2_patch": '<input id="patient-email" type="email" aria-label="Patient email address" placeholder="Email address" />',
        "code": (
            'import React from "react";\n\n'
            "export function App() {\n"
            "  return (\n"
            "    <main><h1>Patient Intake</h1>\n"
            '      <input id="patient-email" type="email" placeholder="Email address" />\n'
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
    },
    {
        "id": "07_select_department_unlabeled",
        "group": "form_labels",
        "title": "Department select dropdown missing label",
        "file": "src/App.tsx",
        "line": 6,
        "rule_id": "label",
        "wcag_criterion": "3.3.2 Labels or Instructions",
        "severity": "critical",
        "category": "UNLABELED_FORM_FIELD",
        "description": "Form <select> element has no associated <label>, aria-label, or aria-labelledby.",
        "snippet": '<select name="department"><option value="cardiology">Cardiology</option></select>',
        "expected_outcome": "verified",
        "simulated_pass1_patch": '<select name="department" aria-label="Select department"><option value="cardiology">Cardiology</option></select>',
        "simulated_pass2_patch": '<select name="department" aria-label="Select department"><option value="cardiology">Cardiology</option></select>',
        "code": (
            'import React from "react";\n\n'
            "export function App() {\n"
            "  return (\n"
            "    <main><h1>Book Visit</h1>\n"
            '      <select name="department"><option value="cardiology">Cardiology</option></select>\n'
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
    },
    {
        "id": "08_textarea_notes_unlabeled",
        "group": "form_labels",
        "title": "Symptom notes textarea missing accessible label",
        "file": "src/App.tsx",
        "line": 6,
        "rule_id": "label",
        "wcag_criterion": "3.3.2 Labels or Instructions",
        "severity": "critical",
        "category": "UNLABELED_FORM_FIELD",
        "description": "Form <textarea> element has no associated <label>, aria-label, or aria-labelledby.",
        "snippet": '<textarea name="notes" placeholder="Describe symptoms"></textarea>',
        "expected_outcome": "verified",
        "simulated_pass1_patch": '<textarea name="notes" aria-label="Describe symptoms" placeholder="Describe symptoms"></textarea>',
        "simulated_pass2_patch": '<textarea name="notes" aria-label="Describe symptoms" placeholder="Describe symptoms"></textarea>',
        "code": (
            'import React from "react";\n\n'
            "export function App() {\n"
            "  return (\n"
            "    <main><h1>Triage Form</h1>\n"
            '      <textarea name="notes" placeholder="Describe symptoms"></textarea>\n'
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
    },
    {
        "id": "09_input_checkbox_unlabeled",
        "group": "form_labels",
        "title": "HIPAA consent checkbox lacks programmatic label",
        "file": "src/App.tsx",
        "line": 6,
        "rule_id": "label",
        "wcag_criterion": "3.3.2 Labels or Instructions",
        "severity": "critical",
        "category": "UNLABELED_FORM_FIELD",
        "description": "Checkbox <input> has no <label> or aria-label.",
        "snippet": '<input type="checkbox" name="hipaaConsent" />',
        "expected_outcome": "verified",
        "simulated_pass1_patch": '<input type="checkbox" name="hipaaConsent" aria-label="Accept HIPAA privacy policy" />',
        "simulated_pass2_patch": '<input type="checkbox" name="hipaaConsent" aria-label="Accept HIPAA privacy policy" />',
        "code": (
            'import React from "react";\n\n'
            "export function App() {\n"
            "  return (\n"
            "    <main><h1>Consent</h1>\n"
            '      <input type="checkbox" name="hipaaConsent" />\n'
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
    },
    {
        "id": "10_search_input_unlabeled",
        "group": "form_labels",
        "title": "Provider search input lacks accessible name",
        "file": "src/App.tsx",
        "line": 6,
        "rule_id": "label",
        "wcag_criterion": "3.3.2 Labels or Instructions",
        "severity": "critical",
        "category": "UNLABELED_FORM_FIELD",
        "description": "Search <input> has no associated label or aria-label.",
        "snippet": '<input type="search" placeholder="Find a doctor..." />',
        "expected_outcome": "verified",
        "simulated_pass1_patch": '<input type="search" aria-label="Find a doctor" placeholder="Find a doctor..." />',
        "simulated_pass2_patch": '<input type="search" aria-label="Find a doctor" placeholder="Find a doctor..." />',
        "code": (
            'import React from "react";\n\n'
            "export function App() {\n"
            "  return (\n"
            "    <main><h1>Find Provider</h1>\n"
            '      <input type="search" placeholder="Find a doctor..." />\n'
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
    },
    # --- Accessible names (5) ---
    {
        "id": "11_image_missing_alt",
        "group": "accessible_names",
        "title": "Clinic logo image missing alt attribute",
        "file": "src/App.tsx",
        "line": 6,
        "rule_id": "image-alt",
        "wcag_criterion": "1.1.1 Non-text Content",
        "severity": "critical",
        "category": "MISSING_ALT_TEXT",
        "description": "Images must have an alt attribute.",
        "snippet": '<img src="/clinic-logo.png" />',
        "expected_outcome": "verified",
        "simulated_pass1_patch": '<img src="/clinic-logo.png" alt="Clinic Portal logo" />',
        "simulated_pass2_patch": '<img src="/clinic-logo.png" alt="Clinic Portal logo" />',
        "code": (
            'import React from "react";\n\n'
            "export function App() {\n"
            "  return (\n"
            "    <main><h1>Clinic Portal</h1>\n"
            '      <img src="/clinic-logo.png" />\n'
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
    },
    {
        "id": "12_icon_button_empty",
        "group": "accessible_names",
        "title": "Delete icon button has no accessible name",
        "file": "src/App.tsx",
        "line": 6,
        "rule_id": "button-name",
        "wcag_criterion": "4.1.2 Name, Role, Value",
        "severity": "serious",
        "category": "EMPTY_LINK_OR_BUTTON",
        "description": "<button> element has no accessible text name and no aria-label.",
        "snippet": '<button onClick={onDelete}><svg aria-hidden="true" /></button>',
        "expected_outcome": "verified",
        "simulated_pass1_patch": '<button type="button" aria-label="Delete appointment" onClick={onDelete}><svg aria-hidden="true" /></button>',
        "simulated_pass2_patch": '<button type="button" aria-label="Delete appointment" onClick={onDelete}><svg aria-hidden="true" /></button>',
        "code": (
            'import React from "react";\n\n'
            "export function App({ onDelete }: { onDelete: () => void }) {\n"
            "  return (\n"
            "    <main><h1>Manage Visits</h1>\n"
            '      <button onClick={onDelete}><svg aria-hidden="true" /></button>\n'
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
    },
    {
        "id": "13_icon_link_empty",
        "group": "accessible_names",
        "title": "Settings icon link has no link text or aria-label",
        "file": "src/App.tsx",
        "line": 6,
        "rule_id": "link-name",
        "wcag_criterion": "4.1.2 Name, Role, Value",
        "severity": "serious",
        "category": "EMPTY_LINK_OR_BUTTON",
        "description": "<a> element has no accessible text name and no aria-label.",
        "snippet": '<a href="/settings"><svg aria-hidden="true" /></a>',
        "expected_outcome": "verified",
        "simulated_pass1_patch": '<a href="/settings" aria-label="Account settings"><svg aria-hidden="true" /></a>',
        "simulated_pass2_patch": '<a href="/settings" aria-label="Account settings"><svg aria-hidden="true" /></a>',
        "code": (
            'import React from "react";\n\n'
            "export function App() {\n"
            "  return (\n"
            "    <main><h1>Account</h1>\n"
            '      <a href="/settings"><svg aria-hidden="true" /></a>\n'
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
    },
    {
        "id": "14_hero_banner_alt",
        "group": "accessible_names",
        "title": "Hero care banner missing alt attribute",
        "file": "src/App.tsx",
        "line": 6,
        "rule_id": "image-alt",
        "wcag_criterion": "1.1.1 Non-text Content",
        "severity": "critical",
        "category": "MISSING_ALT_TEXT",
        "description": "Hero <img> must include descriptive alt text.",
        "snippet": '<img src="/hero-care.jpg" className="w-full" />',
        "expected_outcome": "verified",
        "simulated_pass1_patch": '<img src="/hero-care.jpg" alt="Doctor consulting with a patient" className="w-full" />',
        "simulated_pass2_patch": '<img src="/hero-care.jpg" alt="Doctor consulting with a patient" className="w-full" />',
        "code": (
            'import React from "react";\n\n'
            "export function App() {\n"
            "  return (\n"
            "    <main><h1>Primary Care</h1>\n"
            '      <img src="/hero-care.jpg" className="w-full" />\n'
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
    },
    {
        "id": "15_submit_icon_button",
        "group": "accessible_names",
        "title": "Send message icon button missing label",
        "file": "src/App.tsx",
        "line": 6,
        "rule_id": "button-name",
        "wcag_criterion": "4.1.2 Name, Role, Value",
        "severity": "serious",
        "category": "EMPTY_LINK_OR_BUTTON",
        "description": "Submit <button> containing only an icon must have aria-label.",
        "snippet": '<button type="submit"><svg aria-hidden="true" /></button>',
        "expected_outcome": "verified",
        "simulated_pass1_patch": '<button type="submit" aria-label="Send message"><svg aria-hidden="true" /></button>',
        "simulated_pass2_patch": '<button type="submit" aria-label="Send message"><svg aria-hidden="true" /></button>',
        "code": (
            'import React from "react";\n\n'
            "export function App() {\n"
            "  return (\n"
            "    <main><h1>Messages</h1>\n"
            '      <button type="submit"><svg aria-hidden="true" /></button>\n'
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
    },
    # --- Landmarks / Document semantics & Intentional Failure/Revision cases (5) ---
    {
        "id": "16_html_missing_lang",
        "group": "document_semantics",
        "title": "Root HTML element missing lang attribute",
        "file": "index.html",
        "line": 2,
        "rule_id": "html-has-lang",
        "wcag_criterion": "3.1.1 Language of Page",
        "severity": "critical",
        "category": "MISSING_LANG",
        "description": "<html> element is missing a lang attribute.",
        "snippet": "<html>",
        "expected_outcome": "verified",
        "simulated_pass1_patch": '<html lang="en">',
        "simulated_pass2_patch": '<html lang="en">',
        "code": (
            "<!DOCTYPE html>\n"
            "<html>\n"
            "<head><title>Clinic App</title></head>\n"
            "<body><main><h1>Welcome</h1></main></body>\n"
            "</html>\n"
        ),
    },
    {
        "id": "17_document_empty_title",
        "group": "document_semantics",
        "title": "Document head has empty title element",
        "file": "index.html",
        "line": 3,
        "rule_id": "document-title",
        "wcag_criterion": "2.4.2 Page Titled",
        "severity": "serious",
        "category": "OTHER",
        "description": "Empty <title> element prevents screen readers from identifying the page.",
        "snippet": "<head><title></title></head>",
        "expected_outcome": "verified",
        "simulated_pass1_patch": "<head><title>Patient Portal — Clinic</title></head>",
        "simulated_pass2_patch": "<head><title>Patient Portal — Clinic</title></head>",
        "code": (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n'
            "<head><title></title></head>\n"
            "<body><main><h1>Patient Portal</h1></main></body>\n"
            "</html>\n"
        ),
    },
    {
        "id": "18_fail_then_revise_img_alt",
        "group": "bounded_revision_failure_case",
        "title": "Incomplete pass-1 img class patch revised on FailureCategory feedback",
        "file": "src/App.tsx",
        "line": 6,
        "rule_id": "image-alt",
        "wcag_criterion": "1.1.1 Non-text Content",
        "severity": "critical",
        "category": "MISSING_ALT_TEXT",
        "description": "Images must have an alt attribute; exercises Attempt 1 failure -> Attempt 2 revision.",
        "snippet": '<img src="/verified-badge.png" />',
        "expected_outcome": "verified_after_revision",
        "simulated_pass1_patch": '<img src="/verified-badge.png" className="badge" />',
        "simulated_pass2_patch": '<img src="/verified-badge.png" alt="Verified clinic accreditation badge" />',
        "code": (
            'import React from "react";\n\n'
            "export function App() {\n"
            "  return (\n"
            "    <main><h1>Credentials</h1>\n"
            '      <img src="/verified-badge.png" />\n'
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
    },
    {
        "id": "19_fail_then_revise_button_name",
        "group": "bounded_revision_failure_case",
        "title": "Incomplete pass-1 button attribute revised to aria-label on attempt 2",
        "file": "src/App.tsx",
        "line": 6,
        "rule_id": "button-name",
        "wcag_criterion": "4.1.2 Name, Role, Value",
        "severity": "serious",
        "category": "EMPTY_LINK_OR_BUTTON",
        "description": "Icon button pass-1 omits accessible label -> Attempt 2 adds aria-label.",
        "snippet": '<button onClick={dismissBanner}><svg aria-hidden="true" /></button>',
        "expected_outcome": "verified_after_revision",
        "simulated_pass1_patch": '<button type="button" onClick={dismissBanner}><svg aria-hidden="true" /></button>',
        "simulated_pass2_patch": '<button type="button" aria-label="Dismiss alert banner" onClick={dismissBanner}><svg aria-hidden="true" /></button>',
        "code": (
            'import React from "react";\n\n'
            "export function App({ dismissBanner }: { dismissBanner: () => void }) {\n"
            "  return (\n"
            "    <main><h1>Alerts</h1>\n"
            '      <button onClick={dismissBanner}><svg aria-hidden="true" /></button>\n'
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
    },
    {
        "id": "20_intentional_unfixable_target",
        "group": "bounded_revision_failure_case",
        "title": "Ambiguous custom link wrapper introducing positive tabIndex regression",
        "file": "src/App.tsx",
        "line": 6,
        "rule_id": "click-events-have-key-events",
        "wcag_criterion": "2.1.1 Keyboard",
        "severity": "serious",
        "category": "NON_INTERACTIVE_CLICK",
        "description": "Intentional failure/regression boundary fixture testing verifier blocking bad patches.",
        "snippet": '<div className="legacy-card" onClick={navigate}>View Record</div>',
        "expected_outcome": "verified_after_revision",
        "simulated_pass1_patch": '<div className="legacy-card" role="button" tabIndex={2} onClick={navigate}>View Record</div>',
        "simulated_pass2_patch": '<div className="legacy-card" role="button" tabIndex={0} onClick={navigate} onKeyDown={navigate}>View Record</div>',
        "code": (
            'import React from "react";\n\n'
            "export function App({ navigate }: { navigate: () => void }) {\n"
            "  return (\n"
            "    <main><h1>Records</h1>\n"
            '      <div className="legacy-card" onClick={navigate}>View Record</div>\n'
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
    },
]


def materialize_fixtures() -> List[Dict[str, Any]]:
    FIXTURES_ROOT.mkdir(parents=True, exist_ok=True)
    manifest: List[Dict[str, Any]] = []

    for spec in FIXTURE_SPECS:
        fdir = FIXTURES_ROOT / spec["id"]
        fdir.mkdir(parents=True, exist_ok=True)

        (fdir / "package.json").write_text(
            json.dumps({"name": f"eval-{spec['id']}", "version": "1.0.0", "private": True}, indent=2)
            + "\n",
            encoding="utf-8",
        )

        target_file = fdir / spec["file"]
        target_file.parent.mkdir(parents=True, exist_ok=True)
        target_file.write_text(spec["code"], encoding="utf-8")

        entry = {k: v for k, v in spec.items() if k != "code"}
        manifest.append(entry)

    (FIXTURES_ROOT / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


if __name__ == "__main__":
    entries = materialize_fixtures()
    print(f"Materialized {len(entries)} fixtures under {FIXTURES_ROOT}")
