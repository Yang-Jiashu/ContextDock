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
    private final String agent, engine, model, text;
    private final List<Long> memories;
    private final Instant time;

    AgentChoice(JSONObject worker, String input, List<Long> ids, Instant runAt) {
        agent = worker.optString("name");
        engine = worker.optString("engine");
        model = modelOf(worker);
        text = input;
        memories = new ArrayList<>(ids);
        time = runAt;
    }

    static String modelOf(JSONObject row) {
        return row.isNull("model") ? null : row.optString("model");
    }

    static String label(String name, String engine, String model) {
        String title;
        switch (engine) {
            case "codex": title = "Codex"; break;
            case "claude": title = "Claude Code"; break;
            case "dsh": title = "DeepSeek Harness"; break;
            case "deepseek": title = "DeepSeek API"; break;
            case "api": title = "自定义 API"; break;
            case "ollama": title = "Ollama"; break;
            case "stdio": title = "外部程序 · stdio"; break;
            default:
                title = engine.matches("[A-Za-z0-9._+@-]{1,64}") ? "其他执行器 · " + engine : "其他执行器";
        }
        String detail = model == null || model.isEmpty() || model.equals(name) ? "" : " · " + model;
        return name + (name.equalsIgnoreCase(title) ? "" : " · " + title) + detail;
    }

    String disclosure() {
        switch (engine) {
            case "api": case "deepseek":
                return "电脑会把下方内容发给所选 API，可能按用量计费。请核对服务地址和模型。";
            case "codex": case "claude": case "dsh":
                return "电脑上的助手可能把下方内容发送到模型服务并产生费用。";
            case "ollama":
                return "电脑将通过 Ollama 处理下方内容。请核对模型。";
            default:
                return "所选程序以电脑用户的权限运行，可能把下方内容发给外部服务并产生费用。";
        }
    }

    String label(JSONObject preview) {
        return label(agent, engine, modelOf(preview));
    }

    JSONObject question(long thread, JSONObject step) throws JSONException {
        return new JSONObject().put("text", text).put("agent", agent).put("step", step)
            .put("thread_id", thread == 0 ? JSONObject.NULL : thread)
            .put("memory_ids", new JSONArray(memories)).put("lang", "zh");
    }

    boolean current(JSONObject preview, JSONObject worker, String input, List<Long> ids, Instant runAt) {
        // Local CLI logins have no model binding. A gateway may first appear in a legacy preview.
        boolean gateway = (engine.equals("codex") || engine.equals("claude"))
            && (model != null || !preview.isNull("model") || !preview.isNull("model_id"));
        if (gateway || engine.equals("api") || engine.equals("deepseek") || engine.equals("dsh")) {
            if (!(preview.opt("model") instanceof String) || preview.optString("model").isEmpty()
                || !(preview.opt("model_id") instanceof String) || preview.optString("model_id").isEmpty()) return false;
        }
        return worker != null && agent.equals(worker.optString("name")) && engine.equals(worker.optString("engine"))
            && Objects.equals(model, modelOf(worker))
            && agent.equals(preview.optString("agent")) && engine.equals(preview.optString("engine"))
            // Older desktop versions provide the model only in the preview.
            && (model == null || model.equals(modelOf(preview)))
            && !preview.isNull("digest") && !preview.optString("digest").isEmpty()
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
