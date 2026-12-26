# Plan: screen-reader-agent-for-blind-users

From the roadmap in `Github_Updates/github-roadmap.md`. Standards in `Github_Updates/projects/STANDARDS.md`.

### `screen-reader-agent-for-blind-users` (backlog)

**Key features:** Spoken page summaries, confirmed actions, task success tests

**Question:** can a blind user complete real web tasks faster and more safely with an agent that summarises the page and acts only on confirmation than with a screen reader alone?

**One sentence:** a Python agent that loads a page in a real browser, reads its accessibility tree (roles, names, states), speaks a short summary that still names every control the task needs, and performs one concrete action at a time after the user says yes.

**What this is and is not.** This is not a certified assistive product, and evaluation with blind users is pending. The task measurements here count how many words a listener would hear and how many inputs they would give when the instructions are known in advance. They do not measure how a real user would experience the agent. That needs blind participants, a study design and an ethics review.

**Baseline.** A screen reader in browse mode reads the page's accessibility tree in document order: headings, landmarks, links, buttons and fields, one item at a time, with keyboard shortcuts to jump by heading, landmark or form field. NVDA is the reference reader, but it is not scriptable from Python in a way that would make a fair automated comparison, so the baseline here is a plain read-out of the same accessibility tree the agent sees, in document order, counting words until the user reaches the control they need. The baseline gets the same tree, so the comparison is about presentation and interaction, not about the browser.

**Why the accessibility tree and not the DOM.** Screen readers do not read HTML. They read the accessibility tree the browser builds from it: each node has a role (button, link, textbox, heading), an accessible name (computed from label, `aria-label`, `alt`, text content), and states (checked, expanded, required, disabled). WCAG 2.2 success criterion 4.1.2 "Name, Role, Value" requires exactly this information to be exposed for every user interface component, and 1.3.1 "Info and Relationships" requires structure such as headings and landmarks to be programmatically determinable. Reading the same tree means the agent sees what a screen reader would see, including when a page is badly built: an unlabelled button is "button" to both.

**The hard problem.** Two things, and they pull against each other.

1. *Short summaries that never omit the control the user needs.* A summary that lists every link on a news home page is as long as the page. A summary that lists only the "main" actions will one day drop the "Skip to content" link or the fourth filter checkbox that the user's task depends on. The design here is a fixed summary shape with a budget per section, plus a guarantee: every form control and every button is always named, links inside `main` are named up to the budget, and anything cut is counted ("and 14 more links") with a command to hear them. The coverage test checks, for every task in the task set, that each control the task needs appears by name in the first summary. Where it does not, the result is reported, not hidden.
2. *Actions that are always confirmed and never surprising.* The agent proposes exactly one concrete action, names the element by role and accessible name, and does nothing until the user says yes. Actions that cannot be undone (submit, pay, delete, send, order) need a second confirmation that names the consequence ("this submits the form with 3 fields"). WCAG 3.3.4 "Error Prevention (Legal, Financial, Data)" asks for submissions to be reversible, checked or confirmed; the agent applies that rule to its own behaviour. A test drives the agent with a recording browser and asserts that no browser action happens before a yes, and that an irreversible action with one yes does not run.

**Standards used.** The clauses cited here were checked against the W3C text on 2026-12-25. Accname 1.2 and HTML-AAM 1.0 are Working Drafts.

- WCAG 2.2, W3C Recommendation, https://www.w3.org/TR/WCAG22/ — 1.3.1 Info and Relationships, 2.4.1 Bypass Blocks, 2.4.6 Headings and Labels, 3.3.2 Labels or Instructions, 3.3.4 Error Prevention, 4.1.2 Name, Role, Value.
- WAI-ARIA 1.2, W3C Recommendation, https://www.w3.org/TR/wai-aria-1.2/ — roles, states and properties; landmark roles (`banner`, `navigation`, `main`, `complementary`, `contentinfo`, `search`, `form`, `region`).
- Accessible Name and Description Computation 1.2, https://www.w3.org/TR/accname-1.2/ — the order in which `aria-labelledby`, `aria-label`, native labels, `alt`, text content and `title` give an element its name. The extractor implements a reduced version of this algorithm (the common steps; no recursion into hidden subtrees via `aria-labelledby`).
- HTML Accessibility API Mappings 1.0, https://www.w3.org/TR/html-aam-1.0/ — which implicit role each HTML element gets (`<a href>` is a link, `<button>` a button, `<nav>` navigation, `<h1>` heading level 1, and so on).
- ARIA Authoring Practices Guide, https://www.w3.org/WAI/ARIA/apg/ — patterns (accordion, tabs, dialog) used when writing fixture pages so they look like pages built to the guide.

**Parts:** browser control (Playwright, Chromium), accessibility tree extractor (injected script, stable element references), summariser (served model with a coverage check, or rules when offline), instruction parser and action proposer, confirmation gate, speech on CUDA (Kokoro out, faster-whisper in), task set on local pages, comparison script.

| Level | Features |
|---|---|
| 1 Works | `sra open fixtures/pages/contact.html` loads a page, speaks a summary, takes instructions in text mode, proposes one action, executes after yes; irreversible actions need a second yes; 20 tasks on local pages with success checks; tests for coverage, confirmation and task completion; CI |
| 2 Measured | Words heard and inputs given per task, for the agent against reading the same tree in document order and by quick keys, over the 20 tasks, in `results/`; controls the summary omits are counted and reported |
| 3 Hard part | A summariser that adapts the budget to the task (asks what the user wants first, then summarises what matters); recovery when the proposed element is ambiguous (two "Submit" buttons); live pages with dynamic content, re-reading only what changed |
| 4 Proven | Pages with broken accessibility (unlabelled buttons, div soup, focus traps); timing with a real voice pipeline; a study protocol written for blind participants, and the honest statement that this repo stops before running it |

