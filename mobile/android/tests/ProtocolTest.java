package io.github.yangjiashu.contextdock;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.time.DateTimeException;
import java.time.ZoneId;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Arrays;
import org.json.JSONArray;
import org.json.JSONObject;

public final class ProtocolTest {
    private static void check(boolean valid) {
        if (!valid) throw new AssertionError();
    }

    private static JSONObject waitForReply(Client phone, int count) throws Exception {
        for (int i=0; i<30; i++) {
            JSONObject thread = phone.get().getJSONArray("threads").getJSONObject(0);
            JSONArray turns = thread.getJSONArray("turns");
            if (turns.length()==count && turns.getJSONObject(count-1).getString("status").equals("done"))
                return thread;
            Thread.sleep(100);
        }
        throw new AssertionError("Missing reply");
    }

    private static EventDraft read(String text) throws IOException {
        return EventDraft.read(new ByteArrayInputStream(text.getBytes(StandardCharsets.UTF_8)),
            ZoneId.of("Asia/Shanghai"));
    }

    private static void calendars() throws Exception {
        String event = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\n"
            + "SUMMARY:早会\\,周一\\;\r\n 交流\r\nDTSTART:20300107T010000Z\r\n"
            + "BEGIN:VALARM\r\nSUMMARY:ignored\r\nEND:VALARM\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n";
        EventDraft utc = read(event);
        check(utc.title.equals("早会,周一;交流"));
        check(utc.start.equals(Instant.parse("2030-01-07T01:00:00Z")));
        check(read(event.replace("T010000Z","T090000")).start.equals(utc.start));
        check(read(event.replace("DTSTART:20300107T010000Z",
            "DTSTART;TZID=Asia/Shanghai:20300107T090000")).start.equals(utc.start));
        for (String invalid : new String[] {event + event, event.replace("SUMMARY:早","RRULE:FREQ=DAILY\nSUMMARY:早"),
                event.replace("T010000Z",""), event.replace("20300107","20300231"),
                event.replace("DTSTART:20300107T010000Z","DTSTART;TZID=America/New_York:20260308T023000"),
                event.replace("DTSTART:20300107T010000Z","DTSTART;TZID=America/New_York:20261101T013000"),
                event.replace("SUMMARY:早","SUMMARY:"+((char)0x202e)+"早"),
                event.replace("SUMMARY:早","STATUS:CANCELLED\nSUMMARY:早"),
                event.replace("SUMMARY:早","SUMMARY:other\nSUMMARY:早"), "x".repeat(65537)}) {
            try {read(invalid);throw new AssertionError();}
            catch (IOException | DateTimeException expected) { }
        }
        Instant start=utc.start, end=start.plusSeconds(86400);
        check(Timing.allowed(start.plusSeconds(60),start,end));
        check(!Timing.allowed(start,start,end));
        check(!Timing.allowed(end,start,end));
        check(!Timing.allowed(start.plusSeconds(604801),start,start.plusSeconds(700000)));
    }

