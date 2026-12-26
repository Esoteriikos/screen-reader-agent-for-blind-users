# Can web tasks be done by conversation, with a yes before every action?

This is a research tool. It is not a certified assistive product, and it has not been evaluated with blind users. The numbers below count words and inputs for a user who knows every instruction in advance. They say nothing about how the agent feels to use. [`study-protocol.md`](study-protocol.md) describes the study that would answer that. It has not been run.

## Question

A screen reader gives a blind person everything on a page, one item at a time. An agent could say only what matters and do the clicking. Two things can go wrong. It can leave out the control the person needs, and it can do something the person did not want. So the question is whether an agent can get someone through real web tasks with less listening and fewer inputs, without leaving anything out silently and without acting unasked.

## Short answer

- **Inputs: yes, in total.** 98 against 178 for a practised user of quick keys, and 503 for reading in order.
- **Listening: no, not against a practised user.** The agent says 1,580 words. Quick keys need 804. Reading in order needs 1,983, which the agent beats in one wording of the goals and not in the other.
- **Safety: yes, for what was tested.** No action ran without a yes, and none that looked irreversible ran without two.

## How it was measured

Twenty tasks, each on a small page written after a common public page type: forms, a shop, a news page, search results, settings, a bank transfer. A script plays the user and checks the end state of the page. The author wrote the pages, the tasks and the instructions, so they can only show what the author thought of.

Two ways of reading the same accessibility tree serve as the comparison:

- **Reading in order** hears everything from the top to each control.
- **Quick keys** jumps between items of one kind, as screen readers allow, and hears each one passed. It assumes a user who always knows which kind of control to look for and never picks the wrong one. This is the harder comparison.

They are counted, not spoken. No real screen reader was driven. For them an input is a key press. For the agent it is a whole sentence, which takes longer to give, so fewer inputs does not mean less time.

The matching rules could be fitted to the goals they are measured on. So each goal has a second wording, committed before the rules were written. The matcher was edited twice after its score on the second wording had been seen: once to fix word endings, after a unit test failed, and once to use the place of repeated controls. Neither edit changed how many controls the first answers named in the second wording, 39 of 55, against 54 of 55 in the first. The first wording was visible while the rules were written, so the second is the better guide to what a new user would get.

| Method | Words heard | Inputs | Tasks completed |
|---|---|---|---|
| Reading in order | 1,983 | 503 | counted only |
| Quick keys | 804 | 178 | counted only |
| Agent before the changes below | 3,805 | 125 | 20 of 20 |
| Agent | 1,580 | 98 | 20 of 20 |
| Agent, second wording | 2,104 | 107 | 20 of 20 |

GitHub Actions, Ubuntu, commit `55f9e7f`, Python 3.13.18, Playwright 1.66.1, Chromium 161.0.8219.4. Command: `uv run python scripts/compare_with_readout.py --offline`. Answers are by rules. The rows with a served model are open.

## Where it loses

- **It says more than quick keys on 17 of 20 tasks,** and 2.0 times as many words in total. It says less on 3, where the control is far down a long page.
- **Against reading in order it is even:** fewer words on 10 tasks and more on 10. In the second wording the total is 2,104 against 1,983, so the agent says more.
- **It needs more inputs than quick keys on 4 tasks,** changing a setting, deleting an account, deleting a file and unsubscribing. These are short pages with one or two controls to use, where asking for the goal and confirming cost more than they save. It needs fewer on 11.
- **The rules do not understand meaning.** They match words. "I don't want the coat" does not find the rain jacket. In the second wording some answers found nothing, and the user had to hear the full summary instead. After that, 3 of the 55 controls still had to be found by asking for a list, against 1 in the first wording. A served model should help here, and that is not measured yet.

## What each change saves

Before these changes the agent said 3,805 words, nearly twice as many as reading in order. About half were opening summaries and half were the back-and-forth. Each change is a switch, and each was measured alone and left out.

| Change | Words with only this one | Inputs with only this one | Words with all but this one | Inputs with all but this one |
|---|---|---|---|---|
| None | 3,805 | 125 | 1,580 | 98 |
| Ask for the goal first | 2,373 | 142 | 3,074 | 81 |
| Shorter questions and reports | 3,020 | 125 | 1,944 | 98 |
| Several fields in one sentence | 3,378 | 81 | 1,586 | 142 |
| Say only what changed | 3,803 | 125 | 1,582 | 98 |
| Say where repeated controls are | 3,867 | 125 | 1,580 | 98 |

