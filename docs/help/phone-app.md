# The Homeframe app on your phone

The Homeframe app has two uses. On a wall tablet it is the room's screen. On your own phone it can be **your personal app**: your own board, your day, your chores and messages to you, opened when you want it.

## Do you need it?

Optional. A phone's browser signed in to your account shows the same board (see [People](people.md)). The app adds notifications for messages to you, a home-screen widget with your next event, and a quick-settings tile such as **Goodnight**.

It is not a replacement for the Home Assistant app: it reads no sensors, and if Home Assistant knows whether you are home, that is what counts. If it does not, or you have no Home Assistant, this app can say so: see [Home or away](#home-or-away).

## What to install, and where

1. In Homeframe, give the person an account under **People → Accounts**, with a home board (and an away board if you like).
2. Install the Homeframe app on the phone. To get it from your own server, open **Screens → Add a screen → Download the app** and scan its QR code with the phone's camera (or open the link on the phone), then install the file. Android asks you to allow installs from the browser the first time. On its first screen, choose **As my personal app** (a phone offers it first).
3. The app finds your server and shows a code. In the Homeframe admin, open **Screens → Add a screen → Enter the code on the screen**, type it, choose **Someone's own app** and whose it is, and pair.
4. Allow notifications if you want messages to you as notifications.

The app is then listed under that person in **Accounts**.

## What it does

- **Your board**: your home board, or your away board while you are out. It opens where you left it.
- **Today and Your chores**: your next events from your own calendars, and the chores still on your list, with **Done**.
- **Messages to you**: a message that comes to your phone (not to the screens of the room you are in, unless it was sent to your phone or to both) shows as a notification. Tapping it opens your board and marks the message seen, so it leaves every screen at once.
- **How quickly**: with the app open, at once. For half an hour after you open or leave the app, it checks every minute or so (every few minutes after the first ten). After that, Android's job scheduler checks about every 15 minutes. There is no Google push service in the app. For notifications in seconds, link Home Assistant's app or ntfy to you under **People** (see [Messages](../MESSAGES.md)): a tap on those opens this app and marks the message seen too. **Send to the phone** there chooses which messages they bring: **Always**, **Only when away** (the default, so a message the room's screen already shows does not buzz your phone too) or **Only for urgent**. A message sent to your phone on purpose always comes.
- **Timers**: start one in the app and watch it count down on your lock screen or in your notifications. See [Timers](#timers).
- **Widgets**: long-press the home screen → Widgets → Homeframe:
  - **Next event**: your next event today.
  - **Your chores**: today's chores. Tap one to tick it off (tap again to undo); it shows ticked at once and on the wall within moments. Below them, **Up for grabs**: a chore for anyone, or one of someone who is away. Tap it to say you did it, and it's yours, with its points. Then **Pets**: each pet, and when and by whom it was last fed ("Fed 7:12 AM · Sam"). Tap a pet that isn't fed yet to mark it fed by you. A pet that is already fed for this meal can't be tapped there; to feed it twice or take a feeding back, use the board.
  - **Household**: who's home, any door, window or garage that's open, and your next event. A Kid's or a Guest's phone isn't told what's open.
  - **Favorites** (Android and iPhone): the favorites you pinned in the app, each a button. See below.
- **Your favorites without opening the app**: on Android, three ways. Add the **Favorites** widget and tap one to use it. Or choose a favorite for a quick settings tile in the app's [Settings](#settings), under **Favorites outside the app**. Or long-press the app icon, which shows your first two; Settings can put any of them on your home screen as an icon. Locks, doors, the garage, the alarm and anything that asks for a PIN stay in the app. The widget shows how things were when the app last checked, so something changed elsewhere can take up to 15 minutes to show there.
- **Quick add**: the **+** at the bottom of your board, or long-press the app icon → **Add to list**, **Add event**, **Add task** or **Add meal**. Type it and tap **Add**. The smart defaults: a list item goes to the shopping list (the one the meal plan shops to), an event to today, the next half hour, on your own calendar (People → the person → their calendars), a task to a to-do list that keeps due dates, due today (tap **Due** for another day or **No due date**), a meal to today's dinner. Tap any of them to change it; the app remembers the list and calendar you chose last. Only what your profile allows is offered: a Kid's phone adds to lists, not to calendars (see [Permissions](../PERMISSIONS.md)). To put any of these on your home screen as an icon of its own, use **Settings → Home screen shortcuts**.
- **Send a message**: the **+** → **Message**, or a home-screen shortcut. Choose who it's for (someone in the household, or a room), write it, and tap **Send**. For a person, choose **Where they are**, **Their phone** or **Both**. **Screens** chooses exactly which screens it appears on (a wall, a tablet, a Frame or a TV) instead of the usual ones: a room's message offers that room's screens, a person's message any screen. On a screen outside the room the person is in, the words stay private until someone taps **Show** (as **Household → Messages → Private messages** says). **Urgent** shows it even on screens in their night. A Kid's phone sends to people, not to rooms, and doesn't choose screens; a Guest's phone doesn't send messages.
- **Share to Homeframe**: in any app's **Share** (Photos, Files, a browser), choose **Share to Homeframe**:
  - **A YouTube or YouTube Music link** opens [Send to a screen](send-to-a-screen.md): play it on a wall screen or your speakers.
  - **Household inbox**: a photo, a PDF (a school flyer, a permission slip) or text (an email, a message, a link) goes to the [household inbox](household-inbox.md). A single link to a photo (an Immich photo, a picture on the web) is kept as a [photo by link](household-inbox.md#photos-by-link) instead of words. When your house has turned reading on, Homeframe reads it and your phone says **3 things from the school flyer**: tap it to approve, edit or reject each event, list item or meal. Nothing is added until someone approves it, and a Kid's phone approves list items but not calendar events. The file stays on your server.
  - **Show on a screen now**: a photo (not a PDF or text) on the wall, Frame or TV you pick, **For a minute** or **Until dismissed** (up to 10 minutes, or a tap on the screen). Or show it everywhere, or on every screen in a room. A screen in its night stays dark unless you picked it.
  - **On an iPhone** it's called **Homeframe** in the share sheet. A PDF, a link or text goes to the household inbox; a photo opens **Send a photo**, with **Put it in the household inbox instead** under the picture. Another kind of file isn't sent, and the sheet says so.
- **Send a photo**: in your board's menu, or at the bottom of Quick add. Choose a photo or take one, then pick everywhere, a room or one screen. See [Send a photo](send-a-photo.md).
- **Show a photo on a screen**: at the bottom of Quick add. Pick one of the house's albums (Pictures in the admin; Immich's albums among them), then a photo, then the screen and how long, as for a shared photo. Nothing is uploaded: the screen shows the house's own copy. It needs a connection to your house ("now" cannot wait), and away from home behind a sign-in page it works once you have signed in: it is not one of the paths the example below lets through. See [Frames](frames.md#show-a-photo-now).
- **Your fingerprint or face instead of your PIN** (Android, on a device with a secure fingerprint or face reader): type your own PIN once when the house asks for it, and the app offers this from then on. Your PIN stays locked on the device, and your server still checks it. It works only for your own PIN, and it turns itself off if you change your PIN or add a fingerprint or face on the device. Turn it off in the app's [Settings](#settings).
- **On an iPhone**, also:
  - **Your favorites without opening the app**: add the **Favorites** widget to your home screen, the **Homeframe favorite** control to Control Center or the lock screen, or say "Turn on Kitchen in Homeframe" to Siri. They are the favorites you pinned in the app. Locks, doors, the garage, the alarm and anything that asks for a PIN stay in the app.
  - **Face ID for your PIN**: type your own PIN once when the house asks for it, and the app offers to use Face ID (or Touch ID) from then on. Your PIN stays locked on the phone, and your server still checks it. It works only for your own PIN, and it turns itself off if you change your PIN or the phone's Face ID. Turn it off in the app's [Settings](#settings).
- **No connection**: anything you add, share to the inbox, send as a message or tick with no connection waits on the phone and is sent, in order, when the phone is online again. It's added once, even if the app has to try more than once. If Homeframe refuses it (for example, your profile doesn't allow it), you get a notification saying so.
- **Tile**: pull down quick settings, edit, and add **Goodnight**. Choose the scene or script it runs in the app's [Settings](#settings). It never runs anything that locks a door, opens the garage or sets the alarm.

No microphone, kiosk lock or always-on screen: those are for a room's screen. The camera opens only when you tap **Take a photo**. Quick add, the share sheet and the widgets work only on someone's own app; on a room's screen the Quick add shortcuts are turned off.

## Settings

The app's own settings: whose app it is, home screen shortcuts, the tile's scene, your favorites outside the app, fingerprint or face for your PIN, notifications, app updates, using the device for a room instead, and unpairing.

**Home screen shortcuts** → **Add a shortcut** puts **Add event**, **Add task**, **Add to list**, **Add meal**, **Send a message** or **Send a photo** on your home screen as an icon of its own (your launcher asks where). If you unpair the app, those icons stay but are grayed out.

- **From your board**: tap **⋮** (More), then **App settings**, the last entry.
- **From the home screen**: long-press the app icon → **Settings**.

The arrow at the top of Settings goes back to your board; so does your phone's back gesture.

**App settings** is only in someone's own app. A room's screen doesn't have it: its menu is the house's, and the way out stays the hidden exit and its PIN.

## Updates

The app updates itself from your Homeframe server. Every few hours it asks the server whether it has a newer version of the app. When it does, you get one quiet notification, and the app's [Settings](#settings) show **Update available** under **App updates**. Nothing installs until you tap **Install update** there. The app downloads the update from your server, checks that it is signed with the same key as the app you have, and hands it to Android, which asks you to confirm.

The first time, Android asks you to allow installs from Homeframe ("Install unknown apps"). Settings tells you first, then opens the right page. Turn on **Allow from this source** and come back: the update carries on.

The server offers the newest Homeframe app it holds, the one a room's tablets get. An app installed from Google Play is updated by Play instead and never asks your server.

The person's permissions profile follows them onto their phone: a Kid's app can do what a Kid may, and no more.

## Home or away

Off until you turn it on, in the app's settings on your own phone. Nobody can turn it on for you, an admin neither.

It gives you two things: the app opens on the tab you chose for **home** or **away** (Edit tabs in the app), and your household sees who's home in the Household widget and at the top of the app, also without Home Assistant.

1. Open the board's **⋮** menu → **App settings** → **Home or away**.
2. Read what it does, then turn on **Tell my house if I'm home**.

Your phone works it out from your home network: your house's own address answers over Wi-Fi only at home. Your server is told one word, **home** or **away**, and keeps only the last one. It never gets a location.

- **Who sees it**: the people in your house, as your name and home or away. Guests don't.
- **What it can't do**: it never unlocks, opens or turns off anything, and never stands in for a PIN. It doesn't change which board you get.
- **Turning it off** deletes what your server has. If your phone can't reach the server just then, it's deleted the next time it can.
- **With Home Assistant**: if it already says whether you're home, the app says so and there is nothing to turn on.
- **Two phones**: only one speaks for you. Turn it on at the second and the first stops.

**On an iPhone or iPad** you can add two steps, each with its own question from iOS:

- **I'm at home now: remember this place** (at home): the app also looks at the phone's location once each time you open it. That helps on mobile data at home. Where home is stays on the phone.
- **Also while the app is closed**: iOS tells the app when you come home or leave. Choose **Always** when iOS asks. If you say no, the rest keeps working.

**On Android** it uses the home network only and asks for no location.

**It says I'm away, and I'm home**: the phone is on mobile data, or on a guest network that can't reach the server. Turn Wi-Fi on. **It can't tell yet**: a VPN is on, or your server's home address isn't on your home network. **I left and still show as home**: without an [address away from home](remote-access.md) your phone can't say that you left; you stop showing as home about two hours later.

## Timers

Start a timer under **⋮** → **Timers**, or tap it at the top of your home tab while it runs. You can add a minute, pause it or stop it, and the walls follow at once.

The timers you start in the app also show outside it:

- **On an iPhone** (iOS 16.2 or later): a countdown on the lock screen and in the Dynamic Island. From iOS 17 it has buttons. Older iPhones get only the notification at the end.
- **On Android**: a quiet countdown in your notifications, with the same buttons.
- **When the time is up**: one notification with one sound, even with the app closed.

The app asks to send notifications the first time you start a timer. To show every timer of the house, or none, open **App settings** → **Timers**.

A timer started, changed or stopped somewhere else in the house reaches your phone only when you open Homeframe or when the app next checks in. So your phone may say **Time's up** for a timer someone already stopped at home. It makes one sound, says it can't be sure, and clears itself the next time you open the app.

- **Timers from Home Assistant** show if they are on a Timer tile of a board you can see. They have no **+1 min**.
- **Timers set by voice** through Home Assistant's assistant stay on the speaker or tablet that heard you, and never show on the phone.
- **A countdown longer than 8 hours** has only the notification on an iPhone.

**Android told me late**: if you installed the app from Google Play, open **App settings** → **Timers** → **Allow on-time alerts** and turn it on for Homeframe. Without it, Android may be up to an hour late.

**I swiped the countdown away**: the timer still runs, and you still hear when it ends. Stop it in the app.

## Away from home

The app pairs on your home network, then follows you out. When the home address does not answer, it uses your house's public address: the first domain name under **Settings → Network & sign-in → Names this server answers to** (for example `home.example.com`), always over https. It goes back to the home address when it answers again: each time you open the app, and when the phone changes network. Both use the app's own key; nothing else is stored on the phone.

The public address needs [Remote access](remote-access.md) set up: a tunnel, Tailscale, or a reverse proxy with your own domain.

**Behind a sign-in page** (single sign-on such as Authelia in front of Homeframe): the first time away, the app shows your proxy's sign-in page in the board. Sign in once there. The app's checks then use the same sign-in for as long as your proxy keeps it. When it ends, the app says "Away from home: sign in to your house once here", and you sign in again.

For checks that never need that sign-in, let the proxy pass the app's two background calls (and, for a Home Assistant app or ntfy notification, the **Got it** link and the doorbell's picture and replies). They are useless without the app's key. With Authelia, add this rule **above** the rule for your Homeframe name:

```yaml
access_control:
  rules:
    - domain: "home.example.com"
      resources:
        - "^/api/agent/personal$"
        - "^/api/messages/[a-f0-9]{12}/seen$"
        - "^/api/messages/[a-f0-9]{12}/opened"
        - "^/api/messages/[a-f0-9]{12}/(reply$|picture/)"
        - "^/api/agent/app-update(/apk)?$"
        - "^/api/agent/personal/(quick|do|share|favorite|where|timers)$"
      policy: "bypass"
    # ... then your existing rules for home.example.com (two_factor)
```

The `app-update` line lets the app check for and download its own updates away from home (see Updates); leave it out to update only at home or while signed in. The last line lets Quick add, messages, Share to Homeframe, the chores widget's ticks, your favorites, home or away and the buttons on a timer go out away from home without the sign-in; leave it out and they wait on the phone until you're home or signed in. All of them need the app's key, sent in a header no browser sends by itself.

Trade-off: anyone on the internet can reach those addresses (as on your home network today). Without the app's key they get "not signed in" and learn nothing. The board itself stays behind your sign-in. Details: [Proxy sign-in](../PROXY-SIGN-IN.md#the-phone-app-away-from-home).

## Switching

- **A phone or tablet on a wall instead**: the app's [Settings](#settings) **→ Use as a screen for a room instead**, or in the admin, the screen's **Used as**. Then pick its room.
- **A wall screen as someone's own**: in the admin, the screen's **Used as** → that person's own app. On the tablet: the hidden exit's PIN → **Use as my personal app**.

Nothing pairs again.

## Common problems

- **"Choose whose app this is"**: becoming someone's own needs an account. Pick the person in the admin (the screen's **Used as**).
- **A message came late**: long after you last used the app, Android may wait longer than 15 minutes when the phone is idle (battery saver, Doze). Opening the app shows everything at once. For instant notifications, use Home Assistant's app or ntfy (see [Messages](../MESSAGES.md)).
- **The app says it can't reach the server**: on your home network, check the server is up. Away from home, it needs a public address under **Settings → Network & sign-in → Names this server answers to** and [Remote access](remote-access.md) to it. Open the app once on your home network after adding the name, so it learns it.
- **"Away from home: sign in to your house once here"**: your proxy's sign-in has ended. Sign in on the page the board shows, or add the bypass rule above.
- **Tapping a notification opens the board but the message stays**: the app could not reach the server at that moment. Tap **Got it** on the board.
- **"Your Homeframe server has no app update to offer"**: nobody has uploaded the tablet app to the server yet (the tablet guide under **Screens → Add a screen → Tablet** has the upload).
- **"This update is not signed with the same key as the app installed now"**: the app on the phone came from somewhere else (for example a build of your own). Uninstall it and install the server's from **Download the app**, then pair again.
