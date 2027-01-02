package app.homeframe.standin;

import android.app.Activity;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.PictureInPictureParams;
import android.content.Intent;
import android.graphics.Color;
import android.os.Bundle;
import android.util.Log;
import android.view.Gravity;
import android.widget.TextView;

/**
 * A show playing: a full screen picture and a tone (Sound). Its manners, by the `mode` extra:
 *   polite  (default) stops its sound when it leaves the screen, as streaming apps do
 *   rude    plays on behind other apps, with no media session: only audio focus reaches it
 *   session plays on behind other apps, with a media session, as music apps do
 *   pip     goes to picture-in-picture when Home is pressed, and plays on there
 * `notify` posts a notification that opens it, and closes it again; `tap` is that
 * notification chosen: its own PendingIntent, sent by the system as a tap sends it.
 */
public class Show extends Activity {
    private String mode = "polite";

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        TextView words = new TextView(this);
        words.setText("A show is playing");
        words.setTextSize(48);
        words.setTextColor(Color.WHITE);
        words.setGravity(Gravity.CENTER);
        words.setBackgroundColor(Color.rgb(20, 60, 90));
        setContentView(words);
        read(getIntent());
    }

    @Override protected void onNewIntent(Intent intent) { super.onNewIntent(intent); read(intent); }

    private void read(Intent intent) {
        if (intent.hasExtra("mode")) mode = intent.getStringExtra("mode");
        if (intent.getBooleanExtra("notify", false)) { post(); finish(); }
        if (intent.getBooleanExtra("tap", false)) { tap(); finish(); }
    }

    @Override protected void onStart() {
        super.onStart();
        if (isFinishing()) return;
        startForegroundService(new Intent(this, Sound.class).putExtra("mode", mode));
        Log.i("StandinShow", "on screen, " + mode);
    }

    @Override protected void onStop() {
        super.onStop();
        if (mode.equals("polite") || mode.equals("pip")) stopService(new Intent(this, Sound.class));
        Log.i("StandinShow", "off screen");
    }

    @Override protected void onUserLeaveHint() {
        if (mode.equals("pip")) Log.i("StandinShow", "pip " + enterPictureInPictureMode(new PictureInPictureParams.Builder().build()));
    }

    private void tap() {
        for (android.service.notification.StatusBarNotification n : getSystemService(NotificationManager.class).getActiveNotifications()) {
            try { n.getNotification().contentIntent.send(); } catch (PendingIntent.CanceledException e) { Log.w("StandinShow", "tap", e); }
        }
    }

    private void post() {
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("new", "New episodes", NotificationManager.IMPORTANCE_HIGH));
        nm.notify(7, new Notification.Builder(this, "new").setSmallIcon(android.R.drawable.ic_media_play)
            .setContentTitle("New episode").setContentText("A show")
            .setContentIntent(PendingIntent.getActivity(this, 0, new Intent(this, Show.class), PendingIntent.FLAG_IMMUTABLE)).build());
    }
}
