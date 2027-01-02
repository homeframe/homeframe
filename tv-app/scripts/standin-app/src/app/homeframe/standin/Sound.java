package app.homeframe.standin;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.media.AudioAttributes;
import android.media.AudioFocusRequest;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioTrack;
import android.media.session.MediaSession;
import android.media.session.PlaybackState;
import android.os.IBinder;
import android.util.Log;

/** The show's sound: a looped tone, with audio focus, and (not in `rude`) a media session. */
public class Sound extends Service {
    private AudioTrack track;
    private MediaSession session;
    private AudioFocusRequest focus;

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public int onStartCommand(Intent intent, int flags, int id) {
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("sound", "Playing", NotificationManager.IMPORTANCE_LOW));
        startForeground(8, new Notification.Builder(this, "sound").setSmallIcon(android.R.drawable.ic_media_play).setContentTitle("A show").build());
        String mode = intent == null ? "polite" : intent.getStringExtra("mode");
        AudioAttributes what = new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
            .setContentType(AudioAttributes.CONTENT_TYPE_MOVIE).build();
        if (track == null) {
            int rate = 44100;
            short[] tone = new short[rate];
            for (int i = 0; i < rate; i++) tone[i] = (short) (2000 * Math.sin(2 * Math.PI * 220 * i / rate));
            track = new AudioTrack(what, new AudioFormat.Builder().setSampleRate(rate).setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build(), tone.length * 2, AudioTrack.MODE_STATIC, AudioManager.AUDIO_SESSION_ID_GENERATE);
            track.write(tone, 0, tone.length);
            track.setLoopPoints(0, tone.length, -1);
        }
        if (focus == null) focus = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN).setAudioAttributes(what)
            .setOnAudioFocusChangeListener(change -> { Log.i("StandinShow", "focus " + change); if (change < 0) pause(); }).build();
        getSystemService(AudioManager.class).requestAudioFocus(focus);
        if (!"rude".equals(mode) && session == null) {
            session = new MediaSession(this, "A show");
            session.setCallback(new MediaSession.Callback() {
                @Override public void onPause() { pause(); }
                @Override public void onStop() { pause(); }
                @Override public void onPlay() { play(); }
            });
            session.setActive(true);
        }
        play();
        return START_NOT_STICKY;
    }

    private void play() { track.play(); say(PlaybackState.STATE_PLAYING); }
    private void pause() { if (track != null) track.pause(); say(PlaybackState.STATE_PAUSED); }

    private void say(int state) {
        Log.i("StandinShow", state == PlaybackState.STATE_PLAYING ? "sound on" : "sound off");
        if (session != null) session.setPlaybackState(new PlaybackState.Builder().setState(state, 0, 1f)
            .setActions(PlaybackState.ACTION_PLAY | PlaybackState.ACTION_PAUSE | PlaybackState.ACTION_STOP).build());
    }

    @Override public void onDestroy() {
        if (track != null) { track.release(); track = null; }
        if (session != null) session.release();
        getSystemService(AudioManager.class).abandonAudioFocusRequest(focus);
        Log.i("StandinShow", "sound off");
        super.onDestroy();
    }
}
