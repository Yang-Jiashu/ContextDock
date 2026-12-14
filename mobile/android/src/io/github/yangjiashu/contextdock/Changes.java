package io.github.yangjiashu.contextdock;

import java.time.Instant;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.json.JSONArray;
import org.json.JSONObject;

/** Only new completions and newly due, still-open reminders in this opt-in session. */
final class Changes {
    private final Set<Long> finished = new HashSet<>();
    private final Set<Long> reminded = new HashSet<>();
    private final Set<String> paused = new HashSet<>();
    private Instant started;

    List<String> accept(JSONObject state, Instant now) throws Exception {
        List<String> messages = new ArrayList<>();
        JSONArray threads = state.getJSONArray("threads");
        for (int i=0; i<threads.length(); i++) {
            JSONArray turns = threads.getJSONObject(i).getJSONArray("turns");
            for (int j=0; j<turns.length(); j++) {
                JSONObject turn=turns.getJSONObject(j);
                long task=turn.getLong("task_id");
                if ("done".equals(turn.getString("status")) && finished.add(task) && started!=null)
                    messages.add("任务 #"+task+" 已完成。点按查看对话。");
            }
        }
        if (!Client.canEdit(state)) {
            if (started==null) started=now;
            return messages;
        }
        JSONArray todos=state.getJSONArray("todos");
        for (int i=0; i<todos.length(); i++) {
            JSONObject item=todos.getJSONObject(i);
            if (item.isNull("due_at")) continue;
            Instant due=Instant.parse(item.getString("due_at"));
            if (due.isAfter(now)) continue;
            if (reminded.add(item.getLong("id")) && started!=null && due.isAfter(started)
                    && now.isBefore(due.plusSeconds(300)) && !item.getBoolean("done"))
                messages.add("待办到期，点按查看安排。");
        }
        JSONArray plans=state.optJSONArray("plans");
        for (int i=0; plans!=null && i<plans.length(); i++) {
            JSONObject plan=plans.getJSONObject(i);
            if ("needs_review".equals(plan.optString("status")) && paused.add(plan.getString("id"))
                    && started!=null)
                messages.add("预约未发送，请在预约页查看。");
        }
        if (started==null) started=now;
        return messages;
    }
}
