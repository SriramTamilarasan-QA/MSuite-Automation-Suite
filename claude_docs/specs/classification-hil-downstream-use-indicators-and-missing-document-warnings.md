# Classification HIL: downstream-use indicators and missing-document warnings

Nov 26, 2026 · @Adam

## Summary

Classification HIL will tag each document type and version with what uses it downstream (**Data Extraction**, **LOS Fields**, **Rules**). Reviewers can narrow the drawer to those types and see which expected documents the loan lacks: what each gap costs, and where the pages may have been filed instead. It warns and never blocks, like Export Preview. The drawer becomes resizable, so long type names show in full.

What the reviewer gets:

1. **Filter to what matters.** A "Used downstream" scope in the drawer's filter, with one pill per consumer and counts.
2. **See gaps before submit.** An "Expected, not in this loan" group at the top of the drawer, and the same check in the submit dialog. Each item gives its impact and any "possibly filed as" hint.
3. **Read the whole name.** A drag-to-resize drawer (240 to 560 px, remembered per user), names on up to two lines, and the full name on hover.

Out of scope: changing how DE, Artifact Generation or the rules behave when data is missing; moving pages automatically; blocking submit; raising LOS conditions for missing documents.

The tags and expectations come from each project's own configuration (DE fields, LOS field mappings, rules). No document type names go in code.

