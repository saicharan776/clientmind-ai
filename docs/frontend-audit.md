# ClientMind AI - pre-change audit | 16 December 2026

Scope is the local Next.js preview with the existing React store and fixtures. No hosted tests. Source review covers all route entry points, the shared layout and controls, mock state, engine and data. TypeScript and production compilation passed before changes. This report was written before editing application code.

## Observed in the browser

The owner dashboard reported 6 interactions and 7 memories while December showed 58 and 112. Clicking July switched to 18 and 26. The “Recent Activity” list started with October even with December entries. The screenshot after selecting a month showed the top of the desktop navigation scrolled offscreen. Table view and a no-match directory search worked. The creation dialog opened. An unknown mock email entered Alex's owner dashboard. Elena's directory listed Aarav and Marcus, but her portal showed Zoya. Direct client navigation exposed the Team assignment matrix, assistant, memory explorer, document upload and settings reset. Checking the document confirmation then replacing the text with a space left Approve enabled.

The browser loaded 14 routes at 1440×900, 1366×768, 768×1024, 390×844 and 360×800. At 360 Documents overflowed main by 17px. At 768 a document filename exceeded its flex container. No additional visible overflow flagged by the main and child-container scan. That does not measure every drawer, table or long user value. The initial console sample returned no warnings or errors.

## Priorities and acceptance criteria

|Priority|Area|Problem and consequence|Recommended change|
|---|---|---|---|
|P0|Role changes, portal, team, profile, assistant|The portal uses raw client records and a fallback unrelated to assignment. Sidebar visibility alone leaves staff pages reachable. State from the old persona can remain visible.|Scope the portal and team, gate staff pages, remount on persona change and prevent a temporary owner view during hydration.|
|P0|Documents|Approval can be given to changed text. PDF and DOCX previews invent requirements. This can put unreviewed claims into memory.|Clear confirmation after edits, reject blank approvals, explicitly label manual entry and samples, enforce the advertised limits.|
|P1|Sign in|Unknown email falls back to the owner. Suspended members can be selected.|Reject invalid profiles, limit the selector to active users and make the mock password behavior explicit.|
|P1|Dashboard|Multipliers inflate counts. Old records lead and outbound approval lacks context.|Use visible records, order by date, show a preview before approval.|
|P1|Settings, memory, clients|Reset, delete and archive act immediately. Corrections can leave stale profile guidance in drafts.|Add confirmation and use active memory for subsequent guidance.|
|P1|Documents, mobile shell|Long filenames push content beyond the viewport. Header can grow with persona names.|Wrap filenames, constrain flexible children and retest mobile layouts.|
|P2|Assistant, memory, interactions|Cloud readiness and fabricated precision blur the distinction between local examples and live results.|Label the simulation, explain evidence and surface uncertainty.|
|P2|Modal, notifications, navigation|Escape alone does not contain focus. Feedback needs an announcement. Sidebar scrolls away.|Use a native dialog, keyboard focus styles, persistent desktop navigation and live feedback.|
|P2|Registration, recovery|Registration changes shared demo state. Recovery simulates a message. Passwords cannot be inspected.|Make simulated outcomes explicit and add password visibility.|
|P2|Commitments, team|Portal roles can encounter internal draft details. Matrix and role changes need clear context.|Hide drafts from portal users, restrict team administration and require review.|
|P3|Visual system|Dense small secondary text and multiple badge treatments compete with reading. Motion has no reduced mode.|Preserve layout, improve contrast, focus and touch targets, apply the preferred navy and violet selectively.|

Role switching is a demonstration. All fixtures are shipped to the browser. Frontend restrictions cannot provide real authorization. Backend tests were not verified because automatic approval review rejected a run that could call Hindsight.

## Post-change assessment

**7.5/10 - Strong MVP for a guided demonstration with synthetic data.** The best workflow starts with a client conversation, turns a preference into a searchable fact, then lets staff see the source, correct the fact and reuse the correction. The main weakness is telling the difference between a saved fact, a profile default and a simulated suggestion. A business owner should never need to understand bank IDs or operation codes to decide what to do next.

Scores are judgments of the UI and mock workflow after changes. No credit is given for live services. The overall assessment weighs client work and memory quality more heavily than account previews.

| Page | /10 | Assessment and next improvement |
|---|---:|---|
| Login | 7 | Unknown profiles now get an error. Demo role selection is convenient but passwords are illustrative. |
| Registration | 6 | Renames the shared preview and now says so. No new account or isolated workspace. |
| Forgot password | 6 | Preview confirmation is clear. There is no actual delivery or reset step. |
| Dashboard | 8 | December now shows 4 interactions and 4 memories from the fixtures. October has 1 and 2, November 1 and 1. Recent activity begins December 15. Explain how health scores are assigned. |
| Clients | 8 | Creation, table view and empty search work. Improve archived-client recovery and validation guidance. |
| Client profile | 8 | All six tabs opened. Edits survived reload. The number of technical labels makes it harder to scan the relationship history. |
| Interactions | 8 | The saved note immediately appeared in the timeline and memory. Make the selected client prominent before saving. |
| Documents | 7.5 | Review is explicit and edits invalidate approval. PDF and DOCX require manual text. The demo does not store originals. |
| Assistant | 7.5 | Answers show supporting facts. A later answer and generated email used the corrected preference. The local engine uses keywords and templates. Old messages retain historical answers. |
| Memory Intelligence | 8 | Reflection, correction, provenance and audit records are connected. Put plain-language sources and dates above technical identifiers. |
| Commitments | 7.5 | Creation and approval filtering worked. Approval records local state only. Clarify the distinction between approved and delivered. |
| Team | 7.5 | A mock invitation added an employee, suspension removed them from the selector and profile assignment toggled. The matrix still needs testing with large teams. |
| Client portal | 8 | Staff preview respects visible clients. Client feedback appeared as a shared update. The global demo role picker remains available. |
| Settings | 6.5 | Saving worked. Reset is owner-only with confirmation. Account and retention settings are limited to the available demo controls. |

