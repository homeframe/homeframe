package app.homeframe.tablet.voice

import android.media.MediaRecorder

/**
 * Which capture the tablet's microphone uses (#328): the wake word's own tuning, or,
 * while a realtime conversation has it, voice-communication capture, the one Android
 * applies its echo canceller to (as the intercom's, Intercom.kt).
 */
object MicCapture {
    fun source(conversation: Boolean): Int =
        if (conversation) MediaRecorder.AudioSource.VOICE_COMMUNICATION else MediaRecorder.AudioSource.VOICE_RECOGNITION
}
