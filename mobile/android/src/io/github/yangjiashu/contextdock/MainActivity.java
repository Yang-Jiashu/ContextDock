package io.github.yangjiashu.contextdock;

import android.Manifest;
import android.animation.ObjectAnimator;
import android.animation.PropertyValuesHolder;
import android.animation.StateListAnimator;
import android.animation.ValueAnimator;
import android.app.*;
import android.content.Intent;
import android.net.Uri;
import android.provider.CalendarContract;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.graphics.drawable.StateListDrawable;
import android.os.*;
import android.text.InputFilter;
import android.text.InputType;
import android.view.*;
import android.view.animation.DecelerateInterpolator;
import android.view.animation.OvershootInterpolator;
import android.widget.*;
import java.io.InputStream;
import java.time.*;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.UUID;
import java.util.concurrent.*;
import org.json.JSONArray;
import org.json.JSONObject;

/** Single-device, one-session client. All networking is off the Android main thread. */
public final class MainActivity extends Activity {
    private int ink, brand, paper, muted, amber, fog, line, sage, alert;
    static volatile Client active;
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final Handler ui = new Handler(Looper.getMainLooper());
    private LinearLayout panel, tabs, tools;
    private ScrollView scroll;
    private TextView status;
    private JSONObject snapshot;
    private long thread;
    private boolean historyExpanded;
    private int page, shownPage = -1;
    private long shownThread;
    private LocalDate shownDate;
    private boolean busy;
    private AlertDialog popup;
    private final String[] pages = {"今天", "对话", "预约", "记忆", "目标"};
    private final int[] pageIcons = {R.drawable.todos, R.drawable.chat, R.drawable.clock,
        R.drawable.memory, R.drawable.goal};
    private String sharedDraft;
    private static final int PICK_EVENT = 82;
    private final Runnable poll = new Runnable() {
        public void run() {
            if (active != null && !busy && (popup == null || !popup.isShowing())) {
                if (snapshot == null) refresh();
                else backgroundRead();
            }
            ui.postDelayed(this, 15000);
        }
    };

    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
    private GradientDrawable fill(int color, int radius) {
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(color);
        bg.setCornerRadius(dp(radius));
        return bg;
    }
    private GradientDrawable outlined(int color, int radius, int stroke) {
        GradientDrawable bg = fill(color, radius);
        bg.setStroke(dp(1), stroke);
        return bg;
    }
    private LinearLayout box(boolean row) {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(row ? LinearLayout.HORIZONTAL : LinearLayout.VERTICAL);
        if (row) l.setGravity(Gravity.CENTER_VERTICAL);
        return l;
    }
    private LinearLayout.LayoutParams weight() {
        return new LinearLayout.LayoutParams(0, -2, 1);
    }
    private LinearLayout card(LinearLayout parent) {
        LinearLayout l = box(false);
        l.setBackground(outlined(paper, 14, line));
        l.setPadding(dp(16),dp(10),dp(16),dp(12));
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1,-2);
        params.setMargins(0,dp(9),0,dp(4));
        parent.addView(l,params);
        return l;
    }
    private TextView text(LinearLayout l, String value, int size, int color) {
        TextView v = new TextView(this);
        v.setText(value);
        v.setTextSize(size);
        v.setTextColor(color);
        if (size >= 19) v.setTypeface(Typeface.DEFAULT_BOLD);
        v.setPadding(0,dp(6),0,dp(6));
        v.setLineSpacing(dp(2),1);
        l.addView(v);
        return v;
    }
    private void pressFeedback(View view) {
        view.setStateListAnimator(null);
        if (!ValueAnimator.areAnimatorsEnabled()) return;
        StateListAnimator states = new StateListAnimator();
        for (boolean pressed : new boolean[]{true,false}) {
            float scale = pressed ? 0.965f : 1f;
            ObjectAnimator motion = ObjectAnimator.ofPropertyValuesHolder(view,
                PropertyValuesHolder.ofFloat(View.SCALE_X,scale),
                PropertyValuesHolder.ofFloat(View.SCALE_Y,scale));
            motion.setDuration(pressed ? 75 : 210);
            motion.setInterpolator(pressed ? new DecelerateInterpolator() : new OvershootInterpolator(0.9f));
            states.addState(pressed ? new int[]{android.R.attr.state_pressed} : new int[]{}, motion);
        }
        view.setStateListAnimator(states);
    }

    // Only user navigation animates. A sync with no changes leaves focus and scrolling intact.
    private void enterPage(boolean changed) {
        if (!changed) return;
        panel.animate().cancel();
        panel.setTranslationY(0);
        panel.setAlpha(1);
        if (!ValueAnimator.areAnimatorsEnabled()) return;
        panel.setTranslationY(dp(8));
        panel.setAlpha(0.84f);
        panel.animate().translationY(0).alpha(1).setDuration(210)
            .setInterpolator(new DecelerateInterpolator(1.75f)).start();
        if (tabs.getChildCount() > page) {
            View selected=tabs.getChildAt(page);
            selected.setTranslationY(dp(4));
            selected.animate().translationY(0).setDuration(260)
                .setInterpolator(new OvershootInterpolator(1.6f)).start();
        }
    }

    private Button btn(String value, int color, Runnable action) {
        Button b = new Button(this);
        b.setAllCaps(false);
        b.setText(value);
        b.setTextSize(15);
        b.setTextColor(color == amber ? brand : color == ink ? paper : ink);
        if (color == amber) b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setMinWidth(dp(48));
        b.setMinimumWidth(dp(48));
        b.setMinHeight(dp(48));
        int ripple=color==amber?brand:color==ink?paper:ink;
        b.setBackground(new RippleDrawable(ColorStateList.valueOf((ripple & 0xffffff) | 0x20000000),
            color == fog ? outlined(paper,10,line) : fill(color,10),null));
        b.setPadding(dp(8),dp(8),dp(8),dp(8));
        pressFeedback(b);
        b.setOnClickListener(v -> { if (!busy) action.run(); });
        return b;
    }
    private void toolbarAction(String label, int icon, Runnable action) {
        ImageButton button = new ImageButton(this);
        button.setContentDescription(label);
        button.setTooltipText(label);
        button.setImageResource(icon);
        button.setBackground(new RippleDrawable(ColorStateList.valueOf(0x33ffffff),fill(brand,12),null));
        pressFeedback(button);
        button.setOnClickListener(v -> { if (!busy) action.run(); });
        tools.addView(button, dp(48), dp(48));
    }
    private EditText field(LinearLayout l, String hint, int max) {
        EditText input = new EditText(this);
        input.setHint(hint);
        input.setTextColor(ink);
        input.setHintTextColor(muted);
        input.setTextSize(16);
        input.setSaveEnabled(false);
        input.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
        input.setFilters(new InputFilter[]{new InputFilter.LengthFilter(max)});
        StateListDrawable surface = new StateListDrawable();
        surface.addState(new int[]{android.R.attr.state_focused},outlined(paper,10,ink));
        surface.addState(new int[]{},outlined(fog,10,line));
        input.setBackground(surface);
        input.setPadding(dp(12),dp(10),dp(12),dp(10));
        input.setMinHeight(dp(50));
        input.setMaxLines(6);
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1,-2);
        params.setMargins(0,dp(2),0,dp(8));
        l.addView(input,params);
        return input;
    }
    private void notice(String value) { Toast.makeText(this,value,Toast.LENGTH_LONG).show(); }
    private String when(String stamp) {
        try {
            return Instant.parse(stamp).atZone(ZoneId.systemDefault())
                .format(DateTimeFormatter.ofPattern("M月d日 HH:mm"));
        } catch (RuntimeException invalid) { return ""; }
    }
    private static String key() { return UUID.randomUUID().toString(); }

    @Override public void onCreate(Bundle bundle) {
        super.onCreate(bundle);
        brand = getColor(R.color.ink);
        ink = getColor(R.color.text);
        paper = getColor(R.color.paper);
        sage = getColor(R.color.sage);
        alert = getColor(R.color.alert);
        muted = getColor(R.color.muted);
        amber = getColor(R.color.amber);
        fog = getColor(R.color.fog);
        line = getColor(R.color.line);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        LinearLayout root = box(false);
        root.setBackgroundColor(brand);
        if (Build.VERSION.SDK_INT >= 35) {
            root.setOnApplyWindowInsetsListener((v,insets) -> {
                android.graphics.Insets edges = insets.getInsets(
                    WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                v.setPadding(edges.left,edges.top,edges.right,edges.bottom);
                return insets;
            });
        }
        LinearLayout header = box(true);
        header.setPadding(dp(16),dp(12),dp(8),dp(8));
        root.addView(header);
        ImageView avatar = new ImageView(this);
        avatar.setImageResource(R.drawable.dori);
        avatar.setBackground(fill(brand,10));
        avatar.setClipToOutline(true);
        avatar.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        header.addView(avatar,dp(40),dp(40));
        LinearLayout wordmark = box(false);
        wordmark.setPadding(dp(10),0,0,0);
        text(wordmark,"小渡 Dori",19,Color.WHITE).setPadding(0,0,0,0);
        ImageView letters = new ImageView(this);
        letters.setImageResource(R.drawable.wordmark);
        letters.setContentDescription("ContextDock");
        wordmark.addView(letters,dp(96),dp(13));
        header.addView(wordmark,weight());
        tools = box(true);
        header.addView(tools);
        status = text(root,"",13,0xffd7d9d5);
        status.setPadding(dp(16),0,dp(12),dp(12));
        scroll = new ScrollView(this);
        scroll.setBackgroundColor(fog);
        panel = box(false);
        panel.setPadding(dp(16),dp(12),dp(16),dp(25));
        scroll.addView(panel);
        root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        tabs = box(true);
        tabs.setPadding(dp(8),dp(6),dp(8),dp(6));
        tabs.setBackgroundColor(paper);
        tabs.setElevation(dp(1));
        root.addView(tabs);
        setContentView(root);
        if (active == null) login();
        else connected();
        if (bundle == null) receive(getIntent());
    }

    @Override protected void onNewIntent(Intent source) {
        super.onNewIntent(source);
        receive(source);
    }

    // Only accept plain text. Never follow untrusted links or read streams from a send intent.
    private void receive(Intent source) {
        if (source == null || !Intent.ACTION_SEND.equals(source.getAction())) return;
        setIntent(new Intent(Intent.ACTION_MAIN));
        if (busy || (popup != null && popup.isShowing())) {
            notice("请先完成当前操作，然后重新分享。");
            return;
        }
        try {
            String value = source.getStringExtra(Intent.EXTRA_TEXT);
            if ("text/plain".equals(source.getType()) && value != null && !EventDraft.hasOverride(value)
                    && value.length() <= 2000 && !value.trim().isEmpty()) {
                sharedDraft = value.trim();
                if (active == null) notice("配对后可编辑分享的文字。");
                return;
            }
        } catch (RuntimeException invalid) { /* Refuse malformed extras. */ }
        notice("仅接收 2000 字符以内的纯文本。");
    }

    private void reviewIncoming() {
        String draft = sharedDraft;
        if (draft == null || snapshot == null || (popup != null && popup.isShowing())) return;
        sharedDraft = null;
        if (!Client.canEdit(snapshot)) {notice("只读连接无法导入分享的文字。");return;}
        LinearLayout form = cardContainer();
        text(form,"文字来自其他应用。请检查内容并删除隐私信息。选好用途后仍需确认。",14,muted);
        EditText edit = field(form,"分享的文字",2000);
        edit.setText(draft);
        form.addView(btn("作为待办",fog,() -> {
            String title = edit.getText().toString().trim();
            if (title.isEmpty() || title.length()>240) {edit.setError("请输入 1 至 240 个字符");return;}
            popup.dismiss();
            create(false,title,null);
        }));
        if (snapshot.optJSONArray("workers").length()>0) {
            form.addView(new Space(this),1,dp(8));
            form.addView(btn("作为新对话草稿",amber,() -> {
                popup.dismiss();
                page=1; thread=0; scroll.scrollTo(0,0); draw();
                compose(edit.getText().toString(),false);
            }));
        }
        dialog("收到分享",form,null);
    }

    @Override protected void onResume() {
        super.onResume();
        if (active != null && (popup == null || !popup.isShowing())) refresh();
        ui.postDelayed(poll,15000);
    }
    @Override protected void onPause() {
        ui.removeCallbacks(poll);
        super.onPause();
    }
    @Override protected void onDestroy() {
        if (popup != null) popup.dismiss();
        io.shutdown();
        super.onDestroy();
    }

    private void login() {
        stopService(new Intent(this, AlertService.class));
        if (popup != null) popup.dismiss();
        sharedDraft = null;
        active = null;
        snapshot = null;
        page = 0;
        shownPage = -1;
        thread = 0;
        tools.removeAllViews();
        panel.removeAllViews();
        tabs.removeAllViews();
        tabs.setVisibility(View.GONE);
        status.setText("个人助理  ·  仅通过你的 Tailscale 私网连接");
        text(panel,"连接你的电脑",27,ink);
        text(panel,"手机和电脑加入同一个 Tailscale 私网，在电脑上运行以下命令。",15,muted);
        TextView command = text(panel,"contextdock personal --remote",14,ink);
        command.setTypeface(Typeface.MONOSPACE);
        command.setTextIsSelectable(true);
        LinearLayout l = card(panel);
        text(l,"电脑终端显示的 HTTPS 网址",15,ink);
        EditText address = field(l,"https://my-pc.example.ts.net:8443",170);
        address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        text(l,"10 位一次性配对码",15,ink);
        EditText code = field(l,"保留开头的 0",10);
        code.setInputType(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_VARIATION_PASSWORD);
        text(l,"先核对完整域名。配对后能查看和编辑此空间的记录。",13,muted);
        l.addView(btn("配对这台手机",amber,() -> {
            String pin = code.getText().toString();
            if (!pin.matches("[0-9]{10}")) { code.setError("请填满 10 位"); return; }
            Client client;
            try { client = new Client(address.getText().toString()); }
            catch (IllegalArgumentException ex) { address.setError("请使用电脑上的完整 Tailscale HTTPS 网址"); return; }
            code.setText("");
            run(() -> {client.pair(pin); return null;}, value -> {
                active = client;
                connected();
                refresh();
            });
        }));
        text(panel,"凭证仅保存在内存中。进程被系统关闭后，需要使用新码。",14,muted);
    }

    private void configureTools(boolean editable) {
        tools.removeAllViews();
        if (editable) toolbarAction("搜索",R.drawable.search,this::search);
        toolbarAction("刷新",R.drawable.refresh,this::refresh);
        toolbarAction("设置",R.drawable.settings,this::settings);
        tabs.setVisibility(editable ? View.VISIBLE : View.GONE);
    }

    private void connected() {
        configureTools(false);
        panel.removeAllViews();
        text(panel,"正在同步个人空间…",16,muted);
    }

    interface Work { JSONObject run() throws Exception; }
    interface Result { void accept(JSONObject value) throws Exception; }

    private void run(Work job, Result result) {
        run(job,result,() -> {});
    }

    private void run(Work job, Result result, Runnable settled) {
        if (busy) return;
        busy = true;
        status.setText("正在连接电脑…");
        io.submit(() -> {
            try {
                JSONObject value = job.run();
                ui.post(() -> {
                    busy = false;
                    if (isDestroyed() || isFinishing()) return;
                    settled.run();
                    try { result.accept(value); }
                    catch (Exception e) { failed(e); }
                });
            } catch (Exception e) {
                ui.post(() -> {
                    busy = false;
                    if (isDestroyed() || isFinishing()) return;
                    settled.run();
                    failed(e);
                });
            }
        });
    }

    // An offline desktop must not erase the draft or generate a second request ID on retry.
    private void awaiting(AlertDialog dialog, String progress, Work job, Result result) {
        if (busy) return;
        Button submit=dialog.getButton(AlertDialog.BUTTON_POSITIVE);
        CharSequence label=submit.getText();
        submit.setEnabled(false);
        submit.setText(progress);
        run(job,result,() -> {
            submit.setText(label);
            submit.setEnabled(true);
        });
    }

    private void failed(Exception e) {
        int code = e instanceof Client.Error ? ((Client.Error)e).code : 0;
        String reason = "请求未确认，请核对网络、私网和电脑服务，再刷新查看。";
        if (code == 401 || code == 410) {
            login();
            reason = "配对码或会话已失效，请使用新的配对码。";
        } else if (code == 403) reason = "只读连接无法修改数据。";
        else if (code == 409) reason = "未提交。请刷新后重新检查内容、版本和执行器状态。";
        else if (code == 429) reason = "尝试过多，请等待一分钟。";
        else if (code == 404) reason = "请确认电脑运行的是 personal --remote。";
        status.setText(reason);
        notice(reason);
    }

    private void refresh() {
        Client client = active;
        if (client == null || busy) return;
        run(client::get, data -> {
            if (client == active) applySnapshot(data);
        });
    }

    // Background reads share the serial transport but never block navigation or dismiss a draft.
    private void backgroundRead() {
        Client client = active;
        io.submit(() -> {
            try {
                JSONObject data=client.get();
                ui.post(() -> {
                    if (!canRefresh(client)) return;
                    try { applySnapshot(data); }
                    catch (Exception e) { failed(e); }
                });
            } catch (Exception e) {
                ui.post(() -> { if (canRefresh(client)) failed(e); });
            }
        });
    }

    private boolean canRefresh(Client client) {
        return active==client && !isDestroyed() && !isFinishing() && !busy
            && (popup==null || !popup.isShowing());
    }

    private void applySnapshot(JSONObject data) throws Exception {
        // Client.get() reuses the exact object on a 304 response.
        if (snapshot==data && page==shownPage && thread==shownThread && LocalDate.now().equals(shownDate)) {
            showStatus();
        } else {
            data.getJSONArray("threads");
            data.getJSONArray("todos");
            data.getJSONArray("memories");
            data.getJSONArray("workers");
            data.getJSONArray("plans");
            Instant.parse(data.getJSONObject("phone").getString("expires_at"));
            if (Client.canEdit(snapshot) != Client.canEdit(data)) configureTools(Client.canEdit(data));
            snapshot = data;
            draw();
        }
        reviewIncoming();
    }

    private void showStatus() {
        status.setText((Client.canEdit(snapshot) ? "" : "只读  ·  ")
            + (snapshot.optBoolean("isolated") ? "个人空间" : snapshot.optString("project"))
            + "  ·  " + snapshot.optJSONArray("workers").length() + " 个助手在线  ·  "
            + (AlertService.running ? "已开启提醒" : "同步正常"));
    }

    private void draw() {
        if (snapshot == null || active == null) return;
        showStatus();
        boolean editable = Client.canEdit(snapshot);
        if (!editable) page=1;
        boolean changed=shownPage!=page || shownThread!=thread;
        if (changed) historyExpanded=false;
        shownPage=page;
        shownThread=thread;
        shownDate=LocalDate.now();
        tabs.removeAllViews();
        for (int i = 0; editable && i < pages.length; i++) {
            if (i==4 && snapshot.optJSONArray("goals")==null) continue;
            int target = i;
            boolean selected = page == i;
            Button tab = btn(pages[i],selected ? amber : paper,() -> {
                page = target; thread = 0; scroll.scrollTo(0,0); draw();
            });
            tab.setSelected(selected);
            tab.setTextSize(13);
            tab.setTextColor(selected ? brand : muted);
            tab.setPadding(dp(2),dp(6),dp(2),dp(6));
            tab.setCompoundDrawablesWithIntrinsicBounds(0,pageIcons[i],0,0);
            tab.setCompoundDrawableTintList(ColorStateList.valueOf(selected ? brand : muted));
            tab.setCompoundDrawablePadding(dp(3));
            tabs.addView(tab,weight());
        }
        panel.removeAllViews();
        try {
            if (page == 0) todos();
            else if (page == 1) chats();
            else if (page == 2) plans();
            else if (page == 4) goals();
            else memories();
            enterPage(changed);
        } catch (Exception error) { failed(error); }
    }

    private void change(String op, Work args) {
        Client client = active;
        run(() -> client.post(op,args.run()), data -> refresh());
    }

    private void reviewWatch(Watch watch) {
        Client client=active;
        run(() -> watch.detail(client), data -> {
            if (active!=client || !Client.canEdit(snapshot)) return;
            showStatus();
            LinearLayout form=cardContainer();
            text(form,watch.intent,19,ink);
            text(form,watch.expectation,16,ink);
            text(form,watch.prompt(),15,sage);
            text(form,"核对时间  "+localTime(watch.checkAt),14,muted);
            JSONArray evidence=data.getJSONArray("evidence");
            for (int i=0; i<evidence.length(); i++) {
                JSONObject item=evidence.getJSONObject(i);
                String relation=item.optString("reason");
                if (!relation.equals("linked") && !relation.equals("changed")) continue;
                String kind=item.optString("type");
                String label=kind.equals("goal")?"目标步骤":kind.equals("memory")?"记忆":"答复";
                LinearLayout source=card(form);
                text(source,label+" #"+item.getLong("id")+(relation.equals("changed")?" · 已更新":""),14,muted);
                text(source,item.optString("answer",item.optString("text")),15,ink);
            }
            text(form,"标为已处理只结束这条关注。编辑和完整依据请看网页版。",14,muted);
            AlertDialog ask=dialog("持续关注",form,"已处理");
            form.addView(btn("一小时后再核对",fog,() -> {
                ask.dismiss();
                change("watch_act",() -> watch.action(true,Instant.now()));
            }));
            ask.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
                ask.dismiss();
                change("watch_act",() -> watch.action(false,Instant.now()));
            });
        });
    }

    private void todos() throws Exception {
        JSONArray todos = snapshot.getJSONArray("todos");
        int open = 0;
        for (int i=0; i<todos.length(); i++) if (!todos.getJSONObject(i).getBoolean("done")) open++;
        text(panel,LocalDate.now().format(DateTimeFormatter.ofPattern("M月d日"))+"  ·  今天",24,ink);
        text(panel,open+" 项待完成  ·  "+scheduledCount()+" 项预约待执行",14,muted);
        Watch watch=Watch.first(snapshot);
        if (watch!=null) {
            LinearLayout cue=card(panel);
            text(cue,"持续关注  ·  "+when(watch.checkAt.toString()),14,sage);
            TextView title=text(cue,watch.intent,17,ink);
            title.setTypeface(Typeface.DEFAULT_BOLD);
            title.setMaxLines(2);
            title.setEllipsize(android.text.TextUtils.TruncateAt.END);
            text(cue,watch.prompt(),15,muted);
            cue.addView(btn("查看依据",fog,() -> reviewWatch(watch)));
        }
        JSONArray threads=snapshot.getJSONArray("threads");
        if (threads.length()>0) {
            JSONObject recent=threads.getJSONObject(0);
            for (int i=0;i<threads.length();i++) {
                JSONObject item=threads.getJSONObject(i);
                if (AgentChoice.activity(item.getJSONArray("turns"))==AgentChoice.Activity.INTERRUPTED) {
                    recent=item;break;
                }
            }
            conversationRow(recent);
            panel.addView(new Space(this),1,dp(8));
        }
        if (snapshot.getJSONArray("workers").length()>0) {
            panel.addView(btn("＋ 新对话",amber,() -> compose("",false)));
            panel.addView(new Space(this),1,dp(8));
        }
        LinearLayout choices = box(true);
        choices.addView(btn("＋ 添加待办",fog,() -> create(false,"",null)),weight());
        choices.addView(new Space(this),dp(10),1);
        choices.addView(btn("导入 .ics",fog,this::pickEvent));
        panel.addView(choices);
        if (todos.length() == 0) text(panel,"还没有待办，先添加一件事。",15,muted);
        for (int i=0; i<todos.length(); i++) {
            JSONObject item = todos.getJSONObject(i);
            boolean done = item.getBoolean("done");
            LinearLayout row = card(panel);
            CheckBox check = new CheckBox(this);
            check.setText(item.getString("title"));
            check.setTextSize(17);
            check.setTextColor(done ? muted : ink);
            check.setChecked(done);
            check.setOnClickListener(v -> {
                check.setChecked(done);
                if (!busy) change("set_done", () -> new JSONObject().put("item_id",item.getLong("id")).put("done",!done));
            });
            row.addView(check);
            String due = item.isNull("due_at") ? null : item.getString("due_at");
            if (due != null) text(row,when(due),14,muted);
            String title = item.getString("title");
            LinearLayout actions = box(true);
            actions.addView(btn("分享",fog,() -> share(title,null)),weight());
            if (due != null) {
                actions.addView(new Space(this),dp(6),1);
                actions.addView(btn("加到日历",fog,() -> share(title,due)),weight());
            }
            actions.addView(btn("删除",paper,() -> {
                LinearLayout msg = cardContainer();
                text(msg,title,17,ink);
                text(msg,"删除后将停止提醒。系统日历中的副本需要单独删除。",14,muted);
                AlertDialog ask = dialog("删除这条待办？",msg,"删除");
                ask.getButton(-1).setOnClickListener(v -> {
                    ask.dismiss();
                    change("remove",() -> new JSONObject().put("item_id",item.getLong("id")));
                });
            }),weight());
            row.addView(actions);
        }
    }

    /** System choosers receive only the fields reviewed in this dialog. */
    private void share(String value, String due) {
        boolean calendar = due != null;
        LinearLayout form = cardContainer();
        text(form,calendar ? "会把下面的标题和时间交给日历应用。请在日历里检查并保存。"
            : "只分享下方文字，请先移除隐私信息，再选择接收应用。",14,muted);
        EditText content = field(form,"分享内容",Math.max(8000,value.length()));
        content.setText(value);
        if (calendar) text(form,localTime(Instant.parse(due))+" 起，30 分钟",16,ink);
        AlertDialog confirm = dialog(calendar?"添加到日历":"系统分享",form,"选择应用");
        confirm.getButton(-1).setOnClickListener(v -> {
            String edited = content.getText().toString().trim();
            if (edited.isEmpty()) {content.setError("请先输入内容");return;}
            Intent out;
            if (calendar) {
                long millis = Instant.parse(due).toEpochMilli();
                out = new Intent(Intent.ACTION_INSERT,CalendarContract.Events.CONTENT_URI)
                    .putExtra(CalendarContract.Events.TITLE,edited)
                    .putExtra(CalendarContract.EXTRA_EVENT_BEGIN_TIME,millis)
                    .putExtra(CalendarContract.EXTRA_EVENT_END_TIME,millis+1800000L);
            } else {
                out = new Intent(Intent.ACTION_SEND).setType("text/plain")
                    .putExtra(Intent.EXTRA_TEXT,edited);
            }
            try {
                startActivity(Intent.createChooser(out,calendar?"选择日历应用":"分享文字"));
                confirm.dismiss();
            } catch (RuntimeException unavailable) {notice("未找到可用的应用。");}
        });
    }

    private void pickEvent() {
        try {
            Intent pick = new Intent(Intent.ACTION_OPEN_DOCUMENT)
                .addCategory(Intent.CATEGORY_OPENABLE).setType("text/calendar");
            startActivityForResult(pick,PICK_EVENT);
        } catch (RuntimeException unavailable) {notice("无法打开文件选择器。");}
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request,result,data);
        if (request!=PICK_EVENT || result!=RESULT_OK || data==null || active==null || busy) return;
        if (!Client.canEdit(snapshot)) return;
        Uri uri = data.getData();
        if (uri==null || !"content".equals(uri.getScheme())) {notice("请选择日历文件。");return;}
        Client session = active;
        busy = true;
        status.setText("正在本机读取日历文件…");
        io.submit(() -> {
            EventDraft event;
            try (InputStream input = getContentResolver().openInputStream(uri)) {
                event = EventDraft.read(input,ZoneId.systemDefault());
            } catch (Exception invalid) {event = null;}
            EventDraft draft = event;
            ui.post(() -> {
                busy = false;
                if (isDestroyed() || isFinishing() || active!=session) return;
                draw();
                if (draft==null) {
                    notice("请选择不超过 64 KiB、仅含一项定时且不重复活动的 UTF-8 日历文件。");
                    return;
                }
                create(false,draft.title,draft.start);
            });
        });
    }

    private interface Selected { void set(Instant value); }

    private void pickTime(Instant initial, Selected chosen) {
        ZoneId zone=ZoneId.systemDefault();
        ZonedDateTime seed = (initial==null ? Instant.now().plusSeconds(600) : initial).atZone(zone);
        DatePickerDialog date = new DatePickerDialog(this,(d,y,m,day) ->
            new TimePickerDialog(this,(t,h,min) -> {
                try {chosen.set(Timing.instant(LocalDateTime.of(y,m+1,day,h,min),zone));}
                catch (DateTimeException invalid) {notice("这个时间处在时区切换点，请换一个时间。");}
            },seed.getHour(),seed.getMinute(),true).show(),
            seed.getYear(),seed.getMonthValue()-1,seed.getDayOfMonth());
        date.getDatePicker().setMinDate(System.currentTimeMillis());
        date.show();
    }

    private String localTime(Instant at) {
        return at.atZone(ZoneId.systemDefault()).format(
            DateTimeFormatter.ofPattern("yyyy年M月d日 HH:mm:ss XXX"));
    }

    private void create(boolean memory, String draft, Instant imported) {
        if (!Client.canEdit(snapshot)) {notice("只读连接无法保存待办或记忆。");return;}
        LinearLayout form = cardContainer();
        EditText value = field(form,memory?"输入想保存的偏好":"例如  订周末车票",memory?500:240);
        value.setText(draft);
        Instant[] due = {imported};
        if (!memory) {
            String label = "设置提醒时间（选填）";
            Button time = btn(imported==null ? label : localTime(imported),fog,() -> {});
            time.setOnClickListener(v -> pickTime(due[0],at -> {
                due[0]=at;
                time.setText(localTime(at));
            }));
            form.addView(time);
            form.addView(btn("清除时间",paper,() -> {due[0]=null;time.setText(label);}));
        }
        text(form,"仅保存到电脑。有编辑权限的设备都可查看，请勿填写密钥。",14,muted);
        HashMap<String,String> attempts=new HashMap<>();
        AlertDialog dialog = dialog(memory?"新增记忆":"添加待办",form,"保存");
        dialog.getButton(-1).setOnClickListener(v -> {
            String input=value.getText().toString().trim();
            if (input.isEmpty()) {value.setError("请先输入内容"); return;}
            if (due[0]!=null && !due[0].isAfter(Instant.now())) {notice("请选择未来的提醒时间"); return;}
            Client client=active;
            Instant at=due[0];
            String requestId=attempts.computeIfAbsent(at+"\n"+input, ignored -> key());
            awaiting(dialog,"正在保存…",() -> {
                JSONObject args=new JSONObject().put("request_id",requestId);
                if (memory) return client.post("remember",args.put("body",input));
                return client.post("add",args.put("title",input).put("due_at",at==null?JSONObject.NULL:at.toString()));
            },reply -> {
                if (client!=active) return;
                if (dialog.isShowing() && popup==dialog) {
                    if (!input.equals(value.getText().toString().trim()) || !java.util.Objects.equals(at,due[0])) {
                        showStatus();
                        notice("上次提交的内容已保存。新的修改仍在草稿中。");
                        return;
                    }
                    dialog.dismiss();
                    page=memory?3:0; thread=0;
                }
                refresh();
            });
        });
    }

    private void memories() throws Exception {
        text(panel,"我的记忆",25,ink);
        text(panel,"对话中只附上你勾选的内容。",15,muted);
        panel.addView(btn("＋ 保存一条记忆",amber,() -> create(true,"",null)));
        JSONArray all=snapshot.getJSONArray("memories");
        if (all.length()==0) text(panel,"还没有保存的记忆。",15,muted);
        for(int i=0;i<all.length();i++){
            JSONObject memory=all.getJSONObject(i);
            LinearLayout row=card(panel);
            text(row,memory.getString("body"),17,ink);
            row.addView(btn("删除",fog,() -> {
                LinearLayout msg=cardContainer();
                text(msg,"将删除这条记忆的全部版本。已分享的历史副本仍会保留。",15,muted);
                AlertDialog dialog=dialog("删除这条记忆？",msg,"删除");
                dialog.getButton(-1).setOnClickListener(v -> {
                    dialog.dismiss();
                    change("forget",() -> Client.forgetRequest(memory));
                });
            }));
        }
    }

    private void search() {
        if (snapshot==null || !snapshot.has("goals")) {notice("搜索需要电脑端 1.0 或更高版本。");return;}
        LinearLayout form=cardContainer();
        EditText query=field(form,"搜索对话、待办、目标和记忆",200);
        text(form,"仅在这台电脑的个人空间中查找，最多显示 30 项。",14,muted);
        AlertDialog ask=dialog("搜索记录",form,"搜索");
        ask.getButton(-1).setOnClickListener(v -> {
            String needle=query.getText().toString().trim();
            if (needle.isEmpty()) {query.setError("请输入关键词");return;}
            ask.dismiss();
            Client client=active;
            run(() -> client.post("recall",new JSONObject().put("query",needle)),reply -> {
                draw();
                LinearLayout results=cardContainer();
                JSONArray matches=reply.getJSONArray("matches");
                if (matches.length()==0) text(results,"没有符合条件的记录。",16,muted);
                for (int i=0; i<matches.length(); i++) {
                    JSONObject hit=matches.getJSONObject(i);
                    String type;
                    switch (hit.getString("kind")) {
                        case "goal": type="目标";break;
                        case "memory": type="记忆";break;
                        case "todo": type="待办";break;
                        default: type="对话 · "+hit.optString("agent");
                    }
                    LinearLayout row=card(results);
                    text(row,type,14,ink);
                    text(row,hit.getString("text"),16,ink);
                    if (!hit.isNull("answer")) text(row,hit.getString("answer"),16,muted);
                }
                dialog("搜索结果 · "+matches.length(),results,null);
            });
        });
    }

    private void goals() throws Exception {
        JSONArray all=snapshot.getJSONArray("goals");
        JSONArray todos=snapshot.getJSONArray("todos");
        JSONArray runs=snapshot.getJSONArray("runs");
        boolean online=snapshot.getJSONArray("workers").length()>0;
        HashMap<Long,JSONObject> items=new HashMap<>(), latest=new HashMap<>();
        for (int i=0; i<todos.length(); i++) {
            JSONObject item=todos.getJSONObject(i);
            items.put(item.getLong("id"),item);
        }
        for (int i=0; i<runs.length(); i++) {
            JSONObject run=runs.getJSONObject(i);
            latest.put(run.getLong("item_id"),run);
        }
        text(panel,"我的目标",24,ink);
        panel.addView(btn("＋ 新建目标",amber,this::newGoal));
        text(panel,"每一步也是待办。收到答复后请检查结果，再勾选完成。",14,muted);
        for (int i=0; i<all.length(); i++) {
            JSONObject goal=all.getJSONObject(i);
            long goalId=goal.getLong("id");
            String title=goal.getString("title");
            LinearLayout row=card(panel);
            text(row,title,19,ink);
            text(row,"已完成 "+goal.getInt("done")+" / "+goal.getInt("total")+" 步",14,ink);
            JSONArray steps=goal.getJSONArray("items");
            for (int j=0; j<steps.length(); j++) {
                long id=steps.getLong(j);
                JSONObject item=items.get(id);
                if (item==null) continue;
                String name=item.getString("title");
                boolean done=item.getBoolean("done");
                CheckBox mark=new CheckBox(this);
                mark.setText(name);
                mark.setTextColor(done?muted:ink);
                mark.setChecked(done);
                mark.setOnClickListener(v -> {
                    mark.setChecked(done);
                    if (!busy) change("set_done",() -> new JSONObject().put("item_id",id).put("done",!done));
                });
                row.addView(mark);
                JSONObject last=latest.get(id);
                String state=last==null?"":last.optString("status");
                boolean pending="open".equals(state)||"claimed".equals(state);
                LinearLayout actions=box(true);
                JSONObject step=new JSONObject().put("goal_id",goalId).put("item_id",id);
                if (online && !done && !pending) {
                    actions.addView(btn("请助理处理",fog,() -> {
                        thread=0;
                        compose("请协助完成以下步骤，给出可核对的结果。\n目标："+title+"\n步骤："+name,false,step);
                    }),weight());
                }
                if (last!=null) actions.addView(btn(pending?"处理中…":"查看记录",paper,
                    () -> history(step)),weight());
                row.addView(actions);
            }
            row.addView(btn("归档目标",paper,() -> {
                LinearLayout prompt=cardContainer();
                text(prompt,title,17,ink);
                text(prompt,"归档后目标将被隐藏，待办和提醒仍保留。关联的未发送预约将无法执行。",14,muted);
                AlertDialog ask=dialog("归档目标？",prompt,"确认归档");
                ask.getButton(-1).setOnClickListener(v -> {
                    ask.dismiss();
                    change("archive",() -> new JSONObject().put("goal_id",goalId));
                });
            }));
        }
    }

    private void history(JSONObject step) {
        Client client=active;
        run(() -> client.post("step_runs",step),reply -> {
            draw();
            LinearLayout form=cardContainer();
            JSONArray runs=reply.getJSONArray("runs");
            if (runs.length()==0) text(form,"还没有记录。",16,muted);
            for (int i=0; i<runs.length(); i++) {
                JSONObject task=runs.getJSONObject(i);
                LinearLayout row=card(form);
                text(row,task.getString("agent")+" · #"+task.getLong("task_id"),14,ink);
                text(row,task.getString("text"),16,ink);
                String status=task.getString("status");
                String fallback="open".equals(status)||"claimed".equals(status)?"处理中…":"未收到答复。";
                text(row,task.isNull("answer")?fallback:task.getString("answer"),16,muted);
            }
            dialog("最近的执行记录",form,null);
        });
    }

    private void newGoal() {
        LinearLayout form=cardContainer();
        EditText title=field(form,"目标名称",240);
        EditText lines=field(form,"每行一个步骤，最多 12 步",3000);
        lines.setMinLines(4);
        lines.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        text(form,"保存后按行创建待办，不会自动发送给模型。",14,muted);
        AlertDialog ask=dialog("新建目标",form,"保存目标");
        ask.getButton(-1).setOnClickListener(v -> {
            String name=title.getText().toString().trim();
            if (name.isEmpty()) {title.setError("请输入目标名称");return;}
            ArrayList<String> steps=new ArrayList<>();
            HashSet<String> seen=new HashSet<>();
            for (String line : lines.getText().toString().split("\\r?\\n")) {
                String step=line.trim();
                if (step.isEmpty()) continue;
                if (step.length()>240 || !seen.add(step)) {
                    lines.setError("步骤不可重复，每步最多 240 字符");return;
                }
                steps.add(step);
            }
            if (steps.isEmpty() || steps.size()>12) {lines.setError("请填写 1 至 12 个步骤");return;}
            ask.dismiss();
            change("goal",() -> {
                JSONArray list=new JSONArray();
                for (String step : steps) list.put(new JSONObject().put("title",step).put("due_at",JSONObject.NULL));
                return new JSONObject().put("title",name).put("steps",list).put("request_id",key());
            });
        });
    }

    private Instant expiry() {
        return Instant.parse(snapshot.optJSONObject("phone").optString("expires_at"));
    }

    private int scheduledCount() {
        if (snapshot==null) return 0;
        int count=0;
        JSONArray list=snapshot.optJSONArray("plans");
        for (int i=0; i<list.length(); i++)
            if ("scheduled".equals(list.optJSONObject(i).optString("status"))) count++;
        return count;
    }

    private void plans() throws Exception {
        JSONArray plans=snapshot.getJSONArray("plans");
        text(panel,"预约发送  ·  "+scheduledCount()+" 项待执行",23,ink);
        text(panel,"仅本次设备会话有效，截止 "+localTime(expiry())+"。请保持电脑和执行器在线。",14,muted);
        if (snapshot.getJSONArray("workers").length()>0)
            panel.addView(btn("＋ 新建预约",amber,() -> compose("",true)));
        else text(panel,"执行器上线后可新建预约。",15,muted);
        if (plans.length()==0) text(panel,"新建预约，或在任意对话中选择定时发送。",15,muted);
        for (int i=0; i<plans.length(); i++) {
            JSONObject plan=plans.getJSONObject(i);
            String state=plan.getString("status");
            String title=plan.getString("title");
            String time=localTime(Instant.parse(plan.getString("run_at")));
            String agent=AgentChoice.label(plan.getString("agent"),plan.getString("engine"),
                plan.isNull("model")?null:plan.getString("model"));
            LinearLayout row=card(panel);
            String label;
            switch (state) {
                case "scheduled": label="等待发送"; break;
                case "cancelled": label="已取消"; break;
                case "dispatched": label="已派单"; break;
                case "needs_review": label="未发送 · 需要重新预览"; break;
                default: label="未知状态";
            }
            TextView detail = text(row,label+"  ·  "+time,14,ink);
            if ("needs_review".equals(state)) detail.setTypeface(Typeface.DEFAULT_BOLD);
            text(row,title,17,ink);
            text(row,agent,14,muted);
            if ("scheduled".equals(state) || "needs_review".equals(state)) {
                boolean waiting="scheduled".equals(state);
                if (!waiting) text(row,"内容、执行器或时间条件有变化。请重新起草并预览。",14,muted);
                String action=waiting?"取消预约":"忽略";
                row.addView(btn(action,fog,() -> {
                    LinearLayout message=cardContainer();
                    text(message,title,17,ink);
                    text(message,time,15,muted);
                    if (waiting) text(message,"已经派发的任务无法撤回。",14,muted);
                    AlertDialog cancel=dialog(action+"？",message,"确认"+action);
                    cancel.getButton(-1).setOnClickListener(v -> {
                        cancel.dismiss();
                        change("cancel",() -> new JSONObject().put("plan_id",plan.getString("id")));
                    });
                }));
            } else if ("dispatched".equals(state)) {
                long id=plan.getLong("thread_id");
                row.addView(btn("查看对话",fog,() -> {
                    openThread(id);
                }));
            }
        }
    }

    @SuppressWarnings("deprecation")
    @Override public void onBackPressed() {
        if (page==1 && thread!=0 && active!=null) openThread(0);
        else super.onBackPressed();
    }

    private void openThread(long id) {
        page=1;
        thread=id;
        scroll.scrollTo(0,0);
        draw();
    }

    private void conversationRow(JSONObject item) throws Exception {
        JSONArray turns=item.getJSONArray("turns");
        if (turns.length()==0) return;
        JSONObject last=turns.getJSONObject(turns.length()-1);
        long id=item.getLong("id");
        String title=item.getString("title");
        String state=last.getString("agent")+"  ·  "+AgentChoice.progress(last);
        if (!last.isNull("answer")) state+="  ·  #"+last.getLong("task_id");
        String snippet=last.isNull("answer")?(turns.length()>1?last.getString("text"):""):last.getString("answer");
        AgentChoice.Activity group=AgentChoice.activity(turns);
        int color=group==AgentChoice.Activity.READY?sage:group==AgentChoice.Activity.WAITING?muted:alert;
        LinearLayout row=card(panel);
        row.setBackground(new RippleDrawable(ColorStateList.valueOf((ink&0xffffff)|0x18000000),
            outlined(paper,14,line),null));
        LinearLayout head=box(true);
        TextView status=text(head,state,14,color);
        status.setTypeface(Typeface.DEFAULT_BOLD);
        status.setLayoutParams(weight());
        text(head,"›",19,muted).setPadding(dp(10),0,0,0);
        row.addView(head);
        TextView question=text(row,title,17,ink);
        question.setTypeface(Typeface.DEFAULT_BOLD);
        question.setPadding(0,0,0,dp(4));
        question.setMaxLines(2);
        question.setEllipsize(android.text.TextUtils.TruncateAt.END);
        if (!snippet.isEmpty()) {
            TextView summary=text(row,snippet,15,muted);
            summary.setMaxLines(2);
            summary.setEllipsize(android.text.TextUtils.TruncateAt.END);
            summary.setPadding(0,0,0,dp(4));
        }
        row.setFocusable(true);
        row.setDescendantFocusability(ViewGroup.FOCUS_BLOCK_DESCENDANTS);
        row.setContentDescription("打开对话，"+title+"，"+state);
        row.setOnClickListener(v -> { if (!busy) openThread(id); });
    }

    private void turnCard(JSONObject turn) throws Exception {
        LinearLayout row=card(panel);
        text(row,turn.getString("text"),16,ink).setTypeface(Typeface.DEFAULT_BOLD);
        String answer=turn.isNull("answer")?null:turn.getString("answer");
        String status=turn.getString("agent")+"  ·  "+AgentChoice.progress(turn)+"  ·  #"+turn.getLong("task_id");
        text(row,status,14,answer==null?muted:sage);
        if (answer!=null) {
            text(row,answer,17,ink).setTextIsSelectable(true);
            row.addView(btn("分享答复",paper,() -> share(answer,null)));
        }
    }

    private void chats() throws Exception {
        JSONArray all=snapshot.getJSONArray("threads");
        boolean online=snapshot.getJSONArray("workers").length()>0;
        if (thread==0) {
            text(panel,"对话",24,ink);
            if (!Client.canEdit(snapshot)) {
                text(panel,"只读连接仅显示近期对话。待办、预约、记忆和目标不可见。可在设置中开启任务完成提醒。",15,muted);
                if (all.length()==0) text(panel,"暂无近期对话。",15,muted);
            } else if (online) {
                panel.addView(btn("＋ 新对话",amber,() -> compose("",false)));
                if (all.length()==0) text(panel,"从一个问题开始。还可以请不同的助手接着做。",15,muted);
            } else text(panel,"还没有助手在线。请在电脑上启动助手，连接后就能发消息。",15,muted);
            for (AgentChoice.Activity group : AgentChoice.Activity.values()) {
                ArrayList<JSONObject> matches=new ArrayList<>();
                for (int i=0;i<all.length();i++) {
                    JSONObject item=all.getJSONObject(i);
                    if (AgentChoice.activity(item.getJSONArray("turns"))==group) matches.add(item);
                }
                if (matches.isEmpty()) continue;
                TextView header=text(panel,group.title+"  ·  "+matches.size(),15,muted);
                header.setPadding(dp(2),dp(20),0,0);
                if (Build.VERSION.SDK_INT>=28) header.setAccessibilityHeading(true);
                for (JSONObject item:matches) conversationRow(item);
            }
            return;
        }
        JSONObject current=null;
        for (int i=0;i<all.length();i++) {
            JSONObject item=all.getJSONObject(i);
            if (item.getLong("id")==thread) current=item;
        }
        if (current==null) {openThread(0);return;}
        panel.addView(btn("← 所有对话",paper,() -> openThread(0)));
        JSONArray turns=current.getJSONArray("turns");
        int count=turns.length();
        if (count==0) return;
        if (count>1) {
            panel.addView(new Space(this),1,dp(8));
            panel.addView(btn(historyExpanded?"收起更早的对话":"更早的对话（"+(count-1)+"）",fog,() -> {
                historyExpanded=!historyExpanded;
                draw();
            }));
            if (historyExpanded) for (int i=0;i<count-1;i++) turnCard(turns.getJSONObject(i));
        }
        JSONObject last=turns.getJSONObject(count-1);
        turnCard(last);
        if (!Client.canEdit(snapshot)) return;
        AgentChoice.Activity activity=AgentChoice.activity(turns);
        if (activity==AgentChoice.Activity.WAITING) {
            text(panel,"收到答复后可以继续提问。",15,muted);
            return;
        }
        if (!online) {
            text(panel,"请在电脑上启动助手，连接后可以继续提问。",15,muted);
            return;
        }
        panel.addView(new Space(this),1,dp(6));
        String previousAgent=last.getString("agent");
        if (activity==AgentChoice.Activity.INTERRUPTED) {
            String original=last.getString("text");
            text(panel,"请先核对电脑上的执行记录，再选择是否重试。",15,alert);
            panel.addView(btn("用原问题重新起草",amber,() -> compose(original,false,null,previousAgent)));
        } else {
            panel.addView(btn("继续提问",amber,() -> compose("",false,null,previousAgent)));
        }
    }

    private void compose(String draft, boolean scheduled) {
        compose(draft,scheduled,null);
    }

    private ArrayList<Long> selectedIds(ArrayList<CheckBox> boxes, JSONArray memories) {
        ArrayList<Long> ids=new ArrayList<>();
        for (int i=0;i<boxes.size();i++) if (boxes.get(i).isChecked())
            ids.add(memories.optJSONObject(i).optLong("id"));
        return ids;
    }

    private void compose(String draft, boolean scheduled, JSONObject step) {
        compose(draft,scheduled,step,null);
    }

    private void compose(String draft, boolean scheduled, JSONObject step, String previousAgent) {
        if (!Client.canEdit(snapshot)) return;
        JSONArray workers=snapshot.optJSONArray("workers");
        if (workers==null || workers.length()==0) {notice("请先在电脑上启动助手。");return;}
        JSONArray memories=snapshot.optJSONArray("memories");
        LinearLayout form=cardContainer();
        EditText text=field(form,"想让我帮你做什么？",2000);
        text.setText(draft);
        ArrayList<String> names=new ArrayList<>();
        int preferred=-1;
        for(int i=0;i<workers.length();i++) {
            JSONObject w=workers.optJSONObject(i);
            if (w.optString("name").equals(previousAgent)) preferred=i;
            names.add(AgentChoice.label(w.optString("name"),w.optString("engine"),AgentChoice.modelOf(w)));
        }
        if (previousAgent!=null && preferred<0) {
            // Never silently send an existing conversation to another provider.
            text(form,"上一位助手已离线，请重新选择。",14,alert);
            preferred=names.size();
            names.add("请选择助手");
        }
        Spinner selector=new Spinner(this);
        selector.setPrompt("选择助手");
        selector.setAdapter(new ArrayAdapter<String>(this,android.R.layout.simple_spinner_dropdown_item,names) {
            private TextView wrap(View view) {
                TextView label=(TextView)view;
                label.setSingleLine(false);
                label.setMinHeight(dp(48));
                if (label.getLayoutParams()!=null) label.getLayoutParams().height=ViewGroup.LayoutParams.WRAP_CONTENT;
                return label;
            }
            @Override public View getView(int index, View recycled, ViewGroup parent) {
                return wrap(super.getView(index,recycled,parent));
            }
            @Override public View getDropDownView(int index, View recycled, ViewGroup parent) {
                return wrap(super.getDropDownView(index,recycled,parent));
            }
        });
        if (preferred>=0) selector.setSelection(preferred);
        selector.setMinimumHeight(dp(48));
        form.addView(selector);
        CheckBox delayed=new CheckBox(this);
        delayed.setText("定时发送");
        delayed.setTextColor(ink);
        delayed.setChecked(scheduled);
        form.addView(delayed);
        Instant[] runAt={null};
        LinearLayout timing=box(false);
        Button choose=btn("选择发送时间",fog,() -> {});
        choose.setOnClickListener(v -> {
            if (!busy) pickTime(runAt[0],at -> {
                runAt[0]=at;
                choose.setText(localTime(at));
            });
        });
        timing.addView(choose);
        text(timing,"最多提前 7 天，且须早于会话到期时间 "+localTime(expiry())+"。",14,muted);
        timing.setVisibility(scheduled?View.VISIBLE:View.GONE);
        form.addView(timing);
        delayed.setOnCheckedChangeListener((box,on) -> timing.setVisibility(on?View.VISIBLE:View.GONE));
        ArrayList<CheckBox> boxes=new ArrayList<>();
        if (memories.length()>0) {
            LinearLayout list=box(false);
            list.setVisibility(View.GONE);
            Button include=btn("附上记忆（0）",fog,() -> {});
            include.setOnClickListener(view -> {
                boolean open=list.getVisibility()!=View.VISIBLE;
                list.setVisibility(open?View.VISIBLE:View.GONE);
                include.setText((open?"收起记忆":"附上记忆")+"（"+selectedIds(boxes,memories).size()+"）");
            });
            form.addView(include);
            form.addView(list);
            for (int i=0;i<memories.length();i++) {
                CheckBox box=new CheckBox(this);
                box.setText(memories.optJSONObject(i).optString("body"));
                box.setTextColor(ink);
                box.setMinHeight(dp(48));
                box.setOnCheckedChangeListener((view,on) -> {
                    int count=selectedIds(boxes,memories).size();
                    if (count>20) {
                        view.setChecked(false);
                        notice("一次最多选 20 条记忆。");
                        count=20;
                    }
                    include.setText("收起记忆（"+count+"）");
                });
                list.addView(box);
                boxes.add(box);
            }
        }
        AlertDialog dialog=dialog(thread==0?"新对话":"继续提问",form,"预览");
        dialog.getButton(-1).setOnClickListener(v -> {
            String input=text.getText().toString().trim();
            if(input.isEmpty()){text.setError("请先输入问题");return;}
            Instant at=delayed.isChecked()?runAt[0]:null;
            if (delayed.isChecked() && (at==null || !Timing.allowed(at,Instant.now(),expiry()))) {
                notice("请选择未来 7 天内且早于会话截止的时间。");return;
            }
            ArrayList<Long> ids=selectedIds(boxes,memories);
            if(ids.size()>20){notice("一次最多选 20 条记忆。");return;}
            JSONObject worker=workers.optJSONObject(selector.getSelectedItemPosition());
            if (worker==null) {notice("请先选择助手。");return;}
            AgentChoice choice=new AgentChoice(worker,input,ids,at);
            Client client=active;
            long previous=thread;
            JSONObject body;
            try {body=choice.question(previous,step);}
            catch (org.json.JSONException e) {notice("无法生成预览，请检查内容。");return;}
            awaiting(dialog,"正在预览…",() -> client.post("preview",body),review -> {
                if (client!=active) return;
                showStatus();
                if (!dialog.isShowing() || popup!=dialog) return;
                // Keep the editable form until the response matches the current choices.
                if (thread!=previous || delayed.isChecked()!=(at!=null)
                    || !choice.current(review,workers.optJSONObject(selector.getSelectedItemPosition()),
                        text.getText().toString().trim(),selectedIds(boxes,memories),
                        delayed.isChecked()?runAt[0]:null)) {
                    notice("草稿或执行器有变化，请重新预览。");return;
                }
                LinearLayout confirm=cardContainer();
                text(confirm,choice.label(review),14,ink);
                text(confirm,choice.disclosure(),14,muted);
                text(confirm,at==null?"立即发送":"定时发送 · "+localTime(at),17,ink);
                if (step!=null) text(confirm,"结果将关联至原目标步骤，完成状态由你确认。",14,muted);
                text(confirm,review.getString("title"),18,ink);
                text(confirm,review.getString("body"),15,ink);
                text(confirm,"确认后才会派单。上述内容和答复将保存在电脑上，配对设备和相应项目的成员可见。",14,muted);
                if (at!=null) text(confirm,"届时电脑将自动派单一次。断开配对或退出电脑服务会取消预约。关闭手机应用不会取消。内容变化或迟到超过 1 分钟时暂停。",14,muted);
                dialog.dismiss();
                AlertDialog send=dialog(at==null?"确认发送内容":"确认预约内容",confirm,at==null?"确认发送":"确认预约");
                Button edit=send.getButton(-2);
                edit.setText("返回修改");
                edit.setOnClickListener(v2 -> {
                    if (busy) return;
                    send.dismiss();
                    popup=dialog;
                    dialog.show();
                });
                String requestId=key();
                send.getButton(-1).setOnClickListener(click -> {
                    if (at!=null && !Timing.allowed(at,Instant.now(),expiry())) {
                        notice("发送时间已失效，请重新选择并预览。");return;
                    }
                    awaiting(send,"正在提交…",() -> client.approve(body,review,requestId,at),reply -> {
                        send.dismiss();
                        if (at==null) {
                            thread=reply.getLong("thread_id");
                            page=1;
                        } else {
                            page=2;thread=0;scroll.scrollTo(0,0);
                            notice("已预约 "+localTime(at));
                        }
                        refresh();
                    });
                });
            });
        });
    }

    private LinearLayout cardContainer() {
        LinearLayout body=box(false);
        body.setPadding(dp(20),dp(8),dp(20),dp(6));
        return body;
    }

    private AlertDialog dialog(String title, LinearLayout form, String confirm) {
        ScrollView container=new ScrollView(this);
        container.addView(form);
        AlertDialog.Builder builder=new AlertDialog.Builder(this).setTitle(title)
            .setView(container).setNegativeButton("取消",null);
        if(confirm!=null) builder.setPositiveButton(confirm,null);
        popup=builder.create();
        popup.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        popup.show();
        popup.getButton(AlertDialog.BUTTON_NEGATIVE).setTextColor(muted);
        if (confirm != null) {
            Button primary = popup.getButton(AlertDialog.BUTTON_POSITIVE);
            primary.setTextColor(brand);
            primary.setTypeface(Typeface.DEFAULT_BOLD);
            pressFeedback(primary);
            primary.setMinHeight(dp(48));
            primary.setBackground(new RippleDrawable(ColorStateList.valueOf(0x18141519),
                fill(amber,10),null));
            primary.setPadding(dp(16),dp(8),dp(16),dp(8));
        }
        return popup;
    }

    private void settings() {
        LinearLayout form=cardContainer();
        Client client=active;
        text(form,client.endpoint.origin,14,ink);
        if(snapshot!=null) text(form,"会话到期  "+when(snapshot.optJSONObject("phone").optString("expires_at")),14,muted);
        String events=Client.canEdit(snapshot)?"对话完成、待办到期和预约异常":"对话完成状态";
        text(form,"开启后每 30 秒通过私网检查一次"+events+"，系统会显示持续通知。会消耗流量和电量。移除任务、系统限制或服务关闭会停止提醒。",15,muted);
        form.addView(btn(AlertService.running?"停止提醒":"开启系统提醒",fog,() -> {
            popup.dismiss();
            if(AlertService.running) {
                stopService(new Intent(this,AlertService.class));
            } else if(Build.VERSION.SDK_INT>=33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                    !=PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS},79);
            } else startAlerts();
            ui.postDelayed(() -> {if(!isDestroyed()&&active!=null)draw();},600);
        }));
        text(form,"断开会撤销这台手机的会话并取消待发送的预约。重新连接需要新的配对码。",14,muted);
        form.addView(btn("断开此设备",ink,() -> {
            popup.dismiss();
            LinearLayout msg=cardContainer();
            text(msg,"将撤销本机配对，并取消本次会话的 "+scheduledCount()+" 项待执行预约。若电脑离线，请检查预约状态。",15,ink);
            AlertDialog confirm=dialog("断开此设备？",msg,"确认断开");
            confirm.getButton(-1).setOnClickListener(v -> disconnect(client));
        }));
        dialog("连接与通知",form,null);
    }

    private void disconnect(Client client) {
        login();
        run(() -> {
            try { client.disconnect(); return new JSONObject(); }
            catch (Exception offline) { return null; }
        },reply -> {
            login();
            notice(reply != null ? "已断开" : "本机已退出，电脑未确认。预约可能仍会发送，请重启电脑服务撤销。");
        });
    }

    private void startAlerts(){
        if(active==null)return;
        NotificationManager manager=getSystemService(NotificationManager.class);
        if(!manager.areNotificationsEnabled()){notice("请在系统设置中允许通知。");return;}
        try {startForegroundService(new Intent(this,AlertService.class));}
        catch(RuntimeException denied){notice("系统未允许启动提醒。");}
    }

    @Override public void onRequestPermissionsResult(int code,String[] permissions,int[] grants) {
        super.onRequestPermissionsResult(code,permissions,grants);
        if(code==79 && grants.length>0 && grants[0]==PackageManager.PERMISSION_GRANTED)startAlerts();
        else notice("未开启通知。");
    }
}
