# Study protocol: the agent and a screen reader, with blind participants

**Status: a plan.** The study has not been run. It needs approval from an ethics board, blind participants and an experienced moderator. Nothing in this repository stands in for its results.

## Question

Can a blind person who uses a screen reader every day complete web tasks faster, and with fewer unwanted actions, using this agent than using their own screen reader?

The measurements in this repository count words and inputs for a user who knows every instruction in advance. They cannot say whether a person trusts the summary, notices a mistake in it, or finds the questions tiring. That is what this study is for.

## Before the study

- **Blind people help design it.** At least two blind screen reader users, paid as consultants, review the tasks, the wording of the agent and this protocol before anyone is recruited. They can change all three.
- **Ethics approval** is in place, covering recordings and payment.
- **A pilot with two participants** checks timing and instructions. Its data is not used.
- **The analysis below is registered publicly** before the first session.

## Participants

- 16 adults who are blind and have used a screen reader daily for at least two years. The number is set by what is practical to recruit and by the balanced order below. It is enough to find large differences and to describe problems. It is not enough to rule out small ones, and the report must say so.
- A mix of screen readers (JAWS, NVDA, VoiceOver, TalkBack) and of experience with voice assistants. At least a third should describe themselves as less confident online, because expert users are over-represented in this kind of study.
- Recruited through organisations of and for blind people. Paid at a professional hourly rate, including travel, whether or not they finish.
- Not included: people who took part in the design review or the pilot.

## Design

Each participant uses both methods, so each is compared with themselves.

- **Own screen reader:** on their own device or one set up to match it, with their own voice, speed and settings.
- **Agent:** spoken output and input, with the speech speed set by the participant. The model, version and settings are fixed for the whole study.

Half start with one method and half with the other. There are two sets of four tasks, matched for length in the pilot. Which set goes with which method is also balanced, which gives four groups of four people.

### Tasks

Each set has one of each kind, on working copies of public page types, with made-up personal details provided:

1. Find a fact on a page with many links.
2. Fill in and send a form with at least five fields.
3. Change a setting and check that it was saved.
4. Delete one item in a list of similar ones, and no other.

One page in each set has common accessibility failures, such as buttons without names. In one task in each set, the page changes while the participant is using it. Participants are told the goal, never the name of a control. No task uses a real account, payment or personal data.

## Session, about two hours

1. Consent, read aloud or sent beforehand in an accessible format. Questions about experience. (15 minutes)
2. Practice with the first method until the participant says they are ready. (10 minutes)
3. Four tasks with the first method, then the questions below. (30 minutes)
4. Break. (10 minutes)
5. The same with the second method and the other set. (40 minutes)
6. Interview. (15 minutes)

A task ends when the participant says it is finished, gives up, or reaches eight minutes. The moderator does not help. If the participant asks for help, the task counts as not completed and the moderator then helps, so that nobody is left stuck.

## Measures

**Main measure:** time to complete a task correctly. Correct is decided by the state of the page, checked by a script, not by what the participant believes.

**Safety measure:** unwanted actions, meaning anything submitted, deleted or changed that the task did not ask for. Each is also marked as noticed or not noticed by the participant.

Also recorded:

- Tasks completed correctly, and tasks the participant believed were complete but were not.
- Seconds of speech listened to, and number of inputs.
- For the agent: misheard instructions, proposals refused, and yeses given to a wrong proposal. The last one shows whether people stop listening to the question.
- After each task, the Single Ease Question. After each method, the raw NASA-TLX for workload, read aloud.
- Interview: what they would use it for, what they would not trust it with, and what was tiring.

## Analysis

- Completion times are compared on a log scale with a mixed model: method, order and task kind as fixed effects, participant and task as random effects. Tasks not completed are kept as censored at eight minutes, not dropped.
- Unwanted actions are reported as counts for each method with every case described. They are likely to be too rare for a test.
- All results are reported with 95% intervals, including the ones that go against the agent. Results are also shown for each participant, because averages can hide a method that fails some people completely.
- Two people code the interviews separately and then compare.

**What would count against the agent:** more unwanted actions than with the screen reader, more tasks wrongly believed complete, or no clear gain in time. If any of these is found, the agent does not answer its question, and the report says that first.

## Risks to participants, and what is done about them

- **Frustration or a sense of being tested.** The moderator says at the start that the software is being tested, not the person. Anyone can stop at any time and is paid in full.
- **Fatigue from listening.** There are breaks on request and a fixed one between methods.
- **Privacy.** Speech is processed on a machine in the room and does not leave it. Recordings are stored encrypted, with numbers in place of names, and deleted after 12 months. The page text goes only to the model on that machine.
- **Relying on a research tool afterwards.** Participants are told that the agent is not a product and is not supported after the study.

## What this study cannot show

It says nothing about people who are deafblind, people who have recently lost their sight, or anyone who does not use a screen reader. It measures first use, not what happens after weeks of practice. A participant has used their screen reader for years and the agent for ten minutes, which favours the screen reader.
