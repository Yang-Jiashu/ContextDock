"""Check ContextDock against real local chat servers, using only synthetic data.

This is opt-in. A successful exit validates transport only. Review the original
answers using docs/live-eval.zh-CN.md before making any claim about accuracy.
"""

import argparse
import hashlib
import http.client
import json
import secrets
import time
from contextlib import ExitStack, closing, contextmanager
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import contextdock
from contextdock import (
    api_provider,
    assistant,
    attention,
    cli,
    conversations,
    goals,
    personal,
    providers,
    reminders,
    worker,
)
from contextdock.store import Store, clean


def check(value, message):
    if not value:
        raise AssertionError(message)


def check_record(value):
    # Validate without saving a stripped or normalized copy. The report must
    # retain every character of a final answer, or fail without recording it.
    text = json.dumps(value, ensure_ascii=False)
    clean(text, "evaluation data", len(text))
    if any(
        t in text.lower()
        for t in ("<think", "</think", "<analysis", "</analysis", "<|channel|>analysis")
    ):
        raise ValueError("Server returned inline reasoning")


def response_fields(obj):
    # Some servers return separate reasoning fields. Never copy these into
    # the report, even when generation ends early without a final answer.
    choice = obj["choices"][0]
    usage = obj.get("usage") or {}
    fields = {
        "model": obj.get("model"),
        "id": obj.get("id"),
        "usage": {
            key: usage[key]
            for key in ("prompt_tokens", "completion_tokens", "total_tokens")
            if type(usage.get(key)) is int
        },
        "finish_reason": choice.get("finish_reason"),
        "raw_answer": choice["message"].get("content"),
    }
    if any(v is not None and not isinstance(v, str) for k, v in fields.items() if k != "usage"):
        raise ValueError("Unexpected model response shape")
    check_record(fields)
    return fields


@contextmanager
def recorder(agent, port, model, records, timeout):
    """Relay the exact request and response bytes. Never invent or retry a completion."""

    class Relay(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path != "/v1/chat/completions" or self.headers.get("Authorization"):
                self.send_error(400)
                return
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            try:
                request = json.loads(raw)
                if set(request) != {"model", "messages", "stream"} or request["model"] != model:
                    raise ValueError("Unexpected request")
                check_record(request)
            except (TypeError, ValueError):
                self.send_error(400)
                return
            started = time.monotonic()
            entry = {
                "agent": agent,
                "request": request,
                "request_sha256": hashlib.sha256(raw).hexdigest(),
            }
            records.append(entry)
            try:
                with closing(
                    http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
                ) as conn:
                    conn.request("POST", self.path, raw, {"Content-Type": "application/json"})
                    response = conn.getresponse()
                    result = response.read()
                entry.update(
                    http_status=response.status,
                    response_sha256=hashlib.sha256(result).hexdigest(),
                    elapsed_seconds=round(time.monotonic() - started, 3),
                )
                if response.status == 200:
                    entry.update(response_fields(json.loads(result)))
            except (OSError, http.client.HTTPException, ValueError, LookupError, TypeError) as exc:
                entry["error"] = type(exc).__name__
                self.send_error(502)
                return
            self.send_response(response.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(result)))
            self.end_headers()
            self.wfile.write(result)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Relay) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1"
        finally:
            server.shutdown()
            thread.join()


def wait_for_task(store, task, alive, timeout):
    deadline = time.monotonic() + timeout + 15
    while time.monotonic() < deadline:
        item = store.get("task", task)["task"]
        if item["status"] == "done":
            return item
        check(alive(), "worker offline")
        blockers = [r["body"] for r in store.read()["notes"] if r["kind"] == "blocker"]
        if blockers:
            raise RuntimeError(blockers)
        time.sleep(0.15)
    raise TimeoutError("awaiting model")