    private static void schedules(Client phone, long thread) throws Exception {
        JSONObject ask = new JSONObject().put("agent","codex").put("text","接续").put("lang","zh")
            .put("thread_id",thread).put("memory_ids",new JSONArray());
        JSONObject review = phone.post("preview",ask);
        check(phone.get().getJSONArray("plans").length()==0);
        Instant future = Instant.now().truncatedTo(ChronoUnit.SECONDS).plusSeconds(600);
        JSONObject plan = phone.approve(ask,review,"scheduled-one",future);
        check(plan.getString("status").equals("scheduled") && plan.getLong("thread_id")==thread);
        check(phone.get().getJSONArray("plans").length()==1);
        check(phone.get().getJSONArray("threads").getJSONObject(0).getJSONArray("turns").length()==2);
        // The same approved preview may never be used to send immediately as well.
        try {phone.approve(ask,review,"scheduled-one",null);throw new AssertionError();}
        catch(Client.Error expected) {check(expected.code==409);}
        phone.post("cancel",new JSONObject().put("plan_id",plan.getString("id")));
        check(phone.get().getJSONArray("plans").getJSONObject(0).getString("status").equals("cancelled"));
        JSONObject again = phone.post("preview",ask);
        Instant soon = Instant.now().truncatedTo(ChronoUnit.MILLIS).plusMillis(900);
        phone.approve(ask,again,"scheduled-two",soon);
        JSONObject done = waitForReply(phone,3);
        check(done.getLong("id")==thread);
        check(done.getJSONArray("turns").getJSONObject(2).getString("answer").equals("answer-codex"));
        JSONObject dispatched=phone.get().getJSONArray("plans").getJSONObject(0);
        check(dispatched.getString("status").equals("dispatched"));
        try {
            phone.post("cancel",new JSONObject().put("plan_id",dispatched.getString("id")));
            throw new AssertionError();
        } catch (Client.Error expected) {check(expected.code==409);}
        // This remaining plan must be revoked when disconnecting.
        phone.approve(ask,phone.post("preview",ask),"scheduled-three",future);
    }

    private static void goals(Client phone) throws Exception {
        JSONArray steps = new JSONArray().put(new JSONObject().put("title","核对清单").put("due_at",JSONObject.NULL));
        JSONObject goal = phone.post("goal",new JSONObject().put("title","准备出行").put("steps",steps)
            .put("request_id","goal-one"));
        long goalId=goal.getLong("id");
        long itemId=goal.getJSONArray("items").getLong(0);
        check(phone.get().getJSONArray("goals").length()==1);
        JSONArray results=phone.post("recall",new JSONObject().put("query","出行")).getJSONArray("matches");
        check(results.length()==1 && results.getJSONObject(0).getString("kind").equals("goal"));
        JSONObject step = new JSONObject().put("goal_id",goalId).put("item_id",itemId);
        JSONObject question = new JSONObject().put("agent","codex").put("text","核对清单").put("lang","zh")
            .put("thread_id",JSONObject.NULL).put("memory_ids",new JSONArray()).put("step",step);
        phone.approve(question,phone.post("preview",question),"goal-two",null);
        check(phone.get().getJSONArray("runs").getJSONObject(0).getLong("item_id")==itemId);
        JSONArray runs = phone.post("step_runs",step).getJSONArray("runs");
        check(runs.getJSONObject(0).getString("answer").equals("answer-codex"));
        check(!phone.get().getJSONArray("goals").getJSONObject(0).getBoolean("completed"));
        phone.post("set_done",new JSONObject().put("item_id",itemId).put("done",true));
        check(phone.get().getJSONArray("goals").getJSONObject(0).getBoolean("completed"));
        phone.post("archive",new JSONObject().put("goal_id",goalId));
        check(phone.get().getJSONArray("goals").length()==0);
        phone.post("remove",new JSONObject().put("item_id",itemId));
    }

