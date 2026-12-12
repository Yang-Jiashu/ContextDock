// node examples/context_client.mjs [path/to/contextdock]
// Two independent clients. Only the built-in Node modules and the local CLI are used.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createInterface } from "node:readline";

const [executable = "contextdock", ...prefix] = process.argv.slice(2);
const project = await mkdtemp(join(tmpdir(), "contextdock-"));
const clients = [];

async function connect(agent) {
  const child = spawn(executable, [
    ...prefix, "--project", project, "--home", join(project, "data"),
    "--agent", agent, "context", "stdio"
  ], {stdio: ["pipe", "pipe", "inherit"]});
  await once(child, "spawn");
  const exited = once(child, "close");
  clients.push(() => {
    child.stdin.end();
    return exited;
  });
  const lines = createInterface({input: child.stdout})[Symbol.asyncIterator]();
  let id = 0;
  // Read one reply before sending the next request to this client.
  return async (op, params = {}) => {
    child.stdin.write(JSON.stringify({...params, v: 1, id: ++id, op}) + "\n");
    const {value, done} = await lines.next();
    if (done) throw new Error("ContextDock closed the stream");
    const reply = JSON.parse(value);
    assert.equal(reply.v, 1);
    assert.equal(reply.id, id);
    if (!reply.ok) throw new Error(reply.error.message);
    return reply.result;
  };
}

try {
  const writer = await connect("editor");
  const reviewer = await connect("qa");
  const {next_after} = await writer("snapshot");
  const {task} = await writer("publish", {
    body: "Empty search returns zero results.", files: ["search.py"],
    to_agent: "qa", task_title: "Check empty query", request_id: "search-1"
  });
  const {note} = await reviewer("get", {record_type: "task", record_id: task.id});
  assert.equal(note.agent, "editor");
  const claim = await reviewer("claim", {task_id: task.id, revision: task.revision});
  await reviewer("finish", {
    task_id: task.id, revision: claim.task.revision, summary: "Demo review complete"
  });
  let after = next_after;
  while (true) {
    const page = await writer("pull", {after, limit: 2});
    for (const item of page.notes) console.log(item.id, item.agent, item.body);
    after = page.next_after;
    if (!page.has_more) break;
  }
  const result = await writer("get", {record_type: "task", record_id: task.id});
  assert.equal(result.task.status, "done");
  assert.equal(result.task.owner, "qa");
} finally {
  await Promise.all(clients.map(close => close()));
  await rm(project, {recursive: true, force: true});
}