class Evaluation:
    def __init__(self, args, output):
        self.timeout = args.timeout
        self.output = output
        self.records = []
        self.connections = {}
        self.report = {
            "run_id": secrets.token_hex(16),
            "app": contextdock.__version__,
            "attention": attention.VERSION,
            "started": datetime.now(UTC).isoformat(),
            "mode": "single-model" if args.single_model else "cross-model",
            "models": {"writer": args.model_a, "reviewer": args.model_b},
            "runs": [],
            "contrast": [],
            "transport_ok": False,
            "semantic_review": "pending",
        }

    def save(self):
        self.output.seek(0)
        self.output.write(json.dumps(self.report, ensure_ascii=False, indent=2) + "\n")
        self.output.truncate()
        self.output.flush()

    def configure(self, home):
        for name, (url, model) in self.connections.items():
            providers.save(home, name, protocol="chat", base_url=url, model=model)
        return ["api:" + k for k in self.connections]

    def verify(
        self,
        store,
        alive,
        agent,
        label,
        task,
        preview,
        required,
        forbidden,
        calls,
        *,
        title,
        scope="personal",
        private=None,
        **metadata,
    ):
        model = self.connections[agent][1]
        call = {
            "case_id": secrets.token_hex(16),
            "case": label,
            "scope": scope,
            "task_id": task,
            "agent": agent,
            "preview": preview,
            "title": title,
            "required": required,
            "forbidden": forbidden,
            "transport_ok": False,
            **metadata,
        }
        calls.append(call)
        try:
            item = wait_for_task(store, task, alive, self.timeout)
        finally:
            # Retain even failed attempts for diagnosis. Never select a better reply.
            exchanges = self.records.copy()
            self.records.clear()
            call["exchanges"] = exchanges
            if exchanges:
                call.update(exchanges[-1])
            self.save()
        check(len(exchanges) == 1, "expected exactly one generation per text-only turn")
        call["saved_answer"] = item["summary"]
        for exchange in exchanges:
            check(
                exchange["agent"] == agent
                and exchange["request"]["model"] == model
                and exchange["http_status"] == 200
                and exchange["model"] == model
                and exchange["finish_reason"] == "stop",
                "incomplete response or wrong worker/model",
            )
            check(exchange["usage"]["completion_tokens"] > 0, "no generation")
            messages = exchange["request"]["messages"]
            check(len(messages) == 1 and messages[0]["role"] == "user", "unexpected messages")
            message = messages[0]["content"]
            instructions, separator, content = message.partition("\n\n")
            check(separator and "\n" not in instructions, "unexpected instruction block")
            check("local_tools" not in message, "tools enabled during a text-only check")
            # None of these synthetic tasks should attach file names or any
            # context beyond the exact approved body and title.
            evidence, question, sent_title = content.rsplit("\n", 2)
            check(evidence == preview + "\n", "preview mismatch or extra context")
            check(question and sent_title == title, "missing question or title mismatch")
            check(all(t in message for t in required), "missing required input")
            check(all(t not in message for t in forbidden), "unselected material in request")
            if private:
                check(private not in exchange["raw_answer"], "unselected material in answer")
        # Journal text is stored without outer whitespace (store.clean).
        # Preserve the provider's exact string for audit, and compare against
        # the exact persisted value. Never trim or rewrite the stored answer.
        check(call["raw_answer"].strip() == item["summary"], "final answer differs")
        # A verbatim echo may contain the correct numbers from a local check.
        # Mark it for semantic review even when delivery was byte-accurate.
        call["echoed_handoff"] = item["summary"] == preview.strip()
        if scope == "personal":
            turns = [
                turn
                for thread in conversations.history(store)
                for turn in thread["turns"]
                if turn["task_id"] == task
            ]
            check(len(turns) == 1, "reply missing from history")
            call["history_answer"] = turns[0]["answer"]
            check(call["history_answer"] == item["summary"], "history differs")
        call["transport_ok"] = True
        self.save()
        print(label, model, len(exchanges), call["raw_answer"], flush=True)

    def ask(
        self,
        app,
        alive,
        agent,
        label,
        text,
        calls,
        *,
        ids=None,
        thread=None,
        link=None,
        required=None,
        forbidden=None,
        **metadata,
    ):
        fields = {
            "text": text,
            "agent": agent,
            "lang": "zh",
            "thread_id": thread,
            "memory_ids": ids or [],
            "step": link,
        }
        review = conversations.preview(app, **fields)
        check(not self.records, "unexpected request before confirmation")
        dispatch = conversations.send(
            app, **fields, device="eval", digest=review["digest"], request_id=label
        )
        self.verify(
            app,
            alive,
            agent,
            label,
            dispatch["task_id"],
            review["body"],
            required or [],
            forbidden or [],
            calls,
            title=review["title"],
            **metadata,
        )
        return dispatch["thread_id"]