### Changes made

- **P0** Wait for local state before showing a persona. Remount persona-specific views on switch. Restrict staff pages in the client preview, use scoped records for portal and assignments, and hide draft previews from clients.
- **P0** Validate file extensions, the 5 MB limit and nonempty text. Read TXT locally up to 12,000 characters. Remove invented PDF and DOCX summaries and automatically generated claims. Clear approval on edit and guard against repeated approval of the same record. This does not deduplicate separate uploads of the same file.
- **P1** Reject unknown and suspended profiles. Add confirmation before resetting the demo, deleting memory, archiving a client or approving a commitment. Replace inflated chart values with visible record counts for six months and sort activity and due items.
- **P1** Use active facts for personalized drafts. Exclude corrected versions from new recall. Drop unrelated fallback evidence on unmatched general searches. Clear reflection results when their inputs change and clear unsent assistant text on client change.
- **P2 and P3** Label simulated memory, password and registration behavior. Add visible focus styles, native dialogs, live notifications, reduced motion, sticky navigation, responsive wrapping and a local-storage failure notice. Preserve the existing card and navigation layout.

### Browser evidence

The original 360 px Documents overflow was 17 px. The post-fix sweep measured no positive page or main overflow or visible overflowing child containers on 14 routes at five sizes. Width checks cover default states. They do not establish that every open modal, long value, table or zoom level fits.

In an isolated local preview, an unknown email produced an alert. Elena saw Aarav in the portal. Zoya saw the portal on direct visits to the profile, Documents, Assistant, Memory, Team and Settings. The mock owner created Orchid Demo, recorded a cobalt preference and queried it. The assistant showed one supporting fact. Reflect returned cobalt. A correction to amber remained after navigation, appeared in a new answer and informed a generated email. The earlier conversation remained visible. A blank edit disabled document approval. Replacing it with text still required confirmation. Approved text appeared in memory and persisted. Sample loading created a new pending item.

Additional exercises included chart selection, Add Client dialog focus and Escape, editing a profile, employee assignment, an invitation, suspension, creating and filtering a commitment, portal feedback, a settings save, recovery confirmation, password display and registration. These are local browser actions only.

### Final verification and limitations

| Check | Result |
|---|---|
| TypeScript and Next.js production build | Passed on the final revision. 16 static pages generated including framework output. Dynamic profile exercised separately. |
| Responsive checks | All 14 app routes at 1440x900, 1366x768, 768x1024, 390x844 and 360x800. Repeated on the final revision with additional local records. 70/70 rendered with no measured horizontal overflow. Mobile navigation opened and navigated to Documents. |
| Final browser interactions | Restored a suspended user, approved the generated draft, approved a test commitment through confirmation, shared an edited Lumina sample and saw its filename and approved text in the portal. No console errors or warnings in the sampled logs. |
| Isolated document handler | 9/9 passed with a stub upload destination and synthetic File objects. TXT returned its contents. PDF and DOCX had empty manual previews. Unsupported extension, empty input, whitespace, excessive characters, file above 5 MB and a null byte in TXT were rejected. |
| Browser file transfer | Unverified. The in-app browser disconnected twice when setting a local file on the chooser. Drag and drop was not verified. Sample review and portal sharing were tested separately. |
| Local memory engine | Passed isolated assertions on preference evolution, corrected-record exclusion, budget recall, no matching evidence and all six draft types. These were ad hoc checks, not a committed regression suite. |
| ESLint | No standalone configuration found. No independent lint result. |
| Backend tests | Automatic approval review rejected the command because the suite could call Hindsight with configured credentials and test data. No live tests or deployment. |
| Scope check | No edits to backend code, migrations or environment files. Source timestamps were checked. The repository files were untracked, so a tracked Git diff could not establish a baseline. |

**Remaining limits.** Clipboard copying, archive, delete, full reset, all filter combinations, quota failures, screen-reader announcements and physical device behavior were not exhaustively verified. The preview uses one browser's local data. A persona switch is a demonstration only. Role visibility cannot protect sensitive information shipped as browser fixtures. Existing health metrics, confidence percentages and audit latencies are illustrative. Some memory answers can use profile defaults. Conversation history persists but does not imply semantic follow-up understanding. Synthetic test changes may remain in the browser profile for the isolated localhost port 3361.

### Recommended order

1. **P1** Repeat native file selection and drag and drop in a browser with working file transfer. Add repeatable tests for review invalidation, duplicate uploads, corrected facts and persona changes.
2. **P1** Verify archive, delete, reset and cancellation in a disposable fixture. Check profile fallback behavior after deletion and present an explicit source for each recommendation.
3. **P2** Test keyboard-only flows, focus restoration, large text, screen readers and dense team tables. Simplify technical badges and clarify historical answers, simulated metrics and empty states.
4. **P3** Check long names and localized text on real devices. Tune typography and spacing after those tests.

Keep real customer data out of this preview. Beta and production decisions require separately authorized verification of account isolation, durable storage and live integrations.

