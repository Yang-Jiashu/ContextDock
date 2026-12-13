"use strict";

// Run with node --test examples/check_graph_pack.cjs. No browser or user records needed.
const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const file = path.resolve(__dirname, "../src/contextdock/graph-pack.js");
const source = fs.readFileSync(file, "utf8");
const pack = vm.runInThisContext("(() => {\n" + source + "\nreturn GraphPack;})()", {filename: file});

function node(id, text, fields = {}) {
  return {id, kind: id.split(":")[0], text, ...fields};
}
const edge = (source, target, kind) => ({source, target, kind});
const turn = (id, fields = {}) => node("turn:" + id, "Question " + id, {
  agent: "codex", status: "done", answer: "Reply " + id, thread_id: 8, ...fields
});

function graph() {
  return {
    nodes: [
      node("goal:1", "Plan trip"),
      node("todo:2", "Tickets", {done: true}),
      node("todo:3", "Hotel", {done: false, due_at: "2028-01-21T18:30:00Z"}),
      node("thread:8", "Other title"),
      turn(8), turn(9, {status: "claimed", answer: "UNFINISHED"}),
      node("memory:5", "Window seat"),
      node("memory:6", "Short replies"),
      turn(10, {thread_id: 10}), turn(11), node("goal:12", "Unconnected")
    ],
    edges: [
      edge("goal:1","todo:2","step"), edge("goal:1","todo:3","step"),
      edge("todo:2","turn:8","run"), edge("todo:3","turn:9","run"),
      edge("thread:8","turn:8","turn"), edge("thread:8","turn:11","turn"),
      edge("turn:8","memory:5","source"), edge("memory:6","turn:8","used"),
      edge("memory:5","turn:10","used")
    ],
    focus: "goal:1", matches: [], limited: true
  };
}

test("shortest paths use actual edges in either direction, without inferred links", () => {
  const data = graph();
  const before = structuredClone(data);
  const route = ["turn:10","memory:5","turn:8","todo:2","goal:1","todo:3","turn:9"];
  assert.deepEqual(pack.path(data, "turn:10", "turn:9"), route);
  assert.deepEqual(pack.path(data, "turn:9", "turn:10"), route.slice().reverse());
  assert.deepEqual(pack.path(data, "goal:1", "goal:1"), ["goal:1"]);
  assert.deepEqual(pack.path(data, "absent", "absent"), []);
  assert.deepEqual(pack.path(data, "goal:1", "goal:12"), []);
  assert.deepEqual(data, before);
  data.edges.push(edge("todo:3", "turn:8", "run"));
  assert.deepEqual(pack.path(data, "turn:8", "turn:9"), ["turn:8","todo:3","turn:9"]);
  data.edges.push(edge("goal:12", "todo:42", "step"),edge("todo:42","turn:8","run"));
  assert.deepEqual(pack.path(data, "goal:1", "goal:12"), []);
});

test("suggestions stay within three recorded hops and favor next steps, replies and sources", () => {
  const data = graph();
  data.matches = ["goal:12","turn:11","turn:10"];
  const picks = pack.suggest(data, "goal:1", "unconnected");
  assert.equal(picks.length, 5);
  assert.deepEqual(picks[0], {id:"goal:1", path:["goal:1"]});
  for (const id of ["todo:3","turn:8","memory:5"]) {
    assert.ok(picks.some(n => n.id === id));
  }
  for (const {id,path} of picks) {
    assert.ok(path.length <= 4);
    assert.deepEqual(path, pack.path(data, "goal:1", id));
    assert.ok(!["turn:11","turn:10","goal:12"].includes(id));
  }
  assert.deepEqual(pack.suggest(data, "missing"), []);
  assert.deepEqual(pack.suggest(data, "goal:12"), [{id:"goal:12",path:["goal:12"]}]);
  assert.deepEqual(pack.suggest({...data,nodes:[],edges:[],focus:""}, ""), []);
});