    private static void choices() throws Exception {
        JSONArray turns = new JSONArray().put(new JSONObject().put("status","open"));
        check(AgentChoice.pending(turns));
        turns.getJSONObject(0).put("status","claimed");
        check(AgentChoice.pending(turns));
        turns.getJSONObject(0).put("status","expired");
        check(!AgentChoice.pending(turns));
        check(AgentChoice.activity(turns)==AgentChoice.Activity.INTERRUPTED);
        check(AgentChoice.progress(turns.getJSONObject(0)).equals("已过期"));
        turns.put(new JSONObject().put("status","claimed"));
        check(AgentChoice.activity(turns)==AgentChoice.Activity.WAITING);
        turns.getJSONObject(1).put("status","done").put("answer","可以出发");
        check(AgentChoice.activity(turns)==AgentChoice.Activity.READY);
        check(AgentChoice.label("codex","codex",null).equals("codex"));
        for (String engine : new String[]{"codex","claude"}) {
            JSONObject local = new JSONObject().put("name","helper").put("engine",engine);
            JSONObject review = new JSONObject(local.toString()).put("agent","helper").put("digest","approved");
            ArrayList<Long> none = new ArrayList<>();
            AgentChoice cli = new AgentChoice(local,"question",none,null);
            check(cli.current(review,local,"question",none,null));
            review.put("model","example.invalid · gateway");
            check(!cli.current(review,local,"question",none,null));
            review.put("model_id","bound");
            check(cli.current(review,local,"question",none,null));
            review.put("model",JSONObject.NULL);
            check(!cli.current(review,local,"question",none,null));
        }

        JSONObject worker = new JSONObject().put("name","helper").put("engine","stdio");
        JSONObject preview = new JSONObject(worker.toString()).put("agent","helper").put("digest","approved")
            .put("model","helper");
        ArrayList<Long> ids = new ArrayList<>(Arrays.asList(1L,2L));
        Instant at = Instant.now();
        AgentChoice choice = new AgentChoice(worker,"question",ids,at);
        check(choice.current(preview,worker,"question",ids,at));
        check(choice.disclosure().contains("电脑用户的权限"));
        check(choice.label(preview).equals("helper · 外部程序 · stdio"));
        check(!choice.current(preview,worker,"edited",ids,at));
        check(!choice.current(preview,worker,"question",ids,null));
        check(!choice.current(preview,worker.put("name","other"),"question",ids,at));
        worker.put("name","helper");
        check(!choice.current(preview.put("engine","codex"),worker,"question",ids,at));
        preview.put("engine","stdio");
        ids.clear();
        check(!choice.current(preview,worker,"question",ids,at));
        check(choice.question(5,null).getJSONArray("memory_ids").length()==2);
        check(AgentChoice.label("agent","new-engine",null).contains("new-engine"));
        check(!AgentChoice.label("agent","bad\nengine",null).contains("\n"));
        check(AgentChoice.label("work","claude",null).equals("work · Claude Code"));
        check(AgentChoice.label("local","ollama","qwen").equals("local · Ollama · qwen"));
    }

    private static void providers(Client phone) throws Exception {
        JSONArray online = phone.get().getJSONArray("workers");
        String[][] engines = {{"dsh","DeepSeek Harness"}, {"deepseek","DeepSeek API"},
            {"api","自定义 API"}, {"codex","Codex"}, {"claude","Claude Code"}};
        String previous = null;
        long thread = 0;
        int round = 0;
        for (String[] item : engines) {
            String name = "team-" + item[0];
            String model = "example.invalid · " + item[0] + "-test";
            JSONObject worker = null;
            for (int i=0; i<online.length(); i++) {
                if (name.equals(online.getJSONObject(i).getString("name"))) worker = online.getJSONObject(i);
            }
            check(worker!=null && model.equals(AgentChoice.modelOf(worker)) && !worker.has("model_id"));
            String text = previous==null ? "整理发布清单" : "继续核对";
            ArrayList<Long> ids = new ArrayList<>();
            AgentChoice selected = new AgentChoice(worker,text,ids,null);
            JSONObject question = selected.question(thread,null);
            check(!question.has("model") && !question.has("engine") && !question.has("model_id"));
            JSONObject preview = phone.post("preview",question);
            check(selected.current(preview,worker,text,ids,null));
            check(selected.label(preview).equals(name+" · "+item[1]+" · "+model));
            check(selected.disclosure().contains("费用") || selected.disclosure().contains("计费"));
            check(!selected.current(preview,null,text,ids,null));
            JSONObject changed = new JSONObject(preview.toString()).put("model","another.invalid · changed");
            check(!selected.current(changed,worker,text,ids,null));
            changed = new JSONObject(preview.toString()).put("model_id",JSONObject.NULL);
            check(!selected.current(changed,worker,text,ids,null));
            if (previous!=null) check(preview.getString("body").contains("answer-"+previous));
            JSONObject receipt = phone.approve(question,preview,"provider-"+name,null);
            if (thread==0) thread = receipt.getLong("thread_id");
            check(waitForReply(phone,++round).getLong("id")==thread);
            previous = name;
        }
    }