- **Asking for the goal first** saves the most words and costs about one input for each task.
- **Several fields in one sentence** saves the most inputs. Once turns are short, it saves almost no words, because every value is still read back.
- **Saying only what changed** makes almost no difference on these 20 tasks, because their pages hardly change by themselves. It matters on a live page: keeping up with ten events on a departures board takes 94 words, against 712 for a full summary each time. Both ways gave all four announcements. The full summaries repeated them.
- **Naming the place of repeated controls** saves nothing on these tasks and adds words to full summaries. On an account page where every card has the same buttons it is the difference between 0 and 4 of 4 tasks completed.

Command: `uv run python scripts/measure_savings.py`.

## Design

**The page is read as an accessibility tree,** by a script in the page that gives each element a lasting reference. Its roles and names are compared with Playwright's own snapshot on every test page. The name computation is a reduced one.

**What is left out is counted.** A short answer will sooner or later drop something. The agent names every control in the parts a goal needs, describes a form whole, and says how many fields, buttons and links it did not mention.

**The model is boxed in.** It may pick controls for a goal or write a full summary. For a goal, the rules word the answer with the page's own names. In a full summary, a sentence about a control that does not exist is removed, and any field or button it left out is added. It never picks an action, so text on a page cannot steer the agent into one. If it fails, the agent says so and the rules take over.

**One place acts.** All clicks and typing go through one function, reached only after a yes. The control must still be there with the same name. An alert that arrives after the question is read out before anything irreversible is done.

**Guesses are spoken as guesses.** On broken pages, names come from the words nearby and are announced as "possibly". A button the page does not name gets two confirmations, because it could do anything.

### What was rejected

- **Reading HTML.** It is not what a screen reader exposes, and the comparison would not be fair.
- **Playwright's snapshot as the only source.** It has no form membership, group questions or drop-down options.
- **Letting the model choose actions.** Page text could then steer it.
- **One yes for a filled form and its submission.** It would save an input on every form and lose the last chance to catch a mistake.
- **Accepting a partly matching place.** An early version took "the holiday home" for "Home address" and offered to remove it. Every word must now fit, otherwise the agent asks.
- **Reading every change on a live page.** A clock would talk over the user.

## Broken pages

Eleven pages, each with one common failure and one task. With repairs off the agent completes 2. With repairs on it completes 8.

| Works with repairs | Out of reach |
|---|---|
| Buttons that hold only an icon | A form inside a frame |
| A menu of plain elements that react to clicks | A slider that only follows a mouse |
| Fields whose labels are not tied to them | A button hidden from assistive technology |
| Links that all say "Read more" |  |
| A box over the whole page, closed by a plain element |  |
| Links that hold an image without a text alternative, on a page without a title |  |
| A drop-down built from plain elements |  |
| A page that takes the keyboard focus back |  |

The agent does not look inside frames, cannot drag, and does not use what a page hides from assistive technology. It announces a frame as a part it cannot read. The other two are not announced, so the user is not told that something is missing.

The page that takes the keyboard focus back found a real fault. Typed text went into the field that stole the focus. The agent noticed and said so, but it should not have happened. Such a field is now given its value directly.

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

Median of 5 readings on GitHub Actions. Command: `uv run python scripts/measure_limits.py`. The page is read again on every turn, so on a page of 10,000 controls each turn waits about 3.0 seconds. An early version searched the whole page again for each element, so its time grew with the square of the size.

A page of 10,000 controls is about 760,000 characters as text. That is more than the example model can take in, so on such a page the rules would answer.

## Failures

Tests cover a model server that is stopped, silent or returns nonsense, a page that does not load, fails in its own script, or changes between the question and the yes, and a browser that closes in the middle. In each case the agent says what happened and whether anything was done. Writing these tests found four faults, all fixed: a closed browser ended the conversation with an error, a failure after an action was reported as if nothing had been done, the page after a failed one did not open, and reading time grew with the square of the page size.

## Limits

- The task pages are small and most are well labelled. Real pages are larger, slower and messier.
- Instructions follow a few patterns, such as "click X" and "type X into Y", in English, with words from the control's name.
- Whether an action can be undone is judged from the control's type and name. A button called "Finish" outside a form gets one confirmation, not two.
- Frames and shadow DOM are not read.
- News from a live page is given on the user's next turn. The agent does not interrupt.
- Speech cannot be interrupted while the agent is talking.
- The text of the page goes to the model endpoint. What the user typed into text fields does not.

## Still open

Two sets of runs need a GPU, and [`gpu-runbook.md`](gpu-runbook.md) has the commands:

- the 20 tasks with a served model, which would show whether it handles the second wordings better than the rules;
- the same tasks spoken and heard, which would turn words into seconds and show how often an instruction is misheard.

Until then, the parts that call the real models have only been tested with stand-ins.
