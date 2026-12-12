package io.github.yangjiashu.contextdock;

import android.app.*;
import android.content.Intent;
import android.os.IBinder;
import java.time.Instant;
import java.util.concurrent.*;

/** User-started, visible sync. Never restart automatically or retain credentials on disk. */
public final class AlertService extends Service {
    static volatile boolean running;
    private static final String STATUS="sync", ALERTS="updates";
    private final ScheduledExecutorService io=Executors.newSingleThreadScheduledExecutor();
    private final Changes changes=new Changes();
    private NotificationManager manager;
    private Client client;
    private int next=80;

    private Notification.Builder base(String channel) {
        Intent open=new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent show=PendingIntent.getActivity(this,0,open,PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this,channel).setSmallIcon(R.drawable.status)
            .setContentIntent(show).setColor(getColor(R.color.amber)).setVisibility(Notification.VISIBILITY_PRIVATE);
    }

    private Notification status(String text) {
        Intent off=new Intent(this,AlertService.class).setAction("STOP");
        PendingIntent stop=PendingIntent.getService(this,1,off,PendingIntent.FLAG_IMMUTABLE);
        return base(STATUS).setContentTitle("ContextDock · 私网提醒").setContentText(text)
            .setOnlyAlertOnce(true).setOngoing(true)
            .addAction(new Notification.Action.Builder(null,"停止提醒",stop).build()).build();
    }

    @Override public int onStartCommand(Intent intent,int flags,int id) {
        if (intent==null || "STOP".equals(intent.getAction()) || MainActivity.active==null) {
            stopSelf();
            return START_NOT_STICKY;
        }
        if (running) return START_NOT_STICKY;
        manager=getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel(STATUS,"同步状态",NotificationManager.IMPORTANCE_LOW));
        manager.createNotificationChannel(new NotificationChannel(ALERTS,"对话完成和待办提醒",NotificationManager.IMPORTANCE_DEFAULT));
        client=MainActivity.active;
        try {
            startForeground(23,status("正在连接电脑…"));
            running=true;
            io.scheduleWithFixedDelay(this::poll,0,30,TimeUnit.SECONDS);
        } catch (RuntimeException denied) {stopSelf();}
        return START_NOT_STICKY;
    }

    private void poll() {
        if (!running || client!=MainActivity.active) {stopSelf();return;}
        try {
            for (String message : changes.accept(client.get(),Instant.now())) {
                if (io.isShutdown() || client!=MainActivity.active) return;
                manager.notify(next++,base(ALERTS).setContentTitle("ContextDock")
                    .setContentText(message).setAutoCancel(true).build());
            }
            if (!io.isShutdown()) manager.notify(23,status("每 30 秒检查一次对话和待办"));
        } catch (Client.Error error) {
            if (error.code==401 || error.code==410) stopSelf();
            else offline();
        } catch (Exception failure) {offline();}
    }
    private void offline() {
        if (!io.isShutdown()) manager.notify(23,status("暂时连不上电脑，稍后重试"));
    }
    @Override public void onTimeout(int startId,int type) {stopSelf();}
    @Override public IBinder onBind(Intent intent) {return null;}
    @Override public void onDestroy() {
        running=false;
        io.shutdownNow();
        stopForeground(STOP_FOREGROUND_REMOVE);
        super.onDestroy();
    }
}