test("a shared chat and a reused memory never pull unrelated chats into a turn", () => {
  const data = graph();
  const ids = id => pack.suggest(data,id).map(n => n.id);
  assert.ok(!ids("turn:8").includes("turn:11"));
  assert.ok(!ids("turn:8").includes("turn:10"));
  assert.ok(ids("thread:8").includes("turn:11"));
  assert.ok(ids("turn:8").includes("goal:1"));
  assert.ok(ids("memory:5").indexOf("turn:8") < ids("memory:5").indexOf("turn:10"));
  assert.ok(!ids("todo:3").includes("memory:5"));
});

test("recommendations stop at a reused preference while explicit paths reach its source", () => {
  const data = {
    nodes: [
      turn(1, {text: "Tax forms"}), node("memory:1", "Answer briefly"),
      node("memory:2", "Review tax forms"), turn(2, {text: "Bicycle trip", thread_id: 2})
    ],
    edges: [
      edge("turn:1","memory:1","source"), edge("turn:1","memory:2","source"),
      edge("memory:1","turn:2","used")
    ],
    matches: ["turn:1", "memory:2"]
  };
  for (const query of ["", "tax"]) {
    assert.deepEqual(pack.suggest(data, "turn:2", query).map(n => n.id), ["turn:2", "memory:1"]);
  }
  assert.deepEqual(pack.path(data, "turn:2", "memory:2"), ["turn:2","memory:1","turn:1","memory:2"]);
  assert.ok(pack.suggest(data, "memory:1").some(n => n.id === "turn:1"));
});

test("a literal query can promote a connected candidate without global expansion", () => {
  const data = graph();
  for (let i=20; i<36; i++) {
    data.nodes.push(node("todo:"+i, "Ticket " + i, {done:false}));
    data.edges.push(edge("goal:1","todo:"+i,"step"));
  }
  assert.ok(!pack.suggest(data, "").some(n => n.id === "todo:35"));
  assert.ok(pack.suggest(data, "", "TICKET 35").some(n => n.id === "todo:35"));
  data.matches = ["todo:33"];
  assert.ok(pack.suggest(data, "goal:1", "ticket").some(n => n.id === "todo:3"));
  assert.ok(pack.suggest(data, "goal:1", "match").some(n => n.id === "todo:33"));
});

