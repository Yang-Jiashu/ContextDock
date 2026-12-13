# Ask a second agent to review the first answer

[中文](relay.zh-CN.md) · [Desktop setup](desktop.md) · [Phone pairing](personal.md)

Suppose you just fixed a crash on the login screen. One agent can draft the regression tests, then another can look for missing cases. Choose both agents in Today and approve the handoff once. Dori passes your question and the first reply to the reviewer. Both answers appear in one new conversation.

## Start a relay

1. Connect two workers with different names. Select two configured assistants in the [desktop window](desktop.md) or run `contextdock --lang en personal --open --worker codex --worker claude`. This example requires both CLIs to be installed and signed in. [Ollama](ollama.md) and [external adapters](stdio.md) also work.
2. Open Today in the web app on your computer or a paired phone with editing access. **Relay** appears next to Agent activity when at least two workers are online. Choose who answers and who reviews. Select **Try an example** or enter your own request.
3. To give both agents a project rule or preference, open **Share memories with both agents** and check the entries they should receive. This list starts empty even if your regular chat has attachments. Skip this step to send no saved memories.
4. Click **Review both steps**. Check the recipients, question, selected memories and review instruction. Authorize sharing the upcoming answer and click **Start relay** within five minutes. Previewing alone does not start work.
5. Follow progress in Today or the new conversation. You can select **Cancel review** as soon as the first request is submitted. The server waits ten seconds after detecting the first reply before submitting the review. Network and refresh delays can reduce the time you see. Check that the server confirms cancellation.

Try this request.

> List 3 regression tests for a login crash fix, including steps and expected results.

The agents will draft and review a test plan. Running those tests still requires a suitable test environment.

## What your approval covers

- **Two dispatches at most.** The first agent receives your text. The reviewer receives the fixed review instruction, your question and the first reply. Both receive the same explicitly selected memories. Dori leaves out other chats, goals and local tool grants. Both calls may cost money and answers may contain mistakes. Only use trusted adapters, which run with your desktop account's permissions.
- **Memory checks.** Select up to 20 active entries. The preview reserves room for the original question and up to 1,000 characters of reply within the 4,000-character handoff. If it does not fit, shorten the question or select fewer memories. If a selected memory changes, expires, is archived or is forgotten before the next dispatch, that dispatch stops. Previously submitted copies remain in the journal and may have reached a provider.
- **Visibility.** The initiating device can track and cancel its relay. Submitted requests cannot be recalled. The conversation and replies enter the local journal and are visible on other paired devices. With `--project`, people sharing that project may also see them.
- **Limits.** Authorization lasts up to 30 minutes from confirmation and ends with the service session if sooner. Each worker has at most two minutes to claim its task. Each device session supports 32 relays including finished and cancelled ones. With [phone notifications](personal.md) enabled, either task can trigger a completion alert.
- **No automatic retries.** An intervening message, changed or offline worker, expired task, suspected credential or failed verification stops a pending handoff. Check the conversation before deciding whether to continue manually.
- **Closing a tab or losing connectivity leaves the computer running.** Disconnecting the paired device, revoking it on the computer, stopping the service or restarting it clears pending review authorization. Work a worker already claimed may still finish.