Clickable mock-up, with an illustrative example loan: [HIL Downstream Indicators](https://claude.ai/artifact/JjwV9fG5vGNoyXj456kQr4). It shows the resizable drawer, tags, filter, expected group, impact panel, hints and submit check.

## Today

The drawer knows every type the project allows, but nothing about who reads them. Each downstream process keeps its own document list in its own configuration, and none of it reaches Classification HIL.

**The drawer.** `GET …/loans/{loanId}/document-types` (Document service, `Features/GetDocumentList.cs`) lists the project's types (`SYSRD_Document_Types` joined to `CONF_Document_Type_Project`), with versions (`RD_Document_Type_Version`) and borrower nodes. The UI hides types with no pages (`shouldShowDocument`). It loads once when the page opens. Filters cover name search, borrower and review-needed. The LOS Container search (PRs 6155 to 6160, live in UAT) added `losContainers` to `available-document-types`. That is the pattern this design follows: Common works it out, the Document service passes it through, and the UI hides it when absent.

**The consumers, in pipeline order.** Classification HIL submit starts them one after another, so a gap made here first shows up hours later.

| # | Process | Reads documents by | Configured in |
| --- | --- | --- | --- |
| 1 | Data Extraction | Type only; versions play no part | `CONF_DE_Project_DocumentTypes.DE_Enabled` (synced from CaaS `DataExtractionEnabledProjects`), plus a DEaaS model with fields per type |
| 2 | DV HIL | The extracted fields; marks fields "in use" | `CaasComparisonFieldResolver` (LOS fields and rule inputs, per project, 5-minute cache) or `CONF_DE_HIL_IncludedFields` |
| 3 | Rules engine, then Rules Review HIL | Type code plus an optional pinned version in each rule's condition tree; `DOC_PRESENT` checks | `CONF_Rules` (CaaS rules sync into it): `applicable_loan_type_ids`, `applicable_conditions`, `repeat_for_every` LOAN or BORROWER |
| 4 | Artifact Generation: LOS field values | LOS field to MSuite field, then priority rows by type **and** exact version, CaaS transformations, or a value marked as truth | CaaS `LOS_Fields` or `CONF_LOS_Fields`, outbound mappings, `CONF_External_System_Field_Mapping_Priority` |
| 5 | Data Export: LOS documents | Version mapping first, then type mapping, to an LOS Container | `External_System_RD_Mapping`; the project's export filter (`ExportDocumentTypeCodes`, `ExportDocumentVersionCodes`) |
| 6 | Bookmarked or merged PDF | Type | `CONF_MSuite_Document_Priority_Mapping` |

Order: Classification HIL, DE, DV HIL, appraisal, rules, Rules Review HIL, then Artifact Generation and Data Export (`ms_orchestration_utility.py`, Python-Utils feature\_uat).

**What exists to build on:**

- DV HIL's `CaasComparisonFieldResolver` already builds, per project, the set of (MSuite field, type, version) that LOS export and rules read. It only runs when `LOS_Fields_Use_CaaS` is on, and has no endpoint.
- RuleConfiguration keeps `CONF_Rule_FieldUsage` current on rule saves and on `POST /rules/import`. But it lists the fields rules read, not the documents. It leaves out `DOC_PRESENT` checks, drops references it cannot match to a field, and merges applicability with outcome references. Walking the rule JSON for type and version avoids all three.
- `validate-submission` (`Features2/Pre_SubmissionDocumentValidation.cs`) is the submit hook. It already returns typed blockers that the dialog renders.
- Page mappings (`CORE_LOAN_FILES_PROCESSED_PAGE_MAPPINGS`) keep each page's original type (`OriginalDocumentTypeId`) and page analysis's `LlmSuggestedDocumentType`. That is the evidence for mis-filing hints.
- Nothing models "expected documents" today. `CONF_Rules.in_scope_document_type_ids` is the closest, and only the Excel export reads it.

## How usage and expectations are worked out

Usage is a per-project fact about configuration. Expectation is a per-loan judgment, made from rules that apply to the loan plus a short curated list. Keeping the two apart stops the drawer from warning about every type that some LOS field could read.

**Usage (the tags), per project:**

| Tag | Derived from | Grain | Notes |
| --- | --- | --- | --- |
| DE | `DE_Enabled = 1` for the project (CaaS `DataExtractionEnabledProjects`) **and** an active DEaaS model with fields for the type | Type. Every version inherits it | A type that fails either gate is never extracted, whatever its pages hold |
| LOS | Each LOS field, then its outbound mapping (a project-scoped mapping beats the unscoped one), then its MSuite field, then the types and versions that can supply it: priority rows, CaaS transformation inputs, and CD fee-table member priorities. A field with no priority rows can come from any type that has the MSuite field | Type and version | **Only source:** one type or version can supply the field. That drives the amber dot. Lift the logic of DV HIL's `CaasComparisonFieldResolver` into Common rather than rebuild it |
| Rules | Walk each active rule's condition tree for DOCUMENT nodes (`documentTypeId`, optional `documentVersion`), including `DOC_PRESENT`. Keep applicability references apart from outcome references | Type and version, plus borrower when `repeat_for_every = BORROWER` | Parse the rule JSON, as `tools/hil-analysis` `refs.py` does. Do not use `CONF_Rule_FieldUsage` |

**Expectation, per loan.** A type, version or borrower is expected when one of these holds:

1. **A rule that applies to this loan needs it.** The loan's type is in `applicable_loan_type_ids` (or the list is empty). The rule's `applicable_conditions` are empty or read only LOS fields, and those evaluate true on the LOS values saved at intake (SFTP and LOS downloads both post them to Common's `SaveLOSDataExtraction`). Its outcome conditions, or a `DOC_PRESENT`, read the document.
2. **The project's expectation list names it.** This is a new CaaS list, per project: a type or version, optional loan types, an optional LOS-field condition, and borrower scope. It covers documents that DE and LOS fields depend on but no rule checks. It starts empty. Configuration adds to it, guided by the types that are the only source of LOS fields and by "Not needed for this loan" counts.

Not expected:

- A type on the project's mute list.
- A rule whose applicability reads document fields. It cannot be judged before DE, so its documents stay "used if present".
- A loan with an empty loan type, which gets no rules at all. HIL says so in one line instead.

**Level of a listed gap** comes from usage. It is "Gap reaches the LOS" when the document is the only source of a mapped LOS field, and "Gap" otherwise.

One configuration check falls out for free: a `DOC_PRESENT` rule on a type that is not DE-enabled can never pass. The rule engine only sees files with extracted values. The usage service reports these pairs so they can be fixed in configuration.

## What a missing or mis-filed document costs downstream

No later stage stops on a missing document. Each one either carries on quietly (DE, LOS fields) or turns the gap into noise (rules come out Not met, LOS conditions are raised). A mis-filed document is worse than a missing one, because its values can still reach the LOS. Classification HIL is the cheapest place to catch both: a missing document is a request to the file, and a mis-file is one drag.

| Process | If missing | If mis-filed under another type | First seen today |
| --- | --- | --- | --- |
| Data Extraction | Nothing is extracted; its fields stay empty | Extracted with the wrong type's model and labels: few, none or wrong fields, possibly on the wrong entity. Not extracted at all if the wrong type is not DE-enabled | DV HIL |
| DV HIL | Fields show empty. The reviewer keys them from elsewhere or leaves them | Wrong values sit under the wrong type. Opening DV HIL marks the top-priority source as truth when none is set, so a mis-filed value can become the truth value | DV HIL |
| Rules engine and Rules Review HIL | Fields read as empty, so comparisons come out **Not met**; there is no "not enough data" result. `DOC_PRESENT` is false. A rule pinned to a missing version has no fallback. If the document sits in a rule's applicability conditions, the rule quietly becomes Not applicable and is skipped | The correct type looks missing (as left), and rules on the wrong type run on the wrong data | Rules Review HIL; checklist report |
| LOS conditions | Rules with a Create LOS Condition action raise a condition for the missing data | Same | In the LOS, for the underwriter |
| LOS fields (Artifact Generation) | The field is left out of the artifact, and the LOS **keeps its current value**. Two exceptions: a transformation set to clear, or a fee table set to clear unfilled lines, **blanks** the LOS field. If the field's priority rows name only the absent type, the fallback is skipped, so the field stays empty even when another type holds a value | Priority matching ignores it, but its value can still win as truth or by fallback, so **a wrong value is written to the LOS** | Ops' review in the LOS, after export |
| LOS documents (Data Export) | Nothing goes to that LOS Container | Uploaded to the wrong type's LOS Container with that type's naming. Dropped if the export filter excludes the wrong type. A type with no mapping goes to Not Mapped | Ops' review in the LOS |
| Bookmarked or merged PDF | No bookmark, no error | Bookmarked under the wrong type | Whoever reads the PDF |

So the UX does three things:

- **Shows usage while pages move.** The tags mark which documents the rest of the loan depends on.
- **Lists expected gaps, with evidence of where the pages went.** The cost is spelled out in the reviewer's terms, not as configuration.
- **Records "not needed for this loan".** DV HIL, and anyone reviewing Not met rules later, can then tell a known gap from a missed one.

## Usage tags and the "Used downstream" filter

Each drawer row gets up to three small text tags: **DE**, **LOS** and **Rules**. Each tag gives its count on hover, so a reviewer can see at a glance which documents the rest of the loan depends on. Type rows show what any of their versions use. Version rows show only their own version's use, because a CD's Final version can feed LOS fields that its Initial version does not. DE works per type, so every version of a DE type shows DE.

| Tag | Shown when | Hover text (example) |
| --- | --- | --- |
| DE | The type is DE-enabled for the project and has a DEaaS model with fields | Data Extraction: 42 fields |
| LOS | At least one LOS field mapping reads a field of this type or version | LOS Fields: 18 fields, 6 only from this document |
| Rules | At least one active rule reads a field of this type or version, or checks that it is present | Rules: 3 rules (Hazard coverage, Effective before closing, ...) |

Design rules:

- Tags are text, not colour alone, and use one neutral style. The only colour is an amber dot on LOS when some field has no other source, because those gaps reach the LOS.
- No tag means "nothing downstream reads it". Those documents still go to their LOS Container. The LOS Container chip from the type-search work covers that.
- The same tags appear on options in **Reclassify To** and **New Document**, beside the LOS Container line. Moving pages from a tagged type to an untagged one then visibly drops the data.
- Tags come from configuration through the services (see the downstream-use model). The UI holds no type names or codes.

**Filter.** A new "Used downstream" group sits in the existing filter row, beside the review and borrower filters:

- `All` (default), `Used downstream`, then one pill per consumer: `DE`, `LOS`, `Rules`. Consumer pills are multi-select and match any selected consumer. Each pill shows its count of types in this loan.
- It combines with Review Documents and Borrower (all must match). The "Filter:" label names it, for example "Filter: Used downstream (LOS) & Borrower - Smith", and Clear resets it.
- The choice is remembered per user, like the drawer width.
- During a drag from the centre panel the filter is ignored, as the review filter is today, so every drop target stays reachable.

The pills hide when the usage call fails or the services are not deployed. The drawer then works as it does today.

## Expected documents, gaps and possible mis-filing

An amber **Expected, not in this loan** group sits at the top of the drawer. It lists each expected type, version or borrower that has no pages, and the reviewer opens one to see what the gap costs and where the pages may be. The list updates as pages move, and it never blocks submit.

**What counts as expected.** The server returns this loan's expectations, whether or not they are present. The UI then marks as missing those with no pages in the current tree. Moving or reclassifying pages updates the list at once, with no reload. The drawer itself loads only once today.

| Level | Meaning | Listed? |
| --- | --- | --- |
| Gap reaches the LOS | Expected for this loan (see how expectations are worked out), and the only source of a mapped LOS field | Yes, ▲ |
| Gap | Expected for this loan. The gap affects DE, DV HIL or rules, but no LOS field depends on it alone | Yes, △ |
| Used if present | Used downstream, but not expected for this loan | No: tagged only |

Expectations have three grains, because gaps are often below the type:

- **Type**: no Home Owners Insurance in the loan.
- **Version**: a Closing Disclosure is present but has no Final version, which the LOS fee fields read.
- **Borrower**: for borrower-scoped types, each borrower the rules run for. For example, B2 has a W-2 but no paystub.

**The detail panel.** Opening an item shows three things in the centre panel, as in the mock-up:

1. **Why it is expected**: the rules and LOS field counts behind it, and the loan attributes that made a rule apply.
2. **If it stays missing**: one line each for Data Extraction, DV HIL, LOS fields, Rules and LOS documents, each marked "Gap reaches the LOS", "Gap" or "No effect". The wording comes from the impact model in this doc.
3. **Possibly filed as**: up to three hints, strongest evidence first, each with Open, which jumps to the pages so the reviewer can drag them using today's drop panel.

Hints, strongest first:

| Evidence | Example hint |
| --- | --- |
| Pages first classified as the missing type, then changed by Indexing or a reviewer (page mappings keep the original type) | 3 pages in MISCELLANEOUS were first classified as Home Owners Insurance |
| Page analysis suggested the missing type for a page filed elsewhere | Page 3 of B2's W-2 looks like a paystub |
| Unversioned pages in the missing version's type | 4 unversioned pages in CLOSING DISCLOSURE |
| Another type in the loan files to the same LOS Container | EVIDENCE OF INSURANCE is in this loan (same LOS Container) |
| Catch-all types with pages (Miscellaneous, Not Mapped) | MISCELLANEOUS has 12 pages that were not checked |

**Reviewer actions on an item:**

- **Open**, on a hint: go to the pages.
- **Add it with New**: opens New Document with the type, version and borrower already picked.
- **Not needed for this loan**: asks for a reason ("Does not apply to this loan", "Will arrive later", "Already in the LOS", or Other with a note). It is saved on the loan, shown greyed in the group, left out of the submit check, and shown to DV HIL reviewers. Counts per type feed the per-project tuning: a type marked not needed on most loans is a candidate to mute.

**At submit.** Both submit dialogs gain a "Downstream check" section beside the Export check. It lists open gaps with their level, plus a count of items marked not needed. The Submit button shows a small amber count. With the project set to "Warn and confirm", Submit waits for a tick ("I've checked: these documents are not in the loan file yet"), as Confirm Empty Required Metadata does. Otherwise it is information only.

## Resizable drawer and long names

The drawer becomes drag-to-resize, from 240 to 560 px, and remembers each reviewer's width. Long names wrap to two lines instead of being cut off. Today it is fixed at 300 px (`src/styles.css` line 4760, `.doc-doctype.doc-expand`), and the collapse handle is pinned at `left: 300px` (`docs-classification.component.scss` lines 1009 and 1013). Each row already carries a chevron, a folder icon, DROP, the review dot, the duplicate chip, the page count and the lock. Only about 150 px is left for the name, which `.txtTruncate` cuts with an ellipsis. Adding usage tags makes this worse, so the resize ships first.

| Change | Detail |
| --- | --- |
| Splitter | A 6 px handle on the drawer's right edge. Drag to resize; double-click to fit the longest visible name; keyboard arrows move it 16 px. The collapse handle follows the width. |
| Width bounds | Minimum 240 px. Maximum 560 px, and never more than 35% of the window, so the page view keeps its room. |
| Remembered | Width saved per user in `localStorage` (`dchil.drawerWidth`), read in try/catch. Default stays 300 px. |
| Names | Type names wrap to two lines (`-webkit-line-clamp: 2`), then ellipsis. Version file names stay on one line, since they are long by design. |
| Tooltip | Every type and version row gets the full name, plus the type code, in `title`. Today only name-in-place rows have one. |
| Badges | Badges keep a fixed right-hand column, so names line up. Under 280 px, usage tags drop onto a second line under the name. |
| Search | Search Document also matches the type code, so a reviewer who knows `DTSPROAR` finds the appraisal. |

The splitter is plain CSS width on the `.doc-doctype` container plus a pointer-drag handler. No layout library is needed, and the centre panel already flexes.

## API and data changes

Follow the LOS Container search pattern. Common works out per-project usage. The Document service adds it to the lists the UI already loads and works out the per-loan expectations. Every new field is optional, so each service can deploy on its own and the UI hides what is absent.

*Diagram: Configuration reaches the drawer through two services (usage and expectation flow · 4 configuration sources, 2 services)*

DE, LOS and rule settings stay where they are. Common reads them once per project, and the Document service adds the loan's own data before the drawer sees it.

| Repo | Change |
| --- | --- |
| MSuite.Ruleconfiguration | New `GET /rules/document-dependencies?projectId=`. It walks every active rule's condition tree and returns, per rule: id, name, type and version references, each marked as applicability, outcome or `DOC_PRESENT`; `repeat_for_every`; `applicable_loan_type_ids`; and whether the applicability conditions read nothing, LOS fields only, or document fields. The rule schema owner does the parsing, so CaaS rules and `/rules/import` need no extra sync step |
| MSuite.Services.Common | New `POST /api/v2/document-type-usage` {projectId}. It returns, per type and version: `de` {enabled, fieldCount}; `los` {fieldCount, onlySourceCount, fields}; `rules` {ruleIds, names}; and the configuration check pairs (`DOC_PRESENT` on a type that is not DE-enabled). LOS usage reuses the resolver logic lifted from DV HIL. It covers both CaaS and legacy LOS fields, as `document-type-containers` does. Cached 5 minutes per project; failures are not cached |
| MSuite.Services.Common (CaaS model, FaiModelStudio) | New per-project entity `Expected_Document_Rules`: type, version, loan types, optional LOS-field condition, borrower scope, and mode (expect or mute). Synced like other project configuration |
| MSuite.Services.Document | Adds optional `usage` to `document-types` (the drawer) and to `available-document-types` (the pickers), cached and fail-soft like `losContainers`. New `GET …/loans/{loanId}/expected-documents`: this loan's expectations (rules applied using the loan type from `CORE_Loans` and the loan's LOS-sourced field values), each with its level and reasons, plus hints and saved decisions. New `POST …/expected-documents/decisions` to save "Not needed for this loan". `validate-submission` gains non-blocking `ExpectedDocument` items, so it never changes `canSubmit` |
| MSuite.Database | Table `DCHIL_Expected_Document_Decisions` (Loan\_Id, Document\_Type\_Code, Document\_Version\_Code, Borrower\_No, Reason, Note, Created\_By, Created\_Date). Project column `ClassificationHILExpectedDocuments` (tinyint: 0 off, 1 warn, 2 warn and confirm) |
| MSuite.Services.ProjectConfiguration | The setting's Fields row and cascade, through the project-config-change process |
| MSuite.Services.DataExtraction.HIL | Reads the decisions, so DV HIL shows "Marked not needed in Classification HIL" against fields from that document |
| MSuite-UI | Resizable drawer; tags on drawer rows and picker options; the Used downstream filter; the Expected group and detail panel; the Downstream check in both submit dialogs |

**How hints are found** (Document service, per missing item, read-only): page mappings where `OriginalDocumentTypeId` or `LlmSuggestedDocumentType` is the missing type but the page now sits elsewhere; unversioned (MV) pages in the missing version's type; other types in the loan with the same LOS Container (from `losContainers`); then catch-all types with pages. Up to three per item, strongest first.

**Cost.** The drawer gains one cached Common call per project every 5 minutes. The expected-documents call reads the loan's page mappings and LOS values once per page load. The UI then re-checks presence locally as pages move.

## Configuration and rollout

The tags, the filter and the resizable drawer need no flag. The expected-documents check gets one project setting, because derived expectations need tuning per customer before reviewers see them.

| Setting | Values | Default | Why |
| --- | --- | --- | --- |
| None: usage tags and filter | Shown when Common and the Document service answer | On where deployed | Same rule as the Export Preview and the LOS Container search: the feature hides itself when a service is missing |
| Expected Documents Check (`ClassificationHILExpectedDocuments`) | Off / Warn / Warn and confirm at submit | Off | A false "missing" warning costs reviewer trust. Each project is turned on after Ops review its warnings in UAT |
| Per-project tuning (CaaS) | Mute a type or version from "expected"; add a type the rules do not cover | Empty | Lets Ops say "never expect X" without changing rules or mappings |

The setting goes through the project-config-change process: a column script, a Fields row in `ProjectConfigurationSchema.xlsx` (Classification HITL UX section, cascading from ClassificationHilEnabled), and the functional reference.

Rollout:

1. **UAT.** Deploy Common, then RuleConfiguration if it changes, then the Document service, then the UI (the LOS Container order). Turn on Warn for eLEND (UAT project 13) and EMM ICD (UAT 20043), which have the most LOS mappings and rules.
2. **Prod.** Ship the tags, filter and resize to every project. Turn on Warn per project once Ops have reviewed its warnings in UAT and its expect/mute list is tuned.
3. **Confirm at submit** only where a customer asks for it, as with Confirm Empty Required Metadata.

## Decisions needed

Eight decisions shape the build. Each has a recommendation; the first three change what reviewers see.

| # | Question | Recommendation |
| --- | --- | --- |
| 1 | Are expectations derived from configuration only, or derived plus a per-project CaaS tuning list? | Both. The tuning list starts empty and is filled from "Not needed for this loan" counts. |
| 2 | A rule whose applicability reads document fields cannot be judged before DE. List its documents as expected? | No. Treat them as "used if present" (tagged, not listed). List only rules with no conditions, or conditions on LOS fields and loan type. |
| 3 | A loan with no loan type gets no rules at all (the engine filters on it first). Warn about that in Classification HIL? | Yes, as one information line in the group: "Loan type is empty: no rules will run on this loan". |
| 4 | Borrower-level rules: expect the document for every borrower on the loan, or only borrowers who have some documents? | Every borrower known to the Loan service, as the rule engine runs them. |
| 5 | Save who marked an item "Not needed", and why? | Yes. It is new data anyway, and DV HIL and the tuning list both read it. |
| 6 | Should a look-back over previous loans set a threshold before a project gets Warn? | Decided (26 Nov): out of scope for now. No look-back over previous loans and no threshold; a project gets Warn after Ops review it in UAT. |
| 7 | A file that is classified but has no extracted values is invisible to the rule engine, so DOC\_PRESENT says it is absent. Fix that here? | No. Raise it as a separate rule-engine change. The tags make the case visible. |
| 8 | Rules pinned to a version have no fallback when the loan has another version. Should HIL say "wrong version" rather than "missing"? | Yes. The version-level item names the versions the loan does have (as in the CD example). |

For scale: in the GenWay rules analysis, the document a rule needed was missing in 34% of rule outcomes that ended Not met or were changed by a reviewer. It was present but invisible to the engine in 9%, and in the wrong version in 3% (`MSuite.Agent tools/hil-analysis/genway-10002/findings.md`).

## Build plan

Three phases. Each one ships something reviewers can use, and the first needs no backend. Every PR goes into develop with a main cherry-pick, and deploys run in the order listed.

| Phase | Ships | Repos, in deploy order | Gate to the next step |
| --- | --- | --- | --- |
| 1. Readable drawer | Drag-to-resize drawer, two-line names, full-name tooltips, search by code | MSuite-UI | None: goes out with the next UI release |
| 2. Usage tags and filter | DE, LOS and Rules tags on drawer rows and picker options; the Used downstream filter; the configuration-check list | Ruleconfiguration, Common, Document, MSuite-UI | Tag counts spot-checked against configuration on UAT eLEND (project 13) and EMM ICD (20043) |
| 3. Expected documents | The Expected group, detail panel, hints, "Not needed for this loan", the submit Downstream check, the setting, the `Expected_Document_Rules` expect/mute list, and the DV HIL note | Database, FaiModelStudio, ProjectConfiguration, Common, Document, DataExtraction.HIL, MSuite-UI | Warn on in UAT for projects 13 and 20043 and reviewed with Ops; then Prod per project |

Phase 2 is useful alone: reviewers see what matters while they move pages, before any warning logic exists. Phase 3 ships with the setting off. Each project is turned on after Ops review its warnings in UAT, because a noisy warning list would teach reviewers to ignore it.