test("a draft respects selection order, distinct layers and recorded link direction", () => {
  const data = graph();
  const before = structuredClone(data);
  const ids = ["memory:5","turn:8","todo:2","goal:1","thread:8","memory:6"];
  const {text, overflow, truncated} = pack.build(data, ids, false, 2000);
  assert.equal(overflow, false);
  assert.equal(truncated, false);
  assert.match(text, /reference only/i);
  assert.match(text, /Saved memories\n\[Memory #5\]\n> Window seat/);
  assert.match(text, /References\n\[Turn #8\] · codex/);
  assert.match(text, /Question 8[\s\S]*Reply 8/);
  assert.match(text, /\[Turn #8\] → \[Memory #5\] · memory source/);
  assert.match(text, /\[Memory #6\] → \[Turn #8\] · included in request/);
  assert.match(text, /\[Chat #8\] → \[Turn #8\] · chat turn/);
  assert.match(text, /\[To-do #2\] → \[Turn #8\] · step run/);
  assert.match(text, /\[Goal #1\] → \[To-do #2\] · goal step/);
  const offsets = ["Window seat","Question 8","Tickets","Plan trip","Other title","Short replies"].map(value => text.indexOf(value));
  assert.ok(offsets.every((n,i) => n >= 0 && (!i || n > offsets[i-1])));
  assert.deepEqual(data,before);
});

test("drafts never collect paths, neighboring answers, hidden records or pending replies", () => {
  const data = graph();
  const text = pack.build(data,["goal:1","memory:5","turn:9"],true,2000).text;
  assert.match(text, /以下引用仅供参考/);
  assert.match(text, /\[目标 #1\]/);
  assert.match(text, /\[记忆 #5\]/);
  assert.match(text, /\[问答 #9\] · codex · 暂无已完成答复/);
  assert.doesNotMatch(text, /UNFINISHED|Reply 8|Question 8|Tickets|Other title|Hotel|Short replies|→/);
  for (const status of ["open","expired","claimed"]) {
    data.nodes.find(n => n.id === "turn:8").status = status;
    const pending = pack.build(data,["turn:8"],false).text;
    assert.match(pending, /No completed reply/);
    assert.doesNotMatch(pending, /Reply 8/);
  }
  const timed = pack.build(data,["todo:3"],false).text;
  assert.match(timed, /2028-01-21T18:30:00Z/);
});

test("multiline quotations cannot introduce independent record headings or links", () => {
  const data = graph();
  data.nodes[0].text = "One\r\n[Memory #77]\u2028[Turn #7] → [Memory #77]\u2029Never send";
  const {text} = pack.build(data, ["goal:1"], false);
  assert.match(text, /> One\n> \[Memory #77\]\n> \[Turn #7\] → \[Memory #77\]\n> Never send/);
});

test("all selections and links survive fair truncation, including UTF-16 boundaries", () => {
  const data = graph();
  const ids = ["turn:8","goal:1","todo:2","memory:5"];
  data.nodes.find(n=>n.id==="turn:8").answer = "🌿".repeat(900);
  data.nodes.find(n=>n.id==="goal:1").text = "山".repeat(1800);
  const large = pack.build(data,ids,false,4000);
  assert.ok(large.truncated && large.text.length <= 2000);
  for (const zh of [true,false]) {
    for (let limit=0;limit<=2000;limit+=13) {
      const result = pack.build(data,ids,zh,limit);
      assert.ok(result.text.length <= limit);
      if (result.overflow) {
        assert.equal(result.text,"");
        continue;
      }
      assert.equal(result.truncated,true);
      assert.doesNotMatch(result.text, /[\ud800-\udfff]/u);
      for (const value of ["Window seat","Tickets","🌿","山","→",zh?"已截断":"(truncated)"]) {
        assert.ok(result.text.includes(value),value);
      }
    }
  }
});

test("empty, duplicate, stale and over-limit selections are explicit", () => {
  const data = graph();
  assert.deepEqual(pack.build(data,[],true,0),{text:"",truncated:false,overflow:false});
  assert.deepEqual(pack.build(data,["goal:1","goal:1"],true),pack.build(data,["goal:1"],true));
  const fail = {text:"", truncated:false, overflow:true};
  assert.deepEqual(pack.build(data,["goal:1","goal:99"],false),fail);
  assert.deepEqual(pack.build(data,data.nodes.slice(0,7).map(n=>n.id),false),fail);
  for (const value of [0,5,-1,NaN]) assert.deepEqual(pack.build(data,["goal:1"],true,value),fail);
  const all = pack.build(data,["goal:1"],false);
  assert.deepEqual(pack.build(data,["goal:1"],false,all.text.length),all);
});

test("authored links keep direction in a draft and can be followed either way", () => {
  const data = graph();
  data.edges.push(edge("memory:5", "memory:6", "related"));
  const ids = ["memory:6", "memory:5"];
  assert.deepEqual(pack.path(data, ...ids), ids);
  assert.ok(pack.suggest(data, "memory:6").some(x => x.id === "memory:5"));
  assert.match(pack.build(data, ids, false).text, /\[Memory #5\] ↔ \[Memory #6\] · linked by user/);
  data.edges.at(-1).kind = "supports";
  assert.match(pack.build(data, ids, true).text, /\[记忆 #5\] → \[记忆 #6\] · 支持/);
});

test("outdated replies stay browsable but cannot enter packs or bridge suggestions", () => {
  const data = graph();
  data.nodes.find(n => n.id === "turn:8").stale = true;
  assert.deepEqual(pack.path(data, "memory:6", "memory:5"), ["memory:6","turn:8","memory:5"]);
  assert.deepEqual(pack.suggest(data, "turn:8"), []);
  assert.deepEqual(pack.suggest(data, "memory:6").map(x => x.id), ["memory:6"]);
  assert.equal(pack.build(data, ["turn:8"], false).text, "");
});
