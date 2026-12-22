# How the ContextDock 3.0.0 personal assistant works

[中文说明](personal-agent.zh-CN.md) · [Desktop setup](desktop.md) · [Agent relay](relay.md) · [Encrypted space](vault.md)

[Track an expected result](attention.md) · [Keep and correct long-term memories](memory.md) · [Review DocThinker imports](docthinker.md) · [Share project decisions with agents](project-memory.md)

**New in 3.0**　[Find changes worth reviewing](stream-mind.md) in connected records. See how the assistant handles conflicting criteria, missed updates, longer trends and feedback.

## Plan a Saturday museum trip

Start a checklist on your computer. On the way out, use a paired phone with full access to check what is still open, find last week's budget discussion and ask a second agent to review the route. You can see what you decided, what remains and which steps already have replies.

A personal agent works toward a goal you delegate, uses context and tools within your approval and returns results you can check. ContextDock handles reminders, scheduled requests and handoffs with explicit rules. When you authorize [local tools](agent-tools.md), a model can choose whether to calculate, try a different tool, ask you for missing information or answer.

<p>
  <img src="goal-today-zh.png" width="245" alt="Today showing the next step in Chinese">
  <img src="goal-phone-zh.png" width="245" alt="Goal progress on a phone">
  <img src="goal-results-zh.png" width="245" alt="Two replies recorded for one step">
</p>

These Chinese-language examples use sample data and simulated workers. No tickets were checked or booked.

## Check a missing confirmation

Link a [watch](attention.md) to the ticket step and set Friday evening as the check time. If the step remains open, Dori can prompt you to verify the booking. An agent’s route suggestion does not prove you have tickets. Check the confirmation yourself, then tick the step to clear the cue. Dori relies on records you provide and has no automatic access to your email.

## Decide when to share the first answer

For an automatic second opinion, open [Relay](relay.md) in Today. Ask one agent to suggest a route and another to check the connections and the trip home. Review the recipients, question and review instruction. Once approved, the first agent receives your question. The service waits ten seconds after detecting its reply before forwarding both to the reviewer. You can cancel review before dispatch. The two answers appear in a new conversation. A relay shares only memories selected in its own preview with both recipients. It grants no local tool permissions.

To inspect the answer first or link it to a goal step, choose **Ask agent** on that step. Read the result, then select **Get a second review**. Remove private details such as your home address before choosing the recipient and confirming the next message.

## Use DocThinker memories in Dori

Review and import selected records from [DocThinker long-horizon storage or a research export](docthinker.md). The imported records remain available for local recall when DocThinker is closed. To read shared decisions in DocThinker, use the [project memory adapter](project-memory.md).

## What we borrowed from DocThinker

[DocThinker's workbench design](https://github.com/Yang-Jiashu/Doc-thinker/blob/4cf66d69c93b3fe910c5983ad2d8c73734e3a1b3/docs/WORKBENCH_PRODUCT_DESIGN.md) emphasizes checking sources, editing materials and verifying results. Dori uses these ideas in the web app.

- **Continue a task.** Select recent replies, check the excerpts and add them to a draft. When you choose a goal, suggestions stay with its steps. Excerpts longer than 600 characters are marked as shortened.
- **Keep the source of a memory.** Edit an answer into a preference. If you retain its source link, you can return to the question, reply and agent. Selecting the memory later shares its text and keeps the source link for your reference.
- **Follow the [context graph](graph.md).** Trace a memory to a reply or find later requests that explicitly included it. Find a path in the current records or get up to five suggestions. Browsing, previewing and adding excerpts to a draft do not invoke a model.
- **Verify the result.** Answers stay with a goal step. Progress changes when you check the step off. Quoting a different goal's content leaves the original link intact.

Drafts belong to the browser tab. Full-access devices can pick up saved conversations, goals and memories from the same computer.

## Design references and integrations

The [OpenAI guide](https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf) and [Anthropic's discussion of agents and workflows](https://www.anthropic.com/engineering/building-effective-agents) informed the distinction between a fixed handoff and a model choosing tools. The [Agents SDK approval flow](https://github.com/openai/openai-agents-python/blob/main/docs/human_in_the_loop.md) informed how changed inputs require fresh approval. [OpenClaw](https://github.com/openclaw/openclaw), [Hermes Agent](https://github.com/NousResearch/hermes-agent) and [nanobot](https://github.com/HKUDS/nanobot) informed local memory, search and scheduled requests. None is required to run ContextDock.

Use [list import](bridges.md) to review DocThinker action items, pending LongHorizonOS steps, WorkplaceThinker questions or a Markdown checklist copied from OpenBridge. Inspect the proposed steps before saving. The importer reads the material you provide and leaves the source systems unchanged.

## What the owner controls

- **Phone access.** Keep the computer awake and connected. Read-only phones can follow recent conversations and receive completion alerts. Full access allows editing the whole space. [Revoke a device](devices.md) from the desktop. Network, OS and push service availability affect notifications.
- **Data on disk.** Ordinary personal spaces use a plaintext database. Use [encrypted export](backup.md) for a portable copy. For encrypted storage while running, use an [encrypted space](vault.md) and back it up with `backup --vault`. Copying your original space leaves the plaintext file in place.
- **What goes to a model.** Review the selected text and the recipient. Cloud models receive the material you approve, including a future answer if you authorize a relay. Keep private content out of shared projects. External adapters run with desktop user permissions. Check their access to files and networks before use.

[Get started](personal.md) · [Goals](goals.md) · [Local tools](agent-tools.md) · [Schedule a request](planner.md)