    private static void watches(Client phone, JSONObject initial) throws Exception {
        JSONObject legacy = new JSONObject(initial.toString());
        legacy.remove("watches");
        check(Watch.first(legacy)==null);
        legacy.put("watches",new JSONArray().put(new JSONObject().put("alert",true)));
        check(Watch.first(legacy)==null);

        Watch first = Watch.first(initial);
        check(first!=null && first.intent.equals("合同回签"));
        JSONObject source = first.detail(phone).getJSONArray("evidence").getJSONObject(0);
        check(source.getString("reason").equals("linked") && source.getString("text").equals("合同以纸质原件为准"));
        Instant now = Instant.now().truncatedTo(ChronoUnit.MILLIS);
        JSONObject later = first.action(true,now);
        check(later.length()==4 && later.getLong("expected_revision")==first.revision);
        check(Instant.parse(later.getString("until")).equals(now.plusSeconds(3600)));
        check(!phone.post("watch_act",later).getBoolean("alert"));
        try { first.detail(phone); throw new AssertionError(); }
        catch (Client.Error error) { check(error.code==409); }
        try { phone.post("watch_act",first.action(false,now)); throw new AssertionError(); }
        catch (Client.Error error) { check(error.code==409); }
        for (String title : new String[]{"发票确认","稍后"}) {
            Watch next = Watch.first(phone.get());
            check(next!=null && next.intent.equals(title));
            JSONObject resolve = next.action(false,now);
            check(resolve.has("until") && resolve.isNull("until"));
            check(phone.post("watch_act",resolve).getString("status").equals("resolved"));
        }
        JSONObject quiet = phone.get();
        check(Watch.first(quiet)==null && quiet.getJSONArray("threads").length()==0);
        phone.post("forget",Client.forgetRequest(quiet.getJSONArray("memories").getJSONObject(0)));
    }

