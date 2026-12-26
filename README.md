# screen-reader-agent-for-blind-users

A browser agent that speaks a short summary of a web page and acts only after the user says yes, built to answer whether that gets a blind user through a task with less listening than a screen reader read-out.

It is not a certified assistive product, and evaluation with blind users is pending.

## Quickstart

Needs Python 3.12 or later and [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run playwright install chromium
uv run sra open fixtures/pages/inbox.html --offline
```

`--offline` uses rule-based summaries, so this runs without a model. You type, the agent answers:

```
Agent: Page: Inbox (3) - Riverside Mail. Landmarks: header, Folders navigation, main content and
  footer. Search: Search mail search field, button Search. Buttons: Compose, Delete message from
  Riverside Council, Delete message from Northway Clothing and Delete message from Sam Patel.
  Links in the content: Your parking permit is ready, Your order has shipped and Lunch on
  Friday? Other links: Riverside Mail home and Privacy. Folders navigation: Inbox, Sent, Drafts
  and Trash. 13 words of text. Say 'read text' to hear them.
You: click Delete message from Northway Clothing
Agent: I propose: Click the button 'Delete message from Northway Clothing'. Yes to continue?
You: yes
Agent: 'Delete message from Northway Clothing' sounds like an action that cannot be undone. Say
  yes again to go ahead, or no to stop.
You: yes
Agent: Done. Message from Northway Clothing moved to Trash.
```

Any URL works in place of the file. `sra read PAGE` prints the whole accessibility tree, and `sra tasks --offline` runs the 20 tasks.

**With a model.** Summaries come from any OpenAI-compatible endpoint. On a GPU machine with vLLM:

```
vllm serve Qwen/Qwen2.5-7B-Instruct --port 8000
export SRA_MODEL_BASE_URL=http://localhost:8000/v1 SRA_MODEL_NAME=Qwen/Qwen2.5-7B-Instruct
uv run sra open fixtures/pages/inbox.html
```

**With speech.** Kokoro speaks and faster-whisper listens, both on CUDA. Kokoro needs Python 3.12.

```
uv sync --python 3.12 --extra speech
uv run sra open fixtures/pages/inbox.html --voice speech
```

## Results

Totals over the 20 tasks in `fixtures/tasks.json`. The author wrote the tasks, the pages and the instructions. All methods use the same pages and the same accessibility trees. The read-outs are counted from the same controls the agent used, without speaking them, so they have no completion figure.

| Method | Words heard | User inputs | Tasks completed | Hardware | Commit | Command |
|---|---|---|---|---|---|---|
| Read-out in order | 1,983 | 503 | | GitHub Actions, Ubuntu | `c9014cc` | `uv run python scripts/compare_with_readout.py --offline` |
| Read-out by quick keys | 804 | 178 | | GitHub Actions, Ubuntu | `c9014cc` | same run |
| Agent, rule-based summaries | 3,805 | 125 | 20 of 20 | GitHub Actions, Ubuntu | `c9014cc` | same run |
| Agent, model summaries | | | | | | `uv run python scripts/compare_with_readout.py` |

- **Read-out in order** hears the page from the top until each control it needs.
- **Read-out by quick keys** jumps between items of one kind, as screen readers allow, and hears each one it passes. It assumes the user already knows what kind of control to look for and never picks the wrong one.
- **Agent** counts everything the agent says and everything the user says, including confirmations.

**The agent does not reduce listening.** With rule-based summaries the user hears 1.9 times as many words as reading in order and 4.7 times as many as quick keys. It says fewer words than reading in order on 1 of 20 tasks, and never fewer than quick keys. 1,859 of its 3,805 words are the opening summaries. The rest is proposals, confirmations, reports and the pages that follow.

**The agent does reduce inputs in total,** to 125 from 178 with quick keys and 503 in order. Against quick keys the gain is uneven: fewer inputs on 8 tasks, the same on 5 and more on 7. It gains most when a link is far down the page. It loses on forms, where each step needs a yes and a submission needs two.

**The opening summary named 54 of the 55 controls the tasks needed.** The one it left out is a link far down the news page, past the limit on links. The summary says how many links it cut, and "list links" reads them.

Software: Python 3.13.18, Playwright 1.66.1, Chromium 161.0.8219.4.

Per-task numbers are in `results/`.

The tests that need CUDA or a served model run with `uv run pytest -m gpu`.

## Design

**Reading the page.** The agent reads what a screen reader reads: the role, name and state of each element, following [WAI-ARIA 1.2](https://www.w3.org/TR/wai-aria-1.2/), [HTML-AAM](https://www.w3.org/TR/html-aam-1.0/) and a reduced form of the [accessible name computation](https://www.w3.org/TR/accname-1.2/). Each element gets a reference that stays the same between readings, so an action reaches exactly the element that was named.

**Short summaries that leave nothing out.** A short summary will sooner or later drop the one control the user needs.

- The model writes each control's reference after its name, and the references are checked against the page.
- A field or button the model left out is added by name. A sentence about a control that does not exist is removed.
- Links are named up to a limit and the rest are counted, with a command to hear them.
- If the model fails, the agent says so and reads the rule-based summary.

**Actions that never surprise.** The agent proposes one action, names the control, and waits.

- Only a plain yes counts. "OK, don't" and "go to Services" do not.
- Submitting, paying, deleting and sending need a second yes, after the agent says what will happen and which required fields are empty. This applies [WCAG 2.2](https://www.w3.org/TR/WCAG22/) criterion 3.3.4, Error Prevention, to the agent itself.
- If the page changed after the question, the yes is refused.
- Two controls with the same name are read out with their location and chosen by number.
- Doubtful speech is discarded, because speech recognition can hear a yes in silence.
- The model never chooses an action. Text on a page can affect a summary but cannot make the agent do anything.

**Rejected.** Reading raw HTML, because it is not what a screen reader exposes. Playwright's own accessibility snapshot, because it gives text without a way to act on an element. Letting the model pick actions, because page text could then steer them.

`PLAN.md` has the full design and the decisions.

## Limits

- The task pages are small and well labelled. Many real pages are neither, and an unlabelled button is still just "button".
- Instructions must follow a few patterns such as "click X" and "type X into Y", and must use words from the control's name.
- Whether an action can be undone is judged from the control's type and name, in English. A button called "Finish" outside a form gets one confirmation, not two.
- Pages inside frames and shadow DOM are not read.
- Summaries send the page's text to the model endpoint. What the user typed into text fields is left out, but anything the page itself shows is not.
- Speech cannot be interrupted while the agent is talking.
