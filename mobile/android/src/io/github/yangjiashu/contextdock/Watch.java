package io.github.yangjiashu.contextdock;

import java.time.DateTimeException;
import java.time.Instant;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** The desktop evaluates evidence and time. The phone displays only the oldest active cue. */
final class Watch {
    final long id, revision;
    final Instant checkAt;
    final String intent, expectation, reason;

    private Watch(JSONObject row) throws JSONException {
        id = row.getLong("id");
        revision = row.getLong("revision");
        checkAt = Instant.parse(row.getString("check_at"));
        intent = row.getString("intent");
        expectation = row.getString("expectation");
        reason = row.getString("reason");
    }

    static Watch first(JSONObject snapshot) {
        if (!Client.canEdit(snapshot)) return null;
        JSONArray watches = snapshot.optJSONArray("watches");
        Watch first = null;
        for (int i=0; watches!=null && i<watches.length(); i++) {
            JSONObject row = watches.optJSONObject(i);
            if (row==null || !Boolean.TRUE.equals(row.opt("alert"))) continue;
            try {
                Watch next = new Watch(row);
                if (next.id<=0 || next.revision<=0) continue;
                if (first==null || next.checkAt.isBefore(first.checkAt)
                        || (next.checkAt.equals(first.checkAt) && next.id<first.id)) first=next;
            } catch (JSONException | DateTimeException ignored) {
                // An unreadable optional record must not hide the rest of Today.
            }
        }
        return first;
    }

    String prompt() {
        switch (reason) {
            case "memory_changed": return "关联记忆更新了，原来的判断还适用吗？";
            case "reply_stale": return "上次答复的依据有变，请重新核对。";
            case "reply_ready": return "助理已有答复，请确认是否符合预期。";
            default: return "还没看到完成确认，这件事处理好了吗？";
        }
    }

    JSONObject detail(Client client) throws Exception {
        JSONObject detail = client.post("watch_detail",new JSONObject().put("watch_id",id));
        if (detail.getLong("id")!=id || detail.getLong("revision")!=revision
                || !detail.getBoolean("alert") || !reason.equals(detail.getString("reason")))
            throw new Client.Error(409);
        return detail;
    }

    JSONObject action(boolean snooze, Instant now) throws JSONException {
        return new JSONObject().put("watch_id",id).put("expected_revision",revision)
            .put("action",snooze ? "snooze" : "resolve")
            .put("until",snooze ? Instant.ofEpochMilli(now.toEpochMilli()).plusSeconds(3600).toString()
                                : JSONObject.NULL);
    }
}
