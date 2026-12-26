- **Realtime voice no longer talks to itself (#328):** a screen never sends
  its own answer back to the AI, so a tablet without echo cancellation stops
  hearing itself and replying in a loop. Where the microphone cancels the
  echo you can still talk over the answer; each screen has a Talk over
  answers choice (Automatic, On, Off). Turning things on or off gets a short
  "Lights on." instead of a chatty reply, and "it's dark in here" just turns
  on the lights. The Android app uses the device's echo canceller during a
  conversation.
