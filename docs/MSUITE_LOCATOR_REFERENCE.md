# Msuite Classification HIL Locator Reference

## Live recheck: 2026-12-17

Locator discovery and a read-only usage-filter probe ran in one authenticated
session against the configured loan. The existing All, Used downstream, DE,
LOS, and Rules pill locators resolved; their counts and visible row badges
agreed: 9, 7, 7, 7, and 0 respectively. A zero Rules count does not exercise
a Rules-tagged row. The filter probe does not independently verify underlying
configuration or establish full case coverage.

The current snapshot is in
[`classification_hil_controls.json`](../artifacts/locator_discovery/classification_hil_controls.json).
The New Document autocomplete was opened and its candidate controls captured in
the [interaction snapshot](../artifacts/locator_discovery/classification_hil_interactions.json).
The Reclassify picker and expanded version rows were not verified. Other locators
requiring those states or different test data remain unconfirmed.

The catalog now maps applicable checks to the new `DUI-...` inventory by
behavior, rather than renumbering the previous `DWUI_...` cases. In the latest
execution workbook, 14 scenarios passed, six were blocked, and one failed.
Several passing checks are explicitly partial.

- DUI-025 partial check: at 260 px, a usage tag was observed beside its
	document name rather than below it. The separate 320 px check remains unimplemented.
- DUI-039 partial check: after a browser-local response omitted usage, rows and
	search remained visible and pills and tags were hidden. Console errors were not checked.
- DUI-004, DUI-016, DUI-024, DUI-031 Rules and DUI-032 were blocked by missing
	multi-version, Rules-tagged, or distinct consumer-only test data.
- DUI-009 and DUI-010: the visible LOS tooltip counts and `only-source` marker
	classes agreed; indicator color and configuration were not checked.
- DUI-027: New Document autocomplete opened, but no matching option for the
	selected drawer type was found with the current locator; type comparison blocked.
- DUI-037: with explicit permission, one page was dragged from Closing Disclosure
	to the untagged 1-4 Family Rider type while using LOS instead of the required
	Rules filter. The target count increased from one to two and LOS reapplied.
	Rules behavior remains untested. No Submit was clicked; persistence after the
	browser session was not independently checked.

See the [execution workbook](../artifacts/reports/downstream_use_indicators_execution_results.xlsx)
for per-scenario outcomes. The latest HTML report represents only the last
selected rerun, not the entire DUI execution.

Last inspected against the authenticated UAT Classification HIL page on 2026-12-16. The reference records UI locators and sanitized API route patterns only; tenant/project/loan identifiers and credentials are intentionally omitted.

## Confirmed live controls

| Control | Locator | Live evidence / notes |
| --- | --- | --- |
| All usage pill | `//button[@type='button' and text()='All']` | Button in the `usage-filter` group; count is a nested `span.usage-count`. |
| Used downstream pill | `//button[@type='button' and text()='Used downstream']` | Button in the same group; count is a nested `span.usage-count`. |
| DE pill | `//button[@type='button' and text()='DE']` | Button in the same group; count is a nested `span.usage-count`. |
| LOS pill | `//button[@type='button' and contains(@class,'usage-pill') and starts-with(normalize-space(.),'LOS')]` | Live button text was `LOS` followed by its count; class included `usage-pill`. |
| Rules pill | `//button[@type='button' and text()='Rules']` | Button in the same group; count is a nested `span.usage-count`. |
| Document name/code search | `input[placeholder="Search Document or Code"]` | Live text input; parent class included `dt-search`. |
| Borrower filter icon | `#borrowerFilterIcon` | Live title `Filter by Borrower`; it had class `searchFilter filter-disabled` on the configured loan, so the control was not usable for validating borrower filtering in this session. |
| Active filter summary | `//div[contains(@class,'divFilter')]//label` | After selecting LOS, this displayed `Filter: Used downstream (LOS)`. The containing element had class `divFilter`. |
| Clear active filters | `//div[contains(@class,'divFilter')]//span[contains(@class,'clear')]` | The summary bar's sibling span had class `clear` and text `Clear`. The reset scenario now clicks this control. |
| Document/page drop-list surface | `#tile1-list-grid` | Live element had classes `cdk-drop-list list-item-view example-boundary h-100`; no populated draggable page source was present, so this is not yet a verified DWUI_053 drop target. |
| Usage badge within a document row | `following-sibling::app-usage-tags//span//span` | Relative to the existing document-name locator. Badge text is DE, LOS, or Rules; hover title contains additional counts. |
| Document-type drawer | `.doc-doctype` | Live UAT drawer; initial width measured at 300 px. |
| Drawer resize separator | `div[role="separator"][aria-label="Resize the Document Type panel"]` | Live separator; 8 px wide, with `aria-valuemin="240"` and `aria-valuemax="560"`. It receives pointer events over the collapse control at a 450 px drawer width. |
| Drawer collapse control | `.doc-doctype a.lnk-collapse` | Live anchor with class `lnk-collapse ce-left`; Playwright's user-like click was intercepted by the overlapping resize separator at 450 px. Collapse behavior could not be completed. |
| Drawer width preference | `localStorage["dchil.drawerWidth"]` | DWUI_012 explicitly uses this key. Invalid text and blocked storage both left the drawer visible at 300 px; the oversized-value behavior is recorded below. |

