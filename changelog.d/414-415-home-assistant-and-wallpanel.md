- **The admin inside Home Assistant keeps saving (#414):** after about 12
  hours every change could be refused with "CSRF token missing or invalid".
  The same could happen behind a sign-in proxy.
- **WallPanel gets its board back after a quick restart (#415):** Homeframe now
  notices that its page is gone, where before it had to catch the tablet offline.
- **A new screen link made on `localhost` (#415)** uses the server's address on
  your network, where it can be told.
