# CodeGuard V2 — Evaluation Results (20 Labeled Accessibility Fixtures)

- **Generated:** 2026-12-10T12:30:54.128261+00:00
- **Engine:** `live`
- **Model ID:** `nvidia/Nemotron-3-Ultra-550b-a55b`
- **Command:** `python -m evals.run_evals --engine live`

## Mode A (One-Shot) vs. Mode B (Bounded Revision)

| Metric | Mode A — One-Shot (0 revisions) | Mode B — Bounded Revision (1/finding, 5/scan) |
|---|---:|---:|
| First-pass verified-fix rate | 90.0% (18/20) | 90.0% (18/20) |
| Final verified-fix rate | 90.0% (18/20) | 90.0% (18/20) |
| Regression count | 0 | 0 |
| p50 run time | 6.1195s | 2.4637s |
| p95 run time | 25.0213s | 5.5541s |
| Total spend (USD) | $0.072914 | $0.084038 |
| Cost per verified fix (USD) | $0.004051 | $0.004669 |

## Per-Fixture Breakdown

| Fixture | Rule | Mode A Pass 1 | Mode B Attempts | Mode B Final | Mode B Failure / Notes | Mode B Time |
|---|---|---|---:|---|---|---:|
| `01_div_onclick_keyboard` | `click-events-have-key-events` | PASS | 1 | PASS | clean first pass | 2.6059s |
| `02_span_onclick_keyboard` | `click-events-have-key-events` | PASS | 1 | PASS | clean first pass | 2.604s |
| `03_positive_tabindex` | `tabindex` | PASS | 1 | PASS | clean first pass | 2.9065s |
| `04_anchor_empty_href` | `link-href` | PASS | 1 | PASS | clean first pass | 2.7118s |
| `05_modal_close_div` | `click-events-have-key-events` | FAIL (TARGET_VIOLATION_PERSISTS) | 2 | FAIL (failed) | TARGET_VIOLATION_PERSISTS | 55.8582s |
| `06_input_email_unlabeled` | `label` | PASS | 1 | PASS | clean first pass | 2.4525s |
| `07_select_department_unlabeled` | `label` | PASS | 1 | PASS | clean first pass | 2.4255s |
| `08_textarea_notes_unlabeled` | `label` | PASS | 1 | PASS | clean first pass | 2.4719s |
| `09_input_checkbox_unlabeled` | `label` | PASS | 1 | PASS | clean first pass | 2.429s |
| `10_search_input_unlabeled` | `label` | FAIL (failed) | 1 | FAIL (failed) | clean first pass | 0.8795s |
| `11_image_missing_alt` | `image-alt` | PASS | 1 | PASS | clean first pass | 2.4315s |
| `12_icon_button_empty` | `button-name` | PASS | 1 | PASS | clean first pass | 2.4575s |
| `13_icon_link_empty` | `link-name` | PASS | 1 | PASS | clean first pass | 2.5234s |
| `14_hero_banner_alt` | `image-alt` | PASS | 1 | PASS | clean first pass | 2.4823s |
| `15_submit_icon_button` | `button-name` | PASS | 1 | PASS | clean first pass | 2.4699s |
| `16_html_missing_lang` | `html-has-lang` | PASS | 1 | PASS | clean first pass | 2.4484s |
| `17_document_empty_title` | `document-title` | PASS | 1 | PASS | clean first pass | 2.473s |
| `18_fail_then_revise_img_alt` | `image-alt` | PASS | 1 | PASS | clean first pass | 2.4314s |
| `19_fail_then_revise_button_name` | `button-name` | PASS | 1 | PASS | clean first pass | 2.4508s |
| `20_intentional_unfixable_target` | `click-events-have-key-events` | PASS | 1 | PASS | clean first pass | 2.4392s |

Raw artifacts: [results.json](./results.json) · [results.csv](./results.csv)