## Observed API route pattern

The page requested a document-types resource with this sanitized path shape:

`/classificationhil/api/v1/projects/{projectId}/loans/{loanId}/document-types`

The observed request was `GET` with HTTP 200. Its response shape contained `data.documentTypes[]`, and each sampled item included a `usage` object with `dataExtraction`, `known`, `losFields`, and `rules` fields. This UAT build carries usage metadata in the document-types response. A browser-local 503 interception was used for DWUI_054; it does not change server data. Locator discovery strips query strings and replaces numeric/UUID path segments; response bodies are reduced to key/type shapes and values are not stored.

## Not confirmed in this session

- Review Documents filter and its selector: not exposed by the configured loan's visible control snapshot.
- Combined filter label: the summary element is confirmed, but a Smith borrower could not be selected in this loan to validate the expected combined text.
- Drag/drop source selector: no populated draggable page was present in the inspected loan. The drop-list surface is only a candidate until verified with suitable pages.
- A usable borrower selector: the borrower icon was disabled for the configured loan.
- Usage failure: a browser-local 503 can be applied to the observed document-types GET. This is safe from UAT data changes; the observed UI fallback result is recorded below.

## Historical observations for the previous DWUI inventory

The following observations refer to the prior catalog and are not results for
the new DUI cases. Their IDs must not be used to select current DUI scenarios.

- DWUI_047: LOS-only filtering passed against the inspected UAT loan.
- DWUI_051: deselecting DE, LOS, or Rules falls back to Used downstream; Clear also restores the All baseline. These checks passed live.
- DWUI_055: LOS plus partial document-name search passed live.
- DWUI_054: the experiment returned a browser-local 503 for the entire document-types request, not the underlying Common usage request specified by the workbook. The pills disappeared and the document list was empty, but this does not establish how the application behaves when usage alone fails. The execution report currently records FAIL; treat it as inconclusive, not a confirmed product defect. The interception was removed afterward; no UAT service data was changed.
- DWUI_009: FAIL. After resizing to 450 px, the live collapse control locator resolved, but its click was intercepted by the resize separator. The drawer was restored to its initial size; no Submit action was used.
- DWUI_012: invalid `abc` and blocked-storage variants passed (drawer remained at 300 px, with no storage-related console error for the blocked case). The oversized `9999` variant failed: the drawer opened at 300 px instead of the expected 560 px maximum. The browser-local storage value was removed after the check.
- DWUI_010: the same-loan reload scenario passed at 420 px. The separate step of opening a different loan was not tested; this is partial case coverage only.
- DWUI_013: blocked on the configured loan because no visible document type name exceeded the required 60 characters. A loan with a suitable long name is needed to validate layout at both widths.
- DWUI_014: version-row structure was captured by temporarily expanding a document type and restoring it. A suitable long version file name and its exact selector have not been verified; the case is not yet automated.
- DWUI_049, DWUI_050, DWUI_052, DWUI_053: not yet complete. The current loan has a disabled borrower filter and no review-documents control, no Smith-borrower scenario data, no second reviewer/loan setup, and no populated draggable page source. Confirmed partial locators are documented above.

The current [Downstream Use Indicators workbook](../test_data/Downstream_Use_Indicators_Test_Cases.xlsx) contains 51 DUI cases; the [Missing Document Warnings workbook](../test_data/Missing_Document_Warnings_Test_Cases.xlsx) contains 69 cases. Current registration is summarized in the generated coverage report.

## Historical test-data prerequisites

- DWUI_049 and DWUI_050: a loan with a Smith borrower and Review Documents data, and with borrower/review filters enabled.
- DWUI_052: two authorized reviewer accounts and two accessible loans; credentials should remain in local environment configuration, not this document or chat.
- DWUI_053: a loan with a LOS-filterable source page and a known untagged drop target.

The observed LOS pill and document-search input are registered in the page object and used by the LOS-only/fallback and LOS-plus-search scenarios. Both were exercised live against the inspected UAT loan and passed.
