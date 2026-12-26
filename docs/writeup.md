# Can web tasks be done by conversation, with a yes before every action?

This is a research tool, not a certified assistive product.

## Question

A screen reader gives a blind person everything on a page, one item at a time. An agent could say only what matters and do the clicking. Two things can go wrong. It can leave out the control the person needs, and it can do something the person did not want. So the question is whether an agent can get someone through real web tasks with less listening and fewer inputs, without leaving anything out silently and without acting unasked.

## Short answer

Over 20 tasks, all completed:

- **Inputs:** 98 sentences to the agent, against 178 key presses with quick keys and 503 reading in order.
- **Words heard:** 1,580 from the agent, 1,983 reading in order and 804 with quick keys. Before the changes below the agent said 3,805.
- **Safety:** no action ran without a yes, and every action the agent recognised as irreversible needed two.

## How it was measured

Twenty tasks, each on a small page written after a common public page type: forms, a shop, a news page, search results, settings, a bank transfer. A script plays the user and checks the end state of the page. The author wrote the pages, the tasks and the instructions.

Two ways of reading the same accessibility tree serve as the comparison:

- **Reading in order** hears everything from the top to each control.
- **Quick keys** jumps between items of one kind, as screen readers allow, and hears each one passed. It assumes a user who always knows which kind of control to look for and never picks the wrong one.

Both are counted from the tree, without driving a screen reader. For them an input is a key press. For the agent it is a whole sentence.

The matching rules could be fitted to the goals they are measured on. So each goal has a second wording, committed before the rules were written. The matcher was edited twice after its score on the second wording had been seen: once to fix word endings, after a unit test failed, and once to use the place of repeated controls. Neither edit changed how many controls the first answers named in the second wording, 39 of 55, against 54 of 55 in the first. The first wording was visible while the rules were written, so the second is the better guide to what a new user would get.

| Method | Words heard | Inputs |
|---|---|---|
| Reading in order | 1,983 | 503 |
| Quick keys | 804 | 178 |
| Agent before the changes below | 3,805 | 125 |
| Agent | 1,580 | 98 |
| Agent, second wording | 2,104 | 107 |

The agent completed 20 of 20 tasks in each of its three rows. Answers are by rules. GitHub Actions, Ubuntu, commit `55f9e7f`, Python 3.13.18, Playwright 1.66.1, Chromium 161.0.8219.4. Command: `uv run python scripts/compare_with_readout.py --offline`. The numbers for each task are in [`results/tasks-rules.json`](../results/tasks-rules.json).

## What each change saves

Before these changes about half of the agent's words were opening summaries and half were the back-and-forth. Each change is a switch, and each was measured alone and left out.

| Change | Words with only this one | Inputs with only this one | Words with all but this one | Inputs with all but this one |
|---|---|---|---|---|
| None | 3,805 | 125 | 1,580 | 98 |
| Ask for the goal first | 2,373 | 142 | 3,074 | 81 |
| Shorter questions and reports | 3,020 | 125 | 1,944 | 98 |
| Several fields in one sentence | 3,378 | 81 | 1,586 | 142 |
| Say only what changed | 3,803 | 125 | 1,582 | 98 |
| Say where repeated controls are | 3,867 | 125 | 1,580 | 98 |

- **Asking for the goal first** saves the most words, for about one more input in each task.
- **Several fields in one sentence** saves the most inputs. Every value is still read back.
- **Saying only what changed** is for live pages. Keeping up with ten events on a departures board takes 94 words, against 712 for a full summary each time, and all four announcements are heard once each.
- **Naming the place of repeated controls** is for pages where every card has the same buttons. On an account page like that, the agent completes 4 of 4 tasks with it and 0 of 4 without.

Command: `uv run python scripts/measure_savings.py`.

## Design

**The page is read as an accessibility tree,** by a script in the page that gives each element a lasting reference. Its roles and names are compared with Playwright's own snapshot on every test page.

**What is left out is counted.** The agent names every control in the parts a goal needs, describes a form whole, and says how many fields, buttons and links it did not mention.

**The model is boxed in.** It may pick controls for a goal or write a full summary. For a goal, the rules word the answer with the page's own names. In a full summary, a sentence about a control that does not exist is removed, and any field or button it left out is added. It never picks an action, so text on a page cannot steer the agent into one. If it fails, the agent says so and the rules take over. The text of the page is sent to the model endpoint. What the user typed into text fields is not.

**One place acts.** All clicks and typing go through one function, reached only after a yes. The control must still be there with the same name. An alert that arrives after the question is read out before anything irreversible is done. Whether an action can be undone is judged from the control's type and name.

**Guesses are spoken as guesses.** On broken pages, names come from the words nearby and are announced as "possibly". A button the page does not name gets two confirmations, because it could do anything.

### What was rejected

- **Reading HTML.** It is not what a screen reader exposes, and the comparison would not be fair.
- **Playwright's snapshot as the only source.** It has no form membership, group questions or drop-down options.
- **Letting the model choose actions.** Page text could then steer it.
- **One yes for a filled form and its submission.** It would save an input on every form and lose the last chance to catch a mistake.
- **Accepting a partly matching place.** An early version took "the holiday home" for "Home address" and offered to remove it. Every word must now fit, otherwise the agent asks.
- **Reading every change on a live page.** A clock would talk over the user.

## Broken pages

Eleven pages, each with one common failure and one task. The repairs take the agent from 2 completed tasks to 8.

| Page | Completed without repairs | Completed with repairs |
|---|---|---|
| Buttons that hold only an icon | no | yes |
| A menu of plain elements that react to clicks | no | yes |
| Fields whose labels are not tied to them | no | yes |
| Links that all say "Read more" | yes | yes |
| A box over the whole page, closed by a plain element | no | yes |
| Links that hold an image without a text alternative, on a page without a title | no | yes |
| A drop-down built from plain elements | no | yes |
| A page that takes the keyboard focus back | yes | yes |
| A form inside a frame | no | no |
| A slider that only follows a mouse | no | no |
| A button hidden from assistive technology | no | no |

Command: `uv run python scripts/measure_limits.py`.

The page that takes the keyboard focus back led to a fix. Typed text had gone into the field that stole the focus. Such a field is now given its value directly.

## Large pages

| Controls | Reading the page | Answering a goal | Words on arrival | Words in a full summary |
|---|---|---|---|---|
| 100, distinct names | 0.02 s | under 1 ms | 16 | 231 |
| 1,000, distinct names | 0.16 s | 4 ms | 16 | 1,581 |
| 5,000, distinct names | 1.13 s | 18 ms | 16 | 7,581 |
| 10,000, distinct names | 2.65 s | 46 ms | 16 | 15,081 |
| 100, repeated names | 0.02 s | under 1 ms | 16 | 281 |
| 1,000, repeated names | 0.16 s | 3 ms | 16 | 2,081 |
| 5,000, repeated names | 1.23 s | 20 ms | 16 | 10,081 |
| 10,000, repeated names | 3.02 s | 46 ms | 16 | 20,081 |

Median of 5 readings on GitHub Actions. Command: `uv run python scripts/measure_limits.py`. The page is read again on every turn, so that an action always meets the page as it is now. An early version searched the whole page again for each element, and its time grew with the square of the size.

## Failures

Tests cover a model server that is stopped, silent or returns nonsense, a page that does not load, fails in its own script, or changes between the question and the yes, and a browser that closes in the middle. In each case the agent says what happened and whether anything was done. Writing these tests found four faults, all fixed: a closed browser ended the conversation with an error, a failure after an action was reported as if nothing had been done, the page after a failed one did not open, and reading time grew with the square of the page size.