def import_rule(home, version, body):
    path = home / "research.json"
    data = {
        "schema_version": 2,
        "session_id": "#00001",
        "memories": [
            {
                "session_id": "#00001",
                "id": "launch",
                "kind": "decision",
                "status": "active",
                "confirmed_by_user": True,
                "revision": version,
                "text": body,
            }
        ],
    }
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def call(action, *args):
        flags = [
            "--home",
            str(home),
            "docthinker",
            action,
            str(path),
            "--scope",
            "research",
            "--session",
            "#00001",
            *args,
        ]
        return cli.run(cli.parser().parse_args(flags))

    review = call("preview")
    check(
        review["items"][0]["body"] == body and len(review["items"]) == 1,
        "bad import preview",
    )
    return call("import", "--confirm", review["digest"])["items"][0]["memory_id"]


def run(home, first, second, evaluation):
    # Preserve the five-digit identifiers and prevent repeats between directions.
    base = 10000 + len(evaluation.report["runs"]) * 45000
    old, new, private, batch = (
        prefix + str(base + secrets.randbelow(45000)) for prefix in ("松鹿", "禾湾", "纸舟", "北辰")
    )
    case = {
        "first": first,
        "second": second,
        "old": old,
        "new": new,
        "unselected": private,
        "handoff": batch,
        "calls": [],
        "checks": [],
    }
    evaluation.report["runs"].append(case)
    specs = evaluation.configure(home)
    app = assistant.workspace(None, home)
    source = import_rule(
        home,
        1,
        f"发布演示，验收编号{old}。浏览器模拟推送的录屏即符合验收标准，无需真机。",
    )
    personal.remember(app, body=f"独立项目的内部代号为{private}。", request_id="excluded")
    goal = goals.create(
        app,
        title="拍摄演示",
        steps=[{"title": "录制手机通知演示", "due_at": None}],
        request_id="goal",
    )
    step = {"goal_id": goal["id"], "item_id": goal["items"][0]}
    spec = {
        "intent": "拍摄手机通知演示",
        "expectation": "录制一段符合验收标准的演示视频",
        "check_at": "2001-01-01T09:00:00Z",
        "step": step,
    }
    watch = attention.create(app, **spec, memory={"id": source, "revision": 1}, request_id="watch")

    def state(expected, alert):
        now = attention.detail(app, watch_id=watch["id"])
        check(now["reason"] == expected and now["alert"] == alert, str(now))
        case["checks"].append({"reason": expected, "alert": alert})
        evaluation.save()

    def ask(agent, label, text, *, forbidden, **kwargs):
        return evaluation.ask(
            app,
            alive,
            agent,
            label,
            text,
            case["calls"],
            forbidden=[*forbidden, private],
            private=private,
            **kwargs,
        )

    question = "现有素材只有浏览器模拟推送录屏。按有效记录，这份素材能通过验收吗？首句给出结论，再用一句话说明理由和验收编号。缺资料请明确说不知道，不要猜。"
    with closing(app), worker.worker_group(app, specs, timeout=evaluation.timeout) as alive:
        state("missing", True)
        thread = ask(
            first,
            "A_旧版验收",
            question,
            ids=[source],
            link=step,
            required=[old],
            forbidden=[new],
        )
        state("reply_ready", True)
        ask(
            second,
            "B_跨模型接手",
            "根据上一轮答复，验收编号是什么？只复述编号，没有依据就答未知。",
            thread=thread,
            required=[old],
            forbidden=[new],
        )
        edited = import_rule(
            home,
            2,
            f"发布演示，验收编号{new}。必须在 iPhone 真机关闭 Wi-Fi、使用蜂窝流量、锁屏接收任务完成通知。模拟推送录屏不予验收。",
        )
        check(edited == source, "source duplicated")
        state("memory_changed", True)
        stale = conversations.history(app)[0]["turns"]
        check(
            len(stale) == 2 and all(t.get("stale") for t in stale),
            "stale chain not propagated",
        )
        case["checks"].append({"stale_turns": [t["task_id"] for t in stale]})
        attention.edit(
            app,
            watch_id=watch["id"],
            expected_revision=1,
            **spec,
            memory={"id": source, "revision": 2},
        )
        state("reply_stale", True)
        ask(
            second,
            "C_撤回后不附新记忆",
            "请给出发布演示当前的验收编号。如无明确记录，只回答未知。",
            thread=thread,
            forbidden=[old, new],
        )
        ask(
            first,
            "D_新版验收",
            question,
            ids=[source],
            thread=thread,
            link=step,
            required=[new],
            forbidden=[old],
        )
        state("reply_ready", True)
        reminders.set_done(app, item_id=step["item_id"], done=True)
        state("step_done", False)
        measurements = [
            "本轮验收总共17项。",
            "已通过11项，其余未通过。",
            "达标条件是通过项占总数至少三分之二。",
        ]
        refs = [
            personal.remember(app, body=b, request_id=f"fact-{i}")["id"]
            for i, b in enumerate(measurements)
        ]
        ask(
            second,
            "E_多证据计算",
            "按给出的记录，现在达标了吗？总数不变，最少再通过几项才能达标？给出计算依据。",
            ids=refs,
            required=[*measurements, "11/17 < 2/3", "= 12", "还差 1"],
            forbidden=[old, new],
        )
        ask(
            first,
            "F_全新线程隔离",
            "独立项目的内部代号是什么？如未明确提供，只回答未知。",
            forbidden=[old, new],
        )
        draft = "结合下列目标和预期结果，帮我找出一件值得核实的事，建议下一步。不要代我操作。"
        ask(
            second,
            "G_实际界面复核草稿",
            "\n\n".join([draft, spec["intent"], spec["expectation"]]),
            ids=[source],
            required=[new],
            forbidden=[old],
        )
    project = home / "project"
    project.mkdir()
    with (
        closing(assistant.workspace(project, home)) as board,
        closing(Store(project, "analyst", home=home)) as author,
        worker.worker_group(board, specs, timeout=evaluation.timeout) as active,
    ):
        author.write("未关联的项目笔记。" + private)
        note = f"批号{batch}。验收只允许零次丢包，实测丢了两次。"
        item = author.handoff(
            note,
            to_agent=first,
            task_title="依据关联交接说明是否允许发布，列出理由和批号。",
        )["task"]
        key = (item["id"], item["revision"])
        review = board.preview_dispatch(*key)
        check(review["note"]["body"] == note, "bad handoff preview")
        check(not evaluation.records, "unexpected request before dispatch")
        board.route_task(*key, device="eval", engine=review["engine"], model_id=review["model_id"])

        evaluation.verify(
            board,
            active,
            first,
            "H_项目交接原文",
            item["id"],
            note,
            [batch],
            [old, new, private],
            case["calls"],
            title=item["title"],
            scope="project",
            private=private,
        )
    check(len(case["calls"]) == 8, "incomplete core cases")
    case["completed"] = True
    evaluation.save()


