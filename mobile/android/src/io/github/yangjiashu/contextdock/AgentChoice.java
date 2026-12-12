package io.github.yangjiashu.contextdock;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** The desktop picks the executable. Phones select a named worker, never a command. */
final class AgentChoice {
    private final String agent, engine, text;
    private final List<Long> memories;
    private final Instant time;

    AgentChoice(JSONObject worker, String input, List<Long> ids, Instant runAt) {
        agent = worker.optString("name");
        engine = worker.optString("engine");
        text = input;
        memories = new ArrayList<>(ids);
        time = runAt;
    }

    static String label(String name, String engine, String model) {
        String title;
        switch (engine) {
            case "codex": title = "Codex"; break;
            case "claude": title = "Claude"; break;
            case "ollama": title = "Ollama"; break;
            case "stdio": title = "外部程序 · stdio"; break;
            default:
                title = engine.matches("[A-Za-z0-9._+@-]{1,64}") ? "其他执行器 · " + engine : "其他执行器";
        }
        String detail = model == null || model.isEmpty() || model.equals(name) ? "" : " · " + model;
        return name + (name.equalsIgnoreCase(title) ? "" : " · " + title) + detail;
    }

    boolean external() {
        return !engine.equals("codex") && !engine.equals("claude") && !engine.equals("ollama");
    }

    String label(JSONObject preview) {
        return label(agent, engine, preview.isNull("model") ? null : preview.optString("model"));
    }

    JSONObject question(long thread, JSONObject step) throws JSONException {
        return new JSONObject().put("text", text).put("agent", agent).put("step", step)
            .put("thread_id", thread == 0 ? JSONObject.NULL : thread)
            .put("memory_ids", new JSONArray(memories)).put("lang", "zh");
    }

    boolean current(JSONObject preview, JSONObject worker, String input, List<Long> ids, Instant runAt) {
        return agent.equals(worker.optString("name")) && engine.equals(worker.optString("engine"))
            && agent.equals(preview.optString("agent")) && engine.equals(preview.optString("engine"))
            && !preview.optString("digest").isEmpty()
            && text.equals(input) && memories.equals(ids) && Objects.equals(time, runAt);
    }

    enum Activity {
        INTERRUPTED("需要检查"), WAITING("等待答复"), READY("可以继续");
        final String title;
        Activity(String value) { title = value; }
    }

    static Activity activity(JSONArray turns) throws JSONException {
        if (pending(turns)) return Activity.WAITING;
        if (turns.length() == 0 || turns.getJSONObject(turns.length()-1).isNull("answer"))
            return Activity.INTERRUPTED;
        return Activity.READY;
    }

    static String progress(JSONObject turn) throws JSONException {
        switch (turn.getString("status")) {
            case "claimed": return "处理中";
            case "open": return "等待接手";
            case "expired": return "已过期";
            default: return turn.isNull("answer") ? "未收到答复" : "已回复";
        }
    }

    static boolean pending(JSONArray turns) throws JSONException {
        for (int i = 0; i < turns.length(); i++) {
            String status = turns.getJSONObject(i).getString("status");
            if (status.equals("claimed") || status.equals("open")) return true;
        }
        return false;
    }
}
