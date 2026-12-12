package io.github.yangjiashu.contextdock;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.time.Instant;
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

    public static void main(String[] args) throws Exception {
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
        check(changes.accept(state,now).isEmpty());
        turn.put("task_id",2);
        check(changes.accept(state,now.plusSeconds(12)).size()==2);
        check(changes.accept(state,now.plusSeconds(13)).isEmpty());
        todo.put("id",2);
        check(changes.accept(state,now.plusSeconds(400)).isEmpty());

        Client phone = new Client(args[0]);
        phone.pair(new BufferedReader(new InputStreamReader(System.in)).readLine());
        try { phone.post("redirect",new JSONObject()); throw new AssertionError(); }
        catch(Client.Error error) {check(error.code==307);}
        JSONObject initial = phone.get();
        check(initial.getJSONArray("todos").length()==0);
        check(initial==phone.get()); // Unchanged response, ETag reused.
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
        phone.post("send",ask.put("request_id","c").put("digest",preview.getString("digest")));
        JSONObject first = waitForReply(phone,1);
        JSONObject followup = new JSONObject().put("agent","review").put("text","复核").put("lang","zh")
            .put("thread_id",first.getLong("id")).put("memory_ids",new JSONArray());
        JSONObject reviewed = phone.post("preview",followup);
        check(reviewed.getString("body").contains("answer-codex"));
        check(!reviewed.getString("body").contains("测试"));
        phone.post("send",followup.put("request_id","d").put("digest",reviewed.getString("digest")));
        JSONObject next = waitForReply(phone,2);
        check(next.getJSONArray("turns").getJSONObject(1).getString("answer").equals("answer-review"));
        phone.post("forget",new JSONObject().put("memory_id",id));
        check(phone.get().getJSONArray("memories").length()==0);
        phone.disconnect();
        try { phone.get(); throw new AssertionError(); }
        catch(Client.Error error) {check(error.code==401);}
        System.out.println("Android protocol and local HTTPS integration passed");
    }
}
