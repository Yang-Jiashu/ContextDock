package io.github.yangjiashu.contextdock;

import android.Manifest;
import android.app.*;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.*;
import android.text.InputFilter;
import android.text.InputType;
import android.view.*;
import android.widget.*;
import java.time.*;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.UUID;
import java.util.concurrent.*;
import org.json.JSONArray;
import org.json.JSONObject;

/** Single-device, one-session client. All networking is off the Android main thread. */
public final class MainActivity extends Activity {
    private static final int PINE = 0xff153a35, INK = 0xff192f2a, MUTE = 0xff526b60;
    private static final int LIGHT = 0xffe6f0e9, GOLD = 0xffffd278, PAPER = 0xfff6f7f2;
    static volatile Client active;
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final Handler ui = new Handler(Looper.getMainLooper());
    private LinearLayout panel, tabs, tools;
    private ScrollView scroll;
    private TextView status;
    private JSONObject snapshot;
    private long thread;
    private int page;
    private boolean busy;
    private AlertDialog popup;
    private final String[] pages = {"待办", "对话", "记忆"};
    private final Runnable poll = new Runnable() {
        public void run() {
            if (active != null && !busy && (popup == null || !popup.isShowing())) refresh();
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
        l.setBackground(fill(Color.WHITE, 18));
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
    private Button btn(String value, int color, Runnable action) {
        Button b = new Button(this);
        b.setAllCaps(false);
        b.setText(value);
        b.setTextSize(15);
        b.setTextColor(color == PINE ? Color.WHITE : PINE);
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        b.setMinHeight(dp(48));
        b.setBackground(fill(color,12));
        b.setPadding(dp(8),dp(8),dp(8),dp(8));
        b.setStateListAnimator(null);
        b.setOnClickListener(v -> { if (!busy) action.run(); });
        return b;
    }
    private EditText field(LinearLayout l, String hint, int max) {
        EditText input = new EditText(this);
        input.setHint(hint);
        input.setTextColor(INK);
        input.setHintTextColor(MUTE);
        input.setTextSize(16);
        input.setSaveEnabled(false);
        input.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
        input.setFilters(new InputFilter[]{new InputFilter.LengthFilter(max)});
        input.setMinHeight(dp(50));
        input.setMaxLines(6);
        l.addView(input);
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
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        LinearLayout root = box(false);
        root.setBackgroundColor(PINE);
        if (Build.VERSION.SDK_INT >= 35) {
            root.setOnApplyWindowInsetsListener((v,insets) -> {
                android.graphics.Insets edges = insets.getInsets(
                    WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                v.setPadding(edges.left,edges.top,edges.right,edges.bottom);
                return insets;
            });
        }
        LinearLayout header = box(true);
        header.setPadding(dp(16),dp(10),dp(10),dp(10));
        root.addView(header);
        text(header,"ContextDock",21,Color.WHITE).setLayoutParams(weight());
        tools = box(true);
        header.addView(tools);
        status = text(root,"",13,GOLD);
        status.setPadding(dp(16),0,dp(12),dp(12));
        scroll = new ScrollView(this);
        scroll.setBackgroundColor(PAPER);
        panel = box(false);
        panel.setPadding(dp(16),dp(12),dp(16),dp(25));
        scroll.addView(panel);
        root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        tabs = box(true);
        tabs.setPadding(dp(8),dp(6),dp(8),dp(6));
        tabs.setBackgroundColor(Color.WHITE);
        root.addView(tabs);
        setContentView(root);
        if (active == null) login();
        else connected();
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
        active = null;
        snapshot = null;
        page = 0;
        thread = 0;
        tools.removeAllViews();
        panel.removeAllViews();
        tabs.removeAllViews();
        tabs.setVisibility(View.GONE);
        status.setText("个人助理  ·  仅通过你的 Tailscale 私网连接");
        text(panel,"连接你的电脑",27,INK);
        text(panel,"手机和电脑加入同一个 Tailscale 私网，在电脑上运行以下命令。",15,MUTE);
        text(panel,"contextdock personal --remote",15,PINE).setTextIsSelectable(true);
        LinearLayout l = card(panel);
        text(l,"电脑终端显示的 HTTPS 网址",15,INK);
        EditText address = field(l,"https://my-pc.example.ts.net:8443",170);
        address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        text(l,"10 位一次性配对码",15,INK);
        EditText code = field(l,"保留开头的 0",10);
        code.setInputType(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_VARIATION_PASSWORD);
        text(l,"先核对完整域名。配对后能查看和编辑此空间的记录。",13,MUTE);
        l.addView(btn("配对这台手机",PINE,() -> {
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
        text(panel,"凭证仅保存在内存中。进程被系统关闭后，需要使用新码。",14,MUTE);
    }

    private void connected() {
        tools.removeAllViews();
        tools.addView(btn("刷新",PINE,this::refresh));
        tools.addView(btn("设置",PINE,this::settings));
        tabs.setVisibility(View.VISIBLE);
        panel.removeAllViews();
        text(panel,"正在同步个人空间…",16,MUTE);
    }

    interface Work { JSONObject run() throws Exception; }
    interface Result { void accept(JSONObject value) throws Exception; }

    private void run(Work job, Result result) {
        if (busy) return;
        busy = true;
        status.setText("正在连接电脑…");
        io.submit(() -> {
            try {
                JSONObject value = job.run();
                ui.post(() -> {
                    busy = false;
                    if (isDestroyed() || isFinishing()) return;
                    try { result.accept(value); }
                    catch (Exception e) { failed(e); }
                });
            } catch (Exception e) {
                ui.post(() -> {busy = false; if (!isDestroyed() && !isFinishing()) failed(e);});
            }
        });
    }

    private void failed(Exception e) {
        int code = e instanceof Client.Error ? ((Client.Error)e).code : 0;
        String reason = "请求未确认，请核对网络、私网和电脑服务，再刷新查看。";
        if (code == 401 || code == 410) {
            login();
            reason = "配对码或会话已失效，请使用新的配对码。";
        } else if (code == 409) reason = "未提交。请检查内容、执行器状态和预览有效期。";
        else if (code == 429) reason = "尝试过多，请等待一分钟。";
        else if (code == 404) reason = "请确认电脑运行的是 personal --remote。";
        status.setText(reason);
        notice(reason);
    }

    private void refresh() {
        Client client = active;
        if (client == null || busy) return;
        run(client::get, data -> {
            if (client != active) return;
            data.getJSONArray("threads");
            data.getJSONArray("todos");
            data.getJSONArray("memories");
            data.getJSONArray("workers");
            snapshot = data;
            draw();
        });
    }

    private void draw() {
        if (snapshot == null || active == null) return;
        status.setText((snapshot.optBoolean("isolated") ? "个人空间" : snapshot.optString("project"))
            + "  ·  " + snapshot.optJSONArray("workers").length() + " 个执行器在线  ·  "
            + (AlertService.running ? "已开启提醒" : "同步正常"));
        tabs.removeAllViews();
        for (int i = 0; i < pages.length; i++) {
            int target = i;
            tabs.addView(btn(pages[i], page == i ? LIGHT : Color.WHITE, () -> {
                page = target; thread = 0; scroll.scrollTo(0,0); draw();
            }),weight());
        }
        panel.removeAllViews();
        try {
            if (page == 0) todos();
            else if (page == 1) chats();
            else memories();
        } catch (Exception error) { failed(error); }
    }

    private void change(String op, Work args) {
        Client client = active;
        run(() -> client.post(op,args.run()), data -> refresh());
    }

    private void todos() throws Exception {
        JSONArray todos = snapshot.getJSONArray("todos");
        text(panel,LocalDate.now().format(DateTimeFormatter.ofPattern("M月d日"))+"  ·  你的安排",24,INK);
        panel.addView(btn("＋ 添加待办",PINE,() -> create(false)));
        if (todos.length() == 0) text(panel,"还没有待办，先添加一件事。",15,MUTE);
        for (int i=0; i<todos.length(); i++) {
            JSONObject item = todos.getJSONObject(i);
            boolean done = item.getBoolean("done");
            LinearLayout row = card(panel);
            CheckBox check = new CheckBox(this);
            check.setText(item.getString("title"));
            check.setTextSize(17);
            check.setTextColor(done ? MUTE : INK);
            check.setChecked(done);
            check.setOnClickListener(v -> {
                check.setChecked(done);
                if (!busy) change("set_done", () -> new JSONObject().put("item_id",item.getLong("id")).put("done",!done));
            });
            row.addView(check);
            if (!item.isNull("due_at")) text(row,when(item.getString("due_at")),14,MUTE);
        }
    }

    private void create(boolean memory) {
        LinearLayout form = cardContainer();
        EditText value = field(form,memory?"输入想保存的偏好":"例如  订周末车票",memory?500:240);
        ZonedDateTime[] due = {null};
        if (!memory) {
            Button time = btn("设置提醒时间（选填）",LIGHT,() -> {});
            time.setOnClickListener(v -> {
                ZonedDateTime now = ZonedDateTime.now();
                new DatePickerDialog(this,(d,y,m,day) ->
                    new TimePickerDialog(this,(t,h,min) -> {
                        due[0]=ZonedDateTime.of(y,m+1,day,h,min,0,0,ZoneId.systemDefault());
                        time.setText(when(due[0].toInstant().toString()));
                    },now.getHour(),now.getMinute(),true).show(),
                    now.getYear(),now.getMonthValue()-1,now.getDayOfMonth()).show();
            });
            form.addView(time);
        }
        text(form,"仅保存到电脑。所有配对设备都可查看，请勿填写密钥。",14,MUTE);
        AlertDialog dialog = dialog(memory?"新增记忆":"添加待办",form,"保存");
        dialog.getButton(-1).setOnClickListener(v -> {
            String input=value.getText().toString().trim();
            if (input.isEmpty()) {value.setError("请先输入内容"); return;}
            if (due[0]!=null && !due[0].toInstant().isAfter(Instant.now())) {notice("请选择未来的提醒时间"); return;}
            dialog.dismiss();
            change(memory?"remember":"add",() -> {
                JSONObject args=new JSONObject().put("request_id",key());
                if (memory) return args.put("body",input);
                return args.put("title",input).put("due_at",due[0]==null?JSONObject.NULL:due[0].toInstant().toString());
            });
        });
    }

    private void memories() throws Exception {
        text(panel,"我的记忆",25,INK);
        text(panel,"对话中只附上你勾选的内容。",15,MUTE);
        panel.addView(btn("＋ 保存一条记忆",PINE,() -> create(true)));
        JSONArray all=snapshot.getJSONArray("memories");
        if (all.length()==0) text(panel,"还没有保存的记忆。",15,MUTE);
        for(int i=0;i<all.length();i++){
            JSONObject memory=all.getJSONObject(i);
            LinearLayout row=card(panel);
            text(row,memory.getString("body"),17,INK);
            row.addView(btn("删除",LIGHT,() -> {
                LinearLayout msg=cardContainer();
                text(msg,"删除记忆不会删除已经分享的历史副本。",15,MUTE);
                AlertDialog dialog=dialog("删除这条记忆？",msg,"删除");
                dialog.getButton(-1).setOnClickListener(v -> {
                    dialog.dismiss();
                    change("forget",() -> new JSONObject().put("memory_id",memory.getLong("id")));
                });
            }));
        }
    }

    private void chats() throws Exception {
        JSONArray all=snapshot.getJSONArray("threads");
        JSONArray workers=snapshot.getJSONArray("workers");
        text(panel,thread==0?"最近对话":"对话详情",24,INK);
        if (thread!=0) panel.addView(btn("← 返回列表",LIGHT,() -> {thread=0;draw();}));
        if (workers.length()==0) {
            text(panel,"电脑上还没有在线的执行器。启动个人助理时可加 --worker codex、--worker claude 或 --worker ollama。",15,MUTE);
        }
        JSONObject current=null;
        for (int i=0;i<all.length();i++) {
            JSONObject item=all.getJSONObject(i);
            long id=item.getLong("id");
            if (id==thread) current=item;
        }
        if (thread!=0 && current==null) {thread=0;draw();return;}
        if (workers.length()>0) panel.addView(btn(thread==0?"＋ 新对话":"继续提问",PINE,this::compose));
        if (current!=null) {
            JSONArray turns=current.getJSONArray("turns");
            for(int i=0;i<turns.length();i++) {
                JSONObject turn=turns.getJSONObject(i);
                LinearLayout row=card(panel);
                text(row,"我  ·  #"+turn.getLong("task_id"),13,MUTE);
                text(row,turn.getString("text"),16,INK);
                text(row,turn.getString("agent"),14,PINE);
                String status=turn.getString("status");
                String pending=status.equals("claimed")?"正在处理…":status.equals("open")?"等待接单…":"请求已停止或过期。";
                text(row,turn.isNull("answer")?pending:turn.getString("answer"),17,INK);
            }
        } else {
            if (all.length()==0) text(panel,"还没有对话。",15,MUTE);
            for (int i=0;i<all.length();i++) {
                JSONObject item=all.getJSONObject(i);
                long id=item.getLong("id");
                LinearLayout row=card(panel);
                row.addView(btn(item.getString("title")+"  →",Color.WHITE,() -> {
                    thread=id;scroll.scrollTo(0,0);draw();
                }));
                JSONArray turns=item.getJSONArray("turns");
                JSONObject last=turns.getJSONObject(turns.length()-1);
                text(row,last.getString("agent")+"  ·  "+turns.length()+" 轮",13,MUTE);
            }
        }
    }

    private void compose(){
        JSONArray workers=snapshot.optJSONArray("workers");
        JSONArray memories=snapshot.optJSONArray("memories");
        LinearLayout form=cardContainer();
        EditText text=field(form,"想让我帮你做什么？",2000);
        ArrayList<String> names=new ArrayList<>();
        for(int i=0;i<workers.length();i++) {
            JSONObject w=workers.optJSONObject(i);
            names.add(w.optString("name")+" · "+w.optString("engine"));
        }
        Spinner selector=new Spinner(this);
        selector.setAdapter(new ArrayAdapter<>(this,android.R.layout.simple_spinner_dropdown_item,names));
        form.addView(selector);
        ArrayList<CheckBox> boxes=new ArrayList<>();
        if(memories.length()>0) text(form,"仅本次附上已选记忆",14,MUTE);
        for(int i=0;i<memories.length();i++){
            CheckBox box=new CheckBox(this);
            box.setText(memories.optJSONObject(i).optString("body"));
            box.setTextColor(INK);
            form.addView(box);
            boxes.add(box);
        }
        AlertDialog dialog=dialog(thread==0?"新对话":"继续提问",form,"预览");
        dialog.getButton(-1).setOnClickListener(v -> {
            String input=text.getText().toString().trim();
            if(input.isEmpty()){text.setError("请先输入问题");return;}
            JSONArray ids=new JSONArray();
            for(int i=0;i<boxes.size();i++) if(boxes.get(i).isChecked())
                ids.put(memories.optJSONObject(i).optLong("id"));
            if(ids.length()>20){notice("一次最多选 20 条记忆。");return;}
            String agent=workers.optJSONObject(selector.getSelectedItemPosition()).optString("name");
            Client client=active;
            long previous=thread;
            JSONObject body=new JSONObject();
            dialog.dismiss();
            run(() -> client.post("preview",body.put("text",input).put("agent",agent)
                .put("thread_id",previous==0?JSONObject.NULL:previous)
                .put("memory_ids",ids).put("lang","zh")),review -> {
                draw();
                LinearLayout confirm=cardContainer();
                String model=review.isNull("model")?"":" · "+review.optString("model");
                text(confirm,agent+" · "+review.getString("engine")+model,14,PINE);
                text(confirm,review.getString("title"),18,INK);
                text(confirm,review.getString("body"),15,INK);
                text(confirm,"确认后才调用模型，可能计费。上述内容和答复将保存在电脑上，配对设备和相应项目的成员可见。",14,MUTE);
                body.put("request_id",key()).put("digest",review.getString("digest"));
                AlertDialog send=dialog("确认发送内容",confirm,"确认发送");
                send.getButton(-1).setOnClickListener(click -> {
                    send.dismiss();
                    run(() -> client.post("send",body),reply -> {
                        thread=reply.getLong("thread_id");
                        page=1;refresh();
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
        return popup;
    }

    private void settings() {
        LinearLayout form=cardContainer();
        Client client=active;
        text(form,client.endpoint.origin,14,PINE);
        if(snapshot!=null) text(form,"会话到期  "+when(snapshot.optJSONObject("phone").optString("expires_at")),14,MUTE);
        text(form,"开启后每 30 秒通过私网检查一次对话完成和待办到期，系统会显示持续通知。会消耗流量和电量。移除任务、系统限制或服务关闭会停止提醒。",15,MUTE);
        form.addView(btn(AlertService.running?"停止提醒":"开启系统提醒",LIGHT,() -> {
            popup.dismiss();
            if(AlertService.running) {
                stopService(new Intent(this,AlertService.class));
            } else if(Build.VERSION.SDK_INT>=33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                    !=PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS},79);
            } else startAlerts();
            ui.postDelayed(() -> {if(!isDestroyed()&&active!=null)draw();},600);
        }));
        text(form,"断开会撤销这台手机的会话。重新连接需要新的配对码。",14,MUTE);
        form.addView(btn("断开此设备",PINE,() -> {
            popup.dismiss();
            login();
            run(() -> {
                try { client.disconnect(); return new JSONObject(); }
                catch (Exception offline) { return null; }
            },reply -> {
                login();
                notice(reply != null ? "已断开" : "本机已退出，但电脑未确认。重启电脑上的服务可撤销会话。");
            });
        }));
        dialog("连接与通知",form,null);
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
