- **A browser screen shows as online in the API (#395):** a screen paired by
  code in a browser said `online: false` while its board was up. With no app
  or agent behind it, its page checking in now counts, as the Screens list and
  `/healthz` already did.
