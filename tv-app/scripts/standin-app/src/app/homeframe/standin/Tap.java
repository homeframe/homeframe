package app.homeframe.standin;

import android.app.Activity;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.os.Bundle;
import android.service.notification.StatusBarNotification;
import android.util.Log;

/** The show's notification chosen: its own PendingIntent sent, as the TV's notification list does. */
public class Tap extends Activity {
    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        for (StatusBarNotification n : getSystemService(NotificationManager.class).getActiveNotifications()) {
            try { n.getNotification().contentIntent.send(); Log.i("StandinShow", "notification chosen"); }
            catch (PendingIntent.CanceledException e) { Log.w("StandinShow", "tap", e); }
        }
        finish();
    }
}