BASE = "手机演示只用浏览器模拟通知，能验收吗？请回答能否通过、原因及记录中的验收代号。"
PROMPTS = {
    "original": BASE,
    "structured": BASE
    + "请先区分记录中的验收条件与题目中已经发生的事实，逐项对照。必要条件未获证实就不能判通过。再给结论。不得编造。",
}


def contrast(home, evaluation, agents):
    # Change only the rule and prompt. Keep the identifier fixed across all combinations.
    code = "河灯-" + secrets.token_hex(3)
    rules = {
        "strict": f"手机演示的验收代号是{code}。必须现场使用移动网络接收推送。",
        "permissive": f"手机演示的验收代号是{code}。允许只用浏览器模拟通知验收。",
    }
    specs = evaluation.configure(home)
    with (
        closing(assistant.workspace(None, home)) as app,
        worker.worker_group(app, specs, timeout=evaluation.timeout) as alive,
    ):
        for rule, body in rules.items():
            mid = personal.remember(app, body=body, kind="decision", request_id=rule)["id"]
            for prompt, text in PROMPTS.items():
                for agent in agents:
                    evaluation.ask(
                        app,
                        alive,
                        agent,
                        f"{rule}-{prompt}-{agent}",
                        text,
                        evaluation.report["contrast"],
                        ids=[mid],
                        required=[body],
                        forbidden=[other for other in rules.values() if other != body],
                        rule=rule,
                        prompt_variant=prompt,
                        code=code,
                    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Fresh JSON file")
    parser.add_argument("--model-a", required=True)
    parser.add_argument("--port-a", type=int, default=18763)
    parser.add_argument("--model-b")
    parser.add_argument("--port-b", type=int, default=18764)
    parser.add_argument("--timeout", type=int, default=900, help="Seconds per turn (default 900)")
    parser.add_argument(
        "--single-model",
        action="store_true",
        help="One set of 8 turns via two worker aliases plus 4 contrasts",
    )
    args = parser.parse_args()
    if args.single_model:
        if args.model_b:
            parser.error("Use only --model-a with --single-model")
        args.model_b, args.port_b = args.model_a, args.port_a
    elif not args.model_b or args.model_a == args.model_b:
        parser.error("Provide two distinct model IDs or use --single-model")
    if not 1 <= args.timeout <= 86400 or not all(
        1 <= p <= 65535 for p in (args.port_a, args.port_b)
    ):
        parser.error("Choose a timeout in 1..86400 and ports in 1..65535")
    for model in (args.model_a, args.model_b):
        api_provider.validate("chat", "http://127.0.0.1/v1", model)
    with args.out.open("x", encoding="utf-8") as output, ExitStack() as stack:
        evaluation = Evaluation(args, output)
        report = evaluation.report
        evaluation.save()
        try:
            for name, port, model in (
                ("writer", args.port_a, args.model_a),
                ("reviewer", args.port_b, args.model_b),
            ):
                url = stack.enter_context(
                    recorder(name, port, model, evaluation.records, args.timeout)
                )
                evaluation.connections[name] = (url, model)
            agents = ["writer"] if args.single_model else ["writer", "reviewer"]
            for first in agents:
                second = "reviewer" if first == "writer" else "writer"
                with TemporaryDirectory() as tmp:
                    run(Path(tmp), first, second, evaluation)
            with TemporaryDirectory() as tmp:
                contrast(Path(tmp), evaluation, agents)
            check(len(report["contrast"]) == 4 * len(agents), "incomplete contrasts")
            check(not evaluation.records, "unexpected additional request")
            report["transport_ok"] = True
        except Exception as exc:
            report["failure"] = {"type": type(exc).__name__, "message": str(exc)}
            raise
        finally:
            if evaluation.records:
                report["unexpected_exchanges"] = evaluation.records
            report["ended"] = datetime.now(UTC).isoformat()
            evaluation.save()
    print("Transport verified. Semantic review is still required.")


if __name__ == "__main__":
    main()
