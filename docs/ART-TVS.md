# Photos on Samsung and LG TVs

What the makers and well-kept open-source projects say about putting a
household's own photos on a Samsung Frame in Art Mode, or on an LG TV, over the
home network and without a cloud account (#398). Read in January 2027.
How to use what came of it: [Photos on a Samsung Frame TV](help/samsung-frame-tv.md).

**Nothing here has been tried on a real TV by us.** "Recorded" means an
open-source project published what a real TV answered; "reported" means one
person wrote that it happened to them.

## In short

| TV | A local way for other software to set the picture | In Homeframe |
|---|---|---|
| Samsung The Frame, 2019 or later | Yes, undocumented by Samsung, used by several open-source projects | Built, beta |
| Samsung The Frame, 2017 and 2018 | Yes, in an older form | Not supported |
| LG (webOS, Gallery Mode, Gallery+) | None documented or widely proven | Not built; [what to do instead](help/samsung-frame-tv.md#lg-tvs) |

## Samsung

### What Samsung documents

Own photos reach a Frame through the SmartThings app or a USB stick
([Samsung support](https://www.samsung.com/us/support/answer/ANS10005224)). That
page mentions no way in for other software, and we found no Samsung document of
one.

### What open-source projects know

Two maintained libraries speak the TV's own local protocol, the one the
SmartThings app uses at home:
[xchwarze/samsung-tv-ws-api](https://github.com/xchwarze/samsung-tv-ws-api) and
[NickWaterton/samsung-tv-ws-api](https://github.com/NickWaterton/samsung-tv-ws-api).
The second has recorded the answers of real 2021 and 2022 Frames and keeps a
[list of which request each version takes](https://github.com/NickWaterton/samsung-tv-ws-api/blob/master/docs/support-matrix.md)
and [notes on power state](https://github.com/NickWaterton/samsung-tv-ws-api/blob/master/docs/power-state.md).
Both are LGPL-3.0. Homeframe uses neither and copies no code from them: its
client (`backend/homeframe/art_tv/client.py`) is written from the facts below
with what the server already has, so there is nothing to add to the license
inventory.

- `GET http://<tv>:8001/api/v2/` describes the TV: model, whether it is a Frame,
  the size of its panel, and on newer TVs its power state.
- `wss://<tv>:8002/api/v2/channels/samsung.remote.control` shows the **Allow**
  prompt and hands out a token. Homeframe opens it to pair and sends nothing on
  it.
- `wss://<tv>:8002/api/v2/channels/com.samsung.art-app` takes Art Mode requests:
  whether it is on, the list of pictures, sending, choosing and deleting one. A
  picture's bytes go over a second socket whose port the TV names.

### By model year

| Year | Known | Source |
|---|---|---|
| 2017, 2018 | Art service 1.07 and 0.97. It answers only in Art Mode, pictures are sent another way, and the TV does not say its power state. | [README](https://github.com/NickWaterton/samsung-tv-ws-api#readme) |
| 2019, 2020 | No reports. Presumed to work as 2021 does. | [README](https://github.com/NickWaterton/samsung-tv-ws-api#readme) |
| 2021 | Service 2.03, recorded. Answers carry `id`; an unknown request is refused. | recorded answers |
| 2022 | Service 4.3, recorded; 6.0 since a late 2026 update. Answers carry `request_id`; an unknown request gets no answer at all. It says "in Art Mode" on standby too, so the TV's power state has to be read as well. One person writes that the art channel was missing on this model until firmware 1622. | recorded answers, power notes, [Samsung developer forum](https://forum.developer.samsung.com/t/most-reliable-approach-to-manage-art-mode-images-on-samsung-frame-tvs/29155) |
| 2023, 2024 | Reported working by users. Some do not show the Allow prompt on the art channel, so pairing is on the remote's. | [README](https://github.com/NickWaterton/samsung-tv-ws-api#readme) |
| 2025 | Service 6.0. Sending pictures is reported to work ([#19](https://github.com/NickWaterton/samsung-tv-ws-api/issues/19)). The TV says `standby` while in Art Mode ([#33](https://github.com/NickWaterton/samsung-tv-ws-api/issues/33)), so off and Art Mode look the same. | issues |
| Other TVs with Art Mode | Some say they are not a Frame, yet the art channel answers ([#34](https://github.com/NickWaterton/samsung-tv-ws-api/issues/34)). Homeframe asks the channel. | issues |

### What that led to

- **The size.** A picture that is not exactly the panel's size keeps a mat around
  it ([#7](https://github.com/NickWaterton/samsung-tv-ws-api/issues/7)), so each
  is made exactly that size.
- **Choosing a picture can wake a TV.** One report says asking the TV to *show*
  the chosen picture took it out of Art Mode, into its last input
  ([#31](https://github.com/NickWaterton/samsung-tv-ws-api/issues/31), open).
  Homeframe chooses without asking to show, only after the TV has said it is on
  and in Art Mode, looks again afterward, and stops for good if the TV has left
  Art Mode.
- **Whose picture it is.** The TV's word that a picture arrived can come late or
  name another one ([#10](https://github.com/NickWaterton/samsung-tv-ws-api/issues/10),
  [#27](https://github.com/NickWaterton/samsung-tv-ws-api/issues/27)). Each
  picture is sent with a date, which the TV keeps and lists. Homeframe deletes
  only a picture whose id *and* date are the ones it sent.
- **A forgotten token.** TVs are reported to forget who they allowed after a long
  time without power ([#30](https://github.com/NickWaterton/samsung-tv-ws-api/issues/30)).
  Homeframe then stops, and does not put a new prompt on the TV by itself.

- **2025 and later.** A third way in, Samsung's IP Control (port 1516, switched on
  and paired on the TV separately), is said to tell off from Art Mode. Homeframe
  does not use it: without one of these TVs to check against, it leaves them
  alone unless an admin chooses otherwise.

### What Home Assistant offers

Its [Samsung TV integration](https://www.home-assistant.io/integrations/samsungtv/)
is a media player and a remote. Its page has nothing about Art Mode or
pictures. It does say that these TVs refuse connections from another subnet,
and that the TV's **Access notification** should be "First time only"; both hold
here too.

## LG

- **For apps on the TV**, LG answered in its
  [webOS developer forum](https://forum.webostv.developer.lge.com/t/custom-images-screensaver-on-lg-oled/8979)
  (August 2024): "And currently, no API is provided to customize the
  Screensaver."
- **LG's own way** for own photos is
  [LG Gallery+](https://www.lg.com/us/support/help-library/how-to-use-lg-gallery--20155593375951),
  on webOS 25 and some 2022 to 2024 models after an update. It needs an LG
  account.
- **Home Assistant**'s [LG webOS integration](https://www.home-assistant.io/integrations/webostv/)
  and the Apache-2.0 library under it,
  [aiowebostv](https://github.com/home-assistant-libs/aiowebostv), control apps,
  inputs, sound and messages on the screen. Neither has anything for pictures,
  the gallery or the screensaver.
- **Changing the system**: a custom screensaver exists for TVs whose owner has
  broken into the system. That voids what LG supports and does not survive every
  update, so Homeframe does not suggest it.

So there is no LG picture feature, and the help page says what works instead.
If LG opens a local way, this is the page to change.