    public static void main(String[] args) throws Exception {
        calendars();
        choices();
        Endpoint e = new Endpoint("https://desktop.demo.ts.net:443/");
        check(e.origin.equals("https://desktop.demo.ts.net"));
        String token = "__Host-contextdock-443=" + "a".repeat(43);
        String header = token + "; Secure; HttpOnly; Path=/";
        check(token.equals(e.sessionCookie(header)));
        check(e.sessionCookie(token) == null && e.sessionCookie(header + "; Domain=ts.net") == null);
        check(new Endpoint(e.origin + ":8443").sessionCookie(header) == null);
        for (String invalid : new String[] {"http://desktop.demo.ts.net", "https://127.0.0.1",
                "https://a@desktop.demo.ts.net", e.origin + ".evil", e.origin + ":65536",
                e.origin + "/api", e.origin + "#fragment", e.origin + "?query", "https://a.b.c.ts.net"}) {
            try { new Endpoint(invalid); throw new AssertionError(); }
            catch (IllegalArgumentException expected) { }
        }
        Instant now = Instant.now();
        Changes changes = new Changes();
        JSONObject turn = new JSONObject().put("task_id",1).put("status","done");
        JSONObject todo = new JSONObject().put("id",1).put("done",false)
            .put("due_at",now.plusSeconds(10).toString());
        JSONObject state = new JSONObject().put("todos",new JSONArray().put(todo))
            .put("threads",new JSONArray().put(new JSONObject().put("turns",new JSONArray().put(turn))));
        check(!Client.canEdit(null) && !Client.canEdit(state));
        JSONObject access = new JSONObject().put("edit",true).put("read_only",true);
        state.put("phone",access);
        check(!Client.canEdit(state));
        Changes observer = new Changes();
        check(observer.accept(state,now).isEmpty());
        turn.put("task_id",3);
        check(observer.accept(state,now.plusSeconds(12)).size()==1);
        access.put("read_only",false);
        check(Client.canEdit(state));
        check(changes.accept(state,now).isEmpty());
        turn.put("task_id",2);
        check(changes.accept(state,now.plusSeconds(12)).size()==2);
        check(changes.accept(state,now.plusSeconds(13)).isEmpty());
        todo.put("id",2);
        check(changes.accept(state,now.plusSeconds(400)).isEmpty());

        state.put("plans",new JSONArray().put(new JSONObject().put("id","p").put("status","needs_review")));
        check(changes.accept(state,now.plusSeconds(401)).size()==1);
        check(changes.accept(state,now.plusSeconds(402)).isEmpty());

        Client phone = new Client(args[0]);
        phone.pair(new BufferedReader(new InputStreamReader(System.in)).readLine());
        try { phone.post("redirect",new JSONObject()); throw new AssertionError(); }
        catch(Client.Error error) {check(error.code==307);}
        JSONObject initial = phone.get();
        check(initial.getJSONArray("todos").length()==0);
        check(initial==phone.get()); // Unchanged response, ETag reused.
        initial.getJSONObject("phone").put("edit",false);
        check(Watch.first(initial)==null);
        try { phone.post("redirect",new JSONObject()); throw new AssertionError(); }
        catch(Client.Error error) {check(error.code==403);}
        initial.getJSONObject("phone").put("edit",true);
        watches(phone,initial);
        phone.post("add",new JSONObject().put("title","测试").put("due_at",JSONObject.NULL).put("request_id","a"));
        long id = phone.get().getJSONArray("todos").getJSONObject(0).getLong("id");
        phone.post("set_done",new JSONObject().put("item_id",id).put("done",true));
        check(phone.get().getJSONArray("todos").getJSONObject(0).getBoolean("done"));
        phone.post("remember",new JSONObject().put("body","测试").put("request_id","b"));
        id = phone.get().getJSONArray("memories").getJSONObject(0).getLong("id");
        JSONObject ask = new JSONObject().put("agent","codex").put("text","问题").put("lang","zh")
            .put("thread_id",JSONObject.NULL).put("memory_ids",new JSONArray().put(id));
        JSONObject preview = phone.post("preview",ask);
        check(preview.getString("body").contains("测试"));
        check(phone.get().getJSONArray("threads").length()==0);
        phone.approve(ask,preview,"c",null);
        JSONObject first = waitForReply(phone,1);
        JSONObject followup = new JSONObject().put("agent","review").put("text","复核").put("lang","zh")
            .put("thread_id",first.getLong("id")).put("memory_ids",new JSONArray());
        JSONObject reviewed = phone.post("preview",followup);
        check(reviewed.getString("body").contains("answer-codex"));
        check(reviewed.getString("engine").equals("stdio"));
        check(reviewed.getString("model").equals("review"));
        check(!reviewed.getString("body").contains("测试"));
        JSONObject receipt = phone.approve(followup,reviewed,"d",null);
        check(phone.approve(followup,reviewed,"d",null).getLong("task_id")==receipt.getLong("task_id"));
        JSONObject next = waitForReply(phone,2);
        check(next.getJSONArray("turns").getJSONObject(1).getString("answer").equals("answer-review"));
        JSONObject oldMemory=phone.get().getJSONArray("memories").getJSONObject(0);
        check(Client.forgetRequest(oldMemory).getLong("expected_revision")==1);
        phone.post("memory_revise",Client.forgetRequest(oldMemory).put("kind","note")
            .put("body","更正").put("valid_until",JSONObject.NULL));
        try { phone.post("forget",Client.forgetRequest(oldMemory)); throw new AssertionError(); }
        catch(Client.Error error) {check(error.code==409);}
        JSONObject updated=phone.get().getJSONArray("memories").getJSONObject(0);
        check(updated.getLong("revision")==2);
        phone.post("forget",Client.forgetRequest(updated));
        check(phone.get().getJSONArray("memories").length()==0);
        schedules(phone,next.getLong("id"));
        goals(phone);
        providers(phone);
        phone.disconnect();
        try { phone.get(); throw new AssertionError(); }
        catch(Client.Error error) {check(error.code==401);}
        System.out.println("Android protocol and local HTTPS integration passed");
    }
}
