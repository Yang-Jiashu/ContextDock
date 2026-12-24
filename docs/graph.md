# Trace a memory back to a reply

[中文说明](graph.zh-CN.md) · [Set up the personal assistant](personal.md) · [Work through a goal](goals.md)

You saved “Take the 18:09 train.” Which reply prompted it? Did you attach the time when you asked another assistant to check your plans? **Graph** lets you answer both questions from the records on your computer. Browsing, finding paths and preparing excerpts work without a model.

Connected sources can produce [inferred links](semantics.md). Inspect both quotes in the graph and dismiss mistakes. Local model review for differently worded evidence is opt-in.

## Find the right records

1. Open the personal web app on your computer or paired phone. To start locally, run `contextdock personal --open`. Select **Graph** at the top. Opening it from an existing chat starts with that chat.
2. Select a goal such as “Catch Yan’s debut”. The canvas shows up to 16 connected records around the focus. Select a record to read its details and **Direct links**. A chat groups turns. Each turn contains a question and, when available, its reply.
3. Choose **List** to see **all records in the current batch**, including separate groups. Search for a time such as “18:09” to look beyond that batch. Search checks titles, questions, answers and saved memories in this workspace. The list labels direct matches. Choose **Recent records** to clear the search.
4. Select a starting record, choose **Find path**, then select a destination on the canvas or in the list. The search follows links in either direction to find a shortest path in the current batch. Each arrow keeps the direction recorded at the time. A path alone cannot establish cause or prove that a reply was correct.

Drag the background to pan or a record to reposition it. Use the mouse wheel, pinch with two fingers or use the **+** and **−** controls to zoom. **Fit graph** resets the layout without fetching more records. With a keyboard, use **Tab** to focus a record and **Enter** or **Space** to open its details.

![The train time saved from a Codex reply was attached to a request for Claude.](readme/graph-en.png)

[See the same example on a phone](readme/graph-en-compact.png)

## Read the arrows

| Arrow | What the record tells you |
| --- | --- |
| Goal → To-do | The to-do is a step in this goal. |
| To-do → Turn | Someone sent a request linked to this step. Read the status to check whether it finished. |
| Chat → Turn | This question belongs to this chat. |
| Turn → Memory | Someone saved a memory from a completed reply and kept the source link. The saved wording may have been edited. |
| Memory → Turn (dashed) | This exact memory revision was attached when the request was dispatched. The model may or may not have used it. |
| Memory ↔ Memory (dotted) | You marked two memories as **Related**. |
| Memory → Memory | You marked the first memory as evidence that **Supports** the second. |

The screenshots use sample records and simulated replies. Start at **Memory #1**. Follow the source arrow backwards to the Codex reply in **Turn #1**. Follow the dashed arrow forwards to the request sent to Claude in **Turn #2**.

To create these links yourself, choose **Remember** on a reply, keep **Link original conversation** checked, then explicitly select the memory when sending a follow-up. Earlier requests without recorded attachments cannot be reconstructed from matching words.

## Link two saved memories

Select “The rack holds 5 kg.” Choose **Link another memory** → **This memory supports**. Select “Pack only one lens” and choose **Save link**. Open the other end from **Direct links** to see where the arrow comes from. Use **Related to** for a connection without a direction. To change it, choose **Unlink** (×) beside the connection and save a new one. Removing a link keeps both memories.

A link records your judgment. When a question matches a memory, its direct neighbors may also appear in local suggestions. Review what to share before sending. Each link belongs to the two revisions you checked. After editing or restoring either memory, review both and link them again if the relationship still holds.

Archived, expired and outdated memories stay out of the graph. Replies that depended on an outdated revision remain available for historical review. The graph excludes these replies from suggestions and draft excerpts, and the revised memory has no attachment arrow to those old requests.

## Bring selected context into a draft

1. Start a question such as “What am I missing if it rains?” in **Today** or the chat you want to continue. Open **Graph** there. Opening Graph from a page without a message box targets the **Today** draft.
2. Choose **Select record** on individual records or use **Add related**. Each suggestion adds up to **five** records, including the focus. It favors unfinished steps, completed replies and linked memories within three links. **Add entire path** is available when the entire path fits the **six-record** selection limit. Finding a path alone adds nothing. Remove any unwanted entries under **Selected**.
3. Choose **Review and add to draft**. The app checks the selected sources on the computer and loads the direct links between them. Check the source IDs, questions, completed replies and any truncation markers. Edit the text to remove irrelevant or sensitive details.
4. Choose **Add to draft**. The app checks the sources and links again, then adds your excerpts to the end of the draft. If a source or link changed, reopen Graph and select again. If your draft changed, review the excerpts again.
5. Check the combined draft. To call a model, use the normal **Review** action (↑ on a small screen), check the recipient and full outgoing content, then confirm. The call may incur charges.

**Excerpts become ordinary text.** Appending does not send anything, attach a memory or create a graph link. Later edits to the source will not update the copy in the draft. The draft stays in this browser tab and is lost on reload or disconnect. A confirmed message in a shared project may be visible to project members.

## If something is missing

- **No route appears.** A **Partial** label means that some records or links were left out. A batch holds at most 80 records and 160 links. Expansion follows up to four links from a starting record. Search accepts up to 200 characters and returns up to 12 direct matches plus nearby records. A size limit can reduce the batch further. Try a more specific phrase or select a related record and choose **Reload around this record**.
- **A goal disappeared.** Archiving a goal hides its step links and linked runs from this view. The remaining to-dos and past chats can still appear separately.
- **The draft is full.** The question and excerpts share the 2,000-character input limit. Shorten the existing draft or select fewer sources. Check the preview for shortened passages.

## Inspect a project task

In the project directory, run `contextdock board` and open the local address it prints. Choose **EN** if needed, then **Graph**. Select a task under **Focus task**. Select a node to inspect the creator, handoff, recipient, owner or file paths. **Tasks sharing files** lets you move to another visible task that references the same path.

This read-only view uses only the records loaded by the board that match your filters. Reset the filters if a task or handoff seems missing. A shared path alone does not establish a conflict. The board does not offer the personal draft workflow. [Try a handoff](projects.md) with `contextdock demo --board` and open **Graph** in the temporary dashboard.

## Design references

[Doc-thinker’s overview](https://github.com/Yang-Jiashu/Doc-thinker/blob/4cf66d69c93b3fe910c5983ad2d8c73734e3a1b3/README.zh-CN.md) describes separate research and knowledge graph views. Its [research retrieval code](https://github.com/Yang-Jiashu/Doc-thinker/blob/4cf66d69c93b3fe910c5983ad2d8c73734e3a1b3/docthinker/server/research_graph_retrieval.py) expands a bounded set of source passages using shared entities. Its [mobile navigation code](https://github.com/Yang-Jiashu/Doc-thinker/blob/4cf66d69c93b3fe910c5983ad2d8c73734e3a1b3/clients/mobile/src/services/graph-navigation.js) searches paths in the loaded graph.

ContextDock draws on the ideas of limiting each lookup, preserving source references and separating navigation from sending. The graph reads relationships stored in the local SQLite workspace. Sync can add [inferred links](semantics.md) with evidence. Browsing the graph does not run inference or require a Doc-thinker service. No comparative performance or answer-quality benchmark was run.
