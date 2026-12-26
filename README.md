# screen-reader-agent-for-blind-users

A browser agent that tells you what a web page offers, finds what you ask for, and acts only after you say yes, built to answer whether web tasks can be done safely by conversation.

- **All 20 tasks complete**, from filling in a form to deleting one message out of many, in two different wordings of every goal.
- **Nothing happens without a yes.** Sending, paying and deleting need a second one, after the agent says what will happen.
- **45% fewer inputs in total** than moving through the same pages by quick keys: 98 sentences against 178 key presses over the 20 tasks.
- **Several form fields in one sentence**, read back and confirmed together.
- **Repairs pages with broken accessibility.** It finds clickable elements that are not marked as controls and works out missing names from the words nearby, which takes it from 2 to 8 of 11 tasks on such pages.

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/ui-second-yes.png">
  <img src="docs/ui-delete-one-message.gif" alt="The agent's page while it deletes one message. On the left are the 20 tasks, in the middle the conversation and the waiting action, on the right the inbox with the Delete button outlined. The agent asks: Press Delete message from Northway Clothing? After a yes it says: It cannot be undone. Yes again? After the second yes it says: Done. Message from Northway Clothing moved to Trash.">
</picture>

One of the 20 tasks, `inbox-delete-one`, run on a local test page with rule-based answers. A script plays the user. Look at the waiting action: the message is still there after the first yes, and goes only after the second. To open this page:

```
uv run sra ui --offline
```

## Quickstart

Needs Python 3.12 or later and [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run playwright install chromium
uv run sra open fixtures/pages/contact.html --offline
```

`--offline` answers by rules, so this runs without a model. You type, the agent answers:

```
Agent: Contact us - Riverside Council. 1 form, 8 links, 31 words and a search box. What do you
  want to do?
You: I want to complain about a parking ticket
Agent: Form Send us a message: Full name, required; Email address, required; Topic drop-down, now
  General enquiry; Your message, required; Send me a copy of this message checkbox; button Send
  message. Link Parking. Not mentioned: 1 field, 1 button and 7 links.
You: Full name Ada Lovelace, Email address ada@example.org, Topic Parking fine, Your message I
  paid in January
Agent: Full name, Ada Lovelace; Email address, ada@example.org; Topic, Parking fine; Your
  message, I paid in January. Fill in these 4?
You: yes
Agent: Done. 4 fields filled in.
You: click Send message
Agent: Press Send message?
You: yes
Agent: This sends the form, 4 of 5 fields filled. It cannot be undone. Yes again?
You: yes
Agent: Done. Done. Thank you. Your submission was received. 1 link and 13 words.
```

To watch the agent instead, run `uv run sra ui --offline` and open the address it prints. The page shows the web page in use with the control the agent is talking about outlined, captions of the conversation, the accessibility tree entries behind each answer, the waiting action with its confirmations, and running counts of words and inputs. Step through any of the 20 tasks, or open a local test page and type to the agent yourself.

Any URL works in place of the file. Say "read page" for a full summary, "what changed" for news, or "help". `sra read PAGE` prints the whole accessibility tree, and `sra tasks --offline` runs the 20 tasks.

**With a model.** Any OpenAI-compatible endpoint can pick the controls a goal needs and write the full summaries. With vLLM:

```
vllm serve Qwen/Qwen2.5-7B-Instruct --port 8000
export SRA_MODEL_BASE_URL=http://localhost:8000/v1 SRA_MODEL_NAME=Qwen/Qwen2.5-7B-Instruct
uv run sra open fixtures/pages/contact.html
```

**With speech.** Kokoro speaks and faster-whisper listens, both on CUDA.

```
uv sync --python 3.12 --extra speech
uv run sra open fixtures/pages/contact.html --voice speech
```

## Results

**The 20 tasks**, in `fixtures/tasks.json`, on 16 pages written for this project after common public page types. Every task is checked by the state of the page at the end. "Second wording" says each goal in other words that were written before the matching rules.

| Method | User inputs | Hardware | Commit | Command |
|---|---|---|---|---|
| Reading in order | 503 | GitHub Actions, Ubuntu | `55f9e7f` | `uv run python scripts/compare_with_readout.py --offline` |
| Quick keys, one per kind of item | 178 | same | same | same run |
| Agent, rule-based answers | 98 | same | same | same run |
| Agent, rule-based answers, second wording | 107 | same | same | same run |

The agent completed 20 of 20 tasks in both wordings, with a script giving the user's instructions. The two reading methods are counted from the same accessibility trees and the same controls. An input is a key press for them, and a sentence for the agent.

**What the design adds**, from the same machine and commit:

| Measured | Before | Now | Command |
|---|---|---|---|
| Words the agent says over the 20 tasks | 3,805 | 1,580 | `uv run python scripts/measure_savings.py` |
| Words to keep up with 10 events on a live departures board | 712 | 94 | same run |
| Tasks completed where every card has the same buttons | 0 of 4 | 4 of 4 | same run |
| Tasks completed on pages with broken accessibility | 2 of 11 | 8 of 11 | `uv run python scripts/measure_limits.py` |

On a page with 10,000 controls the agent still introduces the page in 16 words, and reads it in 3.0 seconds.

Software: Python 3.13.18, Playwright 1.66.1, Chromium 161.0.8219.4. Per-task numbers are in [`results/`](results/). [`docs/writeup.md`](docs/writeup.md) has the full comparison, including words heard. [`docs/gpu-runbook.md`](docs/gpu-runbook.md) has the commands for a GPU machine.

## Design

The hard problem is saying little without leaving out the one control the user needs, and asking before every action without becoming tiresome.

**It reads what a screen reader reads:** the role, name and state of each element, following [WAI-ARIA 1.2](https://www.w3.org/TR/wai-aria-1.2/), [HTML-AAM](https://www.w3.org/TR/html-aam-1.0/) and the [accessible name computation](https://www.w3.org/TR/accname-1.2/). Each element keeps the same reference between readings, so an action reaches exactly the element that was named.

**It asks for the goal first.** A new page is introduced in one breath. The answer to a goal names the controls it needs, with whole forms kept together so that no required field is missed, and counts everything it did not mention.

**It says only what is new.** After an action it reports what changed. On a live page it reads what the page marks as live, once, and leaves clocks alone.

**It never surprises.**

- Only a plain yes counts. "OK, don't" and "go to Services" do not.
- Sending, paying and deleting need a second yes. The agent recognises them by the control's type and name. This applies [WCAG 2.2](https://www.w3.org/TR/WCAG22/) criterion 3.3.4, Error Prevention, to the agent itself.
- If the page changed after the question, the yes is refused. If an alert arrived, it is read out and the question is asked again.
- Controls with the same name are told apart by their row, card or heading: "click Edit for Work address".
- A name worked out from nearby words is always spoken as "possibly", and such a button needs two confirmations.
- The model never chooses an action, so text on a page cannot make the agent do anything.
- Passwords are never spoken or sent to the model.

**The page that shows it follows the same rules.** `sra ui` can only send words to the agent, so its "Yes" passes the same gate, and a key held down counts as one yes. It is built for the keyboard and for screen readers: each new caption is announced once and politely, the focus stays where it is, and reduced motion is respected. CI runs a whole task by keyboard and checks the page with [axe-core](https://github.com/dequelabs/axe-core).

**Choices rejected.** Reading raw HTML, because it is not what a screen reader exposes. Playwright's own accessibility snapshot, because it lacks form membership, group questions and drop-down options. Letting the model pick actions, because page text could then steer them. Reading every change on a live page, because a clock would talk over the user.

## Licence

MIT, see [`LICENSE`](LICENSE).