### Level 3 design

Level 2 showed the agent makes the user hear more words than either read-out. About half were opening summaries and half were the back-and-forth. Each change below is a switch, so its saving can be measured on the same 20 tasks, and none of them may remove a confirmation.

1. **Goal first.** On arrival the agent says the page title, any open dialog or message, and how much is on the page, then asks what the user wants. It answers with the controls that goal needs. If one control of a form is needed, the whole form is described, because leaving out a required field would block the user later. What was not mentioned is always counted. "Read page" still gives the full summary.
2. **Short turns.** A proposal names the action and asks. The report says "Done" when the page now holds what was asked for, and says more only when it does not.
3. **Several fields at once.** One sentence may fill several fields. The agent reads every value back and asks once. Clicks are never part of it, so nothing is submitted this way. It stops at the first field that fails or changes the page, and says which were filled.
4. **Changes only.** After an action, and when a live page moves on by itself, the agent says what appeared, went or changed. Regions the page marks as live are read out. Other changes are only counted, so a ticking clock does not talk over the user.
5. **Ambiguous controls.** Controls with the same name are told apart by their table row, form, group or heading, and can be named that way: "click Edit for Work address".

**Guard against tuning.** The goal matcher could be fitted to the 20 goals it is measured on. Every task therefore has a second wording, committed before the matcher was written. Both are reported. The matcher is not changed to improve the second set.

- **Hard problem:** stated above. Coverage versus length, and confirmation that is strict without becoming tiresome.
- **Baseline:** two read-outs of the same tree. Document order stands in for listening from the top. Quick keys, jumping between items of one kind, stand in for a practised screen reader user who makes no mistakes, and are the harder one to beat.
- **Done when (level 1):** one command runs a task on a local fixture page end to end in text mode; every one of the 20 tasks has a success check and the agent passes it when driven by the instructions in `fixtures/tasks.json`; the coverage test reports which needed controls the first summary names; the confirmation test proves no action runs before a yes; CI is green; README has one real run's output.
- **Done when (level 2):** `results/` has per-task words and steps for agent and baseline, produced by one script, with the command in the README, and the README says where the agent is longer or fails.
- **Needs:** Chromium via Playwright. A GPU machine for the models: vLLM serving an OpenAI-compatible endpoint for summaries, `faster-whisper` on CUDA for speech-to-text, and a CUDA text-to-speech model for output. Text mode with the rule-based summariser is a documented offline mode. Tests that need CUDA are marked `gpu`.
- **Risk:** the task set is written by the author, so it can only measure what the author thought of. The fixture pages are hand-written, so they are cleaner than most of the web. Both are stated in the README limits.

## Status

**Level 2 reached for the offline mode, 2026-12-25.**

- Level 1 is done: the commands, confirmed actions, 20 checked tasks, coverage tests and CI.
- Level 2 is measured with rule-based summaries, in `results/tasks-rules.json`. All tasks complete. The agent needs fewer inputs in total than either read-out but makes the user hear more words than both. On listening, the answer to this project's question is no so far.
- The model-written summary and speech have not been run on a GPU machine. Their logic is tested here, and the calls match the libraries' published signatures. The tests marked `gpu` and the model row in the README are waiting for that machine.

Next, level 3, in the order the numbers suggest:

1. Ask what the user wants first, and summarise for that. The first summaries are about half of what the agent says, and on their own they are longer than doing every task by quick keys.
2. Say less per step, which is the other half. The proposal repeats the instruction and the report repeats the proposal. Confirmations must stay, but they can be shorter.
3. Take several fields in one utterance, then confirm them together. Forms are where the agent needs more inputs than quick keys.

## Decisions

- **2026-12-25, fixture pages are hand-written models of public pages, not saved copies.** The brief said local static copies. Saving real pages pulls in megabytes of scripts and tracking, breaks offline, and raises licence questions. Each fixture is a small page built the way the public page it is modelled on is built (same landmarks, heading structure, form layout, control names), with a comment at the top naming the model. The cost is that fixtures are cleaner than real pages; level 4 adds broken ones.
- **2026-12-25, own extractor script rather than Playwright's snapshot.** (Corrected: an earlier version said Playwright's snapshot has no element references. The current one does.) Playwright's `aria_snapshot_json()` gives roles, names, states and references. It does not give form membership, a radio button's group question, drop-down options, hints or input types, and the confirmation gate and the summary need those. The extractor uses a reduced name computation, so a test compares its roles and names with Playwright's on every fixture page.
- **2026-12-25, the model writes the summary, rules check it.** (Replaces an earlier decision that made the rules the default.) Summaries come from an OpenAI-compatible endpoint, normally vLLM. A model can drop a control, so its text is checked against the tree and any field or button it left out is added by name. The rule-based summariser stays as the offline mode. Canned summaries and the recording browser are test doubles and live under `tests/`.
- **2026-12-25, every change goes through a pull request.** Work before this date was committed to `main` directly.
- **2026-12-25, `file://` URLs for fixtures.** Chromium submits GET forms to `file://` targets, so a results page can read the query string and show a confirmation. No local server, no ports, nothing to clean up.
