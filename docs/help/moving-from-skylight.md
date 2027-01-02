---
keywords: [moving from Skylight, switch from Skylight, Skylight Calendar, replace Skylight, Skylight alternative, import from Skylight]
---

# Moving from Skylight

How to set up a Homeframe wall with what your family has on a Skylight Calendar. There is no import: Homeframe can't read a Skylight account or its export. Most calendars need only be connected again, and the rest is typed in once.

*What this page says about Skylight is from its own help center ([its features](https://skylight.zendesk.com/hc/en-us/articles/48778850390171-Calendar-Features) and the pages linked below), read on January 2, 2027.*

## Is it a good swap for you?

Homeframe needs a small computer that is always on, and you install it and look after it yourself. There is no company to call. If that is not for you, Skylight is the better choice. [How Homeframe is different](../COMPARE.md) says more.

Homeframe runs on other screens: a tablet, a Raspberry Pi with a monitor, a TV. We have not tried it on a Skylight display, so plan on another screen ([hardware guide](hardware-guide.md)).

## What becomes what

| On Skylight | In Homeframe |
| --- | --- |
| Synced Google, iCloud and Outlook calendars | The same calendars, connected again ([Calendars](calendars.md), [without Home Assistant](calendar-links.md)) |
| Profiles with a color | [People](people.md), each with a color and their own calendars |
| Chore charts and tasks | [Chores and routines](chores.md), ticked off on any screen |
| Rewards | Points and [rewards](chores.md#a-goal-to-save-for), approved by a grown-up |
| To-do and custom lists | [Shopping and to-do lists](todo-lists.md) |
| Meal planning | [A dish a day](home-meal-plan.md), or [Mealie](mealie.md) for recipes and groceries |
| Photos | Uploads under **Design → Pictures**, or an [Immich](immich.md) library |
| Magic Import | The [household inbox](household-inbox.md), with an AI service you provide |

## Before you start

1. **See where each calendar lives.** A calendar synced from Google, iCloud or Outlook is still there; Skylight downloads its events. Skylight can sync both ways with Google and iCloud; from Outlook it only reads ([what it syncs with](https://skylight.zendesk.com/hc/en-us/articles/35986090425627-What-does-Skylight-Calendar-sync-with)). Look for events you added on the Skylight that are not in the calendar on your phone, and add those there.
2. **Ask for your data.** On Skylight's **Account** page, choose **Export my data**. Two emails come: one links to your profiles' data and one to the photos you uploaded, as .zip files ([Skylight's steps](https://skylight.zendesk.com/hc/en-us/articles/45795664927003-Account)).
3. **Write down** the chores, the rewards, and the lists you still use.

## Set it up

1. [Install Homeframe](install-paths.md) and [add a screen](../ADD-A-SCREEN.md).
2. **People:** add everyone, with their colors.
3. **Calendars:** connect the same accounts and say whose each one is. A calendar from a link is read-only. To add events from the screen, connect [iCloud](icloud-calendar.md) as an account, allow changes on a [Google or Microsoft sign-in](calendar-sign-in.md#changes-from-homeframe), or use Home Assistant's calendars.
4. **Chores:** under **Household → Chores**, add each chore, who does it and how often, then the rewards. **Adjust points** can give each person some to start with.
5. **Lists and meals:** type in the lists you use and the dinners for the next days.
6. **Photos:** unzip the photos you downloaded and upload them to an album under **Design → Pictures**.

Keep both running for a week or two. Connecting a calendar to Homeframe doesn't change what Skylight shows.

## What Homeframe doesn't do

- Read the file with your profiles' data. It is for your own records.
- Bring over finished chores, or what was earned and spent.
- Give you an iPhone app from the App Store. It is in a closed beta; until then, an iPhone uses Homeframe in its browser ([the app on your phone](phone-app.md)).
- Read flyers without an AI service of your own.

## When you are done

Deleting a synced calendar on Skylight only ends the connection; the calendar itself stays ([Skylight says so](https://skylight.zendesk.com/hc/en-us/articles/45664100041883-Synced-Calendars)). Deleting the Skylight account deletes its data and resets its devices, for good ([Account](https://skylight.zendesk.com/hc/en-us/articles/45795664927003-Account)), so open both downloads first.
