---
keywords: [someone at the door, someone is at the door, door, doorbell, visitor, ring, knock, who is at the door, front door, "i'll get it"]
---

# The doorbell: someone at the door

When somebody presses the doorbell, every screen that is awake rings with the door's camera, live: "Someone is at the front door". There's no automation to write. It needs a doorbell in Home Assistant, and a camera there if you'd like to see who it is.

## What happens

- **Every awake screen rings**, and every phone with Homeframe open. **I'll get it** on any of them takes the door: every other screen stops ringing and says who has it. **Dismiss** stops it in that room.
- **The TVs** in rooms that are awake show it too: picture-in-picture over a film, or a chip with the camera's picture on the TV's home screen.
- **If you're out**, your phone gets "Someone is at the front door." as a message, with the camera's picture and reply buttons where your phone can show them.
- **A room that is asleep stays quiet**, and so does a screen in its night. The missed ring waits for the morning.
- **A Guest screen** gets the words without the camera.

## What to set up, and where

Nothing, in most houses. Homeframe finds the doorbell by itself: a doorbell `event` entity (UniFi Protect, Reolink, Ring and most doorbell integrations make one) or a `binary_sensor` named for one. Its camera is the one on the same device, else the one in the same area.

To choose which doorbells ring, their cameras, a speaker for quick replies ("Be right there") and whether phones are told, go to **Automations → Ready-made** (What Homeframe does on its own).

## The picture and the replies on your phone

People who are out are told through the service set under **People → the person → Phone notifications**.

- **Home Assistant app**: the words come first, then the picture a moment later in the same notification. Away from home, the phone must be able to reach your Home Assistant from outside (a domain of your own or Home Assistant Cloud). If it can't, you get the words alone, and a reply button does nothing.
- **ntfy**: tick **Send the doorbell's picture and reply buttons through this ntfy server** for that person. The server keeps the picture for about three hours, and anyone who knows the topic's name, or runs the server, could see who is at the door. `ntfy.sh` is a public server: your own server with a protected topic is safer.

The first two quick replies are the buttons, when the door has a speaker. A button only says its words at the door: it never unlocks or opens anything. It works once, for three minutes after the ring.

Only people who may see cameras get the picture. To send the words alone to everyone, turn off **With the door camera's picture** under **Automations → Ready-made**.

## Try it

**Automations → Ready-made → Try it** rings the screens as a real press would, marked "Test ring". It works with no doorbell in Home Assistant: the card then has the words alone. Ring one screen instead of all, or choose **Silent** for the card without the chime.

## Common problems

- **Nothing rings**: check that Home Assistant shows the doorbell's press. Then press **Try it**: it says which screens were asleep, busy or closed.
- **Two cards for one press**: an automation of your own puts the doorbell on the screens as well. Homeframe notices and leaves the doorbell to it; **Automations → Ready-made** says so, and **Take it back** hands it back once you've removed the automation.
- **No picture on your phone**: check that the person may see cameras (**People → Permissions**), and that the Home Assistant app works away from home. **Try it** never sends to phones, so press the real doorbell while you're out.
- **No camera on the card**: the doorbell has no camera on its device or in its area. Pick one under **Automations → Ready-made**.

The full story, with every setting: [What Homeframe does on its own](../MOMENTS.md#the-doorbell-rings).
