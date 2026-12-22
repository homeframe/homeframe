- **A cleaner first run (#296):** the add-on offers the Homeframe integration
  to Home Assistant only once it is installed there (asked again on each
  reconnect and every 15 minutes), so Home Assistant no longer logs "Cannot
  find integration homeframe" on every add-on start. Inside Home Assistant,
  a signed-out admin says "Reload this page" instead of linking to a sign-in
  page Home Assistant refuses. Add a screen starts with "Enter the code on
  the screen", then any screen showing a code; the network list is folded
  under "Found on your network (N)", and cards no longer move while they
  arrive. The pairing form names each control on its own. A fresh install's
  screens no longer log errors for a missing volume, weather entity,
  calendar list or media server: those are empty answers now. Home warns
  when Home Assistant's location and time zone look left at onboarding's
  defaults while the house is elsewhere.
