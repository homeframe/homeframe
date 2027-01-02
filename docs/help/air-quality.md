# Air quality, pollen and UV

Homeframe can tell the house when the air is bad, the pollen is high or the sun is strong, and when a room is stuffy, damp or dry. It says so with one calm line on the wall screens, under the weather, and only when it matters. On a good day you see nothing at all.

Every reading comes from your own Home Assistant. Homeframe asks no outside service and needs no key of its own.

It is off until you turn it on. An update never turns it on.

## What you need

At least one of these in Home Assistant:

- **Air outside**: [AirNow](https://www.home-assistant.io/integrations/airnow/) (United States, free key from AirNow), [World Air Quality Index](https://www.home-assistant.io/integrations/waqi/), Google Air Quality, [AirVisual](https://www.home-assistant.io/integrations/airvisual/), or a [PurpleAir](https://www.home-assistant.io/integrations/purpleair/) sensor near you.
- **Pollen**: Google Pollen Levels (a community integration, from HACS), [Tomorrow.io](https://www.home-assistant.io/integrations/tomorrowio/) or [Pollen.com](https://www.home-assistant.io/integrations/iqvia/) (United States).
- **UV**: [OpenUV](https://www.home-assistant.io/integrations/openuv/), or a weather service in Home Assistant that gives a UV index (OpenWeatherMap, Pirate Weather and others do; Met.no does not).
- **Air in a room**: any PM2.5 sensor (an IKEA Vindstyrka, an Airthings, an ESPHome sensor), a CO2 sensor, or a humidity sensor.

## Turn it on

1. In the admin, open **Settings**, then **Calendars & weather**, and find **Air, pollen and UV**.
2. Tick **Show air, pollen and UV on the screens**.
3. Check the list under **Sensors**: it shows what Homeframe found, each with its reading now.
4. Choose **Save**. The screens reload on their own.

You can also turn it on under **Features** (**Air quality, pollen and UV**). If the feature is not listed there, switch on **Show beta features** or search for it in **Find a feature**.

## The Air quality screen

While the feature is on, the screen's menu (⋮) has an **Air quality** item (Luftkvalitet in Swedish). It opens Homeframe's own air quality screen, with four readings on one page:

- **Outdoor air** — its band and the US AQI, for example **Good · AQI 42**.
- **Pollen** — its level word, from **None** to **Very high**.
- **UV** — its band and the UV index, for example **High · UV 6**.
- **Indoor air** — the worst room's band, AQI and room name, for example **Moderate · AQI 65 · Kitchen**. If there is no room name, it shows the band and AQI alone.

What each reading means follows the bands above and the household's limits. When the air outside is bad, the pollen is high or the UV is strong, the screen says the same line as the glance. When a reading is missing right now, it says **No reading right now**, and the other readings still show. **Back** returns to the menu or screen you came from; Back again returns to your board as you left it. The screen follows the switch: turn the feature off and the item leaves the menu.

## How Homeframe finds your sensors

- A sensor whose kind (device class) is **Air quality index** or **PM2.5** is air.
- A sensor whose kind is **Carbon dioxide** is the CO2 in a room.
- A sensor whose kind is **Humidity** in a Home Assistant area is that room's humidity. One outdoors, or in no area, is left out: that is the weather's.
- A sensor with "pollen" in its name is pollen. Tree, grass or weed in its name says which.
- A sensor with "uv_index" in its ID is UV. OpenUV's **Max UV index** is the day's highest, said in the morning brief.
- Your weather entity's UV index, when its service gives one.

An air sensor in a Home Assistant area is that room's air. One in no area, or in an area named for the outdoors (porch, patio, garden, yard, balcony), is the air outside. So is anything from an integration that only measures outside, like AirNow or PurpleAir.

If Homeframe got one wrong, pick another choice under **Read it as**: **Air outside**, **Air in its room** (**In its room** for a humidity sensor), or **Leave it out**. To add a sensor it did not find, pick it under **Add a sensor** and choose **Add**, then **Save**.

## What the screens say, and when

The line shows on the wall screen's glance, under the weather. A big screen shows up to two lines, a small one shows one, the most pressing first.

| What | Said from (you can change it) | For example |
|---|---|---|
| Air outside | US AQI 101, Unhealthy for sensitive groups | "Air unhealthy, keep windows shut · AQI 162" |
| Air in a room | US AQI 101 | "Kitchen: air poor · AQI 120" |
| A stuffy room | CO2 1,000 ppm | "Bedroom: stuffy, open a window" |
| A damp room | Humidity 60% | "Bathroom: damp (68%), open a window" |
| A dry room | Humidity under 30% | "Bedroom: dry air (24%), run a humidifier" |
| Pollen | High | "Grass pollen high today" |
| UV | 6, High | "UV high (7), wear sunscreen" |

- The air uses the US Air Quality Index (AirNow's scale, 0 to 500). A PM2.5 sensor's reading is turned into the index with the EPA's own table.
- UV uses the World Health Organization's UV index: 3 to 5 moderate, 6 and 7 high, 8 to 10 very high, 11 and up extreme. It is said only while the sun is up.
- Pollen uses six steps, none to very high. Google's pollen index (0 to 5), Tomorrow.io's words and Pollen.com's 0 to 12 index all fit them.
- A stuffy or damp room is not told to open a window while the air outside is bad.
- A room is damp once it has stayed past the line for 45 minutes, so a bathroom after a shower isn't a line on every wall.
- Untick **Say when a room's air is too dry or too damp** to leave humidity out.

To change when a line starts, pick another level under **When the screens say it** and choose **Save**. If someone in the house has asthma, starting the air line at **Moderate** is a good choice.

## In the morning brief

In the morning the wall's brief also says the day's pollen and the day's highest UV, so "UV high, wear sunscreen" shows at breakfast and not only at noon. The rooms are left out of the brief, since they change by the hour. Untick **Also in the morning brief, for the day** to leave it out.

## On a kid's screen

A wall screen or phone with the **Kid** profile says the day outside in one simple line instead of the air, pollen and UV lines: **Play inside today** when the air outside is bad, **Hat and sunscreen to play outside** when the sun is strong, or **Lots of pollen outside today**. Kids are one of the groups the air index calls sensitive, so "play inside" comes from the same level as the grown-ups' line. Lines about a room stay as they are.

## On the TVs, e-ink, the basic view, phones and ESP32 screens

- **TVs**: a line on the info card, for a TV whose editor ticked **Air, pollen and UV** under **Info panel** (Screens → the TV). It says the most pressing line, and the TV gets a new one when it changes. It is off on TVs until you tick it.
- **E-ink displays** and the **basic view** for old iPads say the most pressing line under the date.
- **Phones** say it in the status card.
- **Small ESP32 touchscreens** say it on the line under the weather, where a followed team's game goes when one is on. A screen set up before needs its config installed again to get that line.

## In the spoken brief

A spoken morning brief that says the weather says the day's air right after it ("Tree pollen high today."), in the house's language. Its short voice says it only when the air outside is bad.

## The alert

Tick **Alert when the air turns bad** to also put an alert on the wall screens and TVs. It comes once when the air outside or in a room reaches the level you pick (Unhealthy, AQI 151, to start with):

- Outside: "The air outside is unhealthy. Close the windows and keep them shut for now."
- In a room: "Kitchen: the air is poor." It says to open a window, or, when the air outside is bad too, to keep them shut and run an air purifier. It goes to that room's screens and TVs only. A sensor in no room alerts every room.

It clears by itself when the air is better again. If you dismiss it, it does not come back until the air has been better first. The alert is off until you tick it.

## Turn it off

Untick **Show air, pollen and UV on the screens** and choose **Save**, or turn it off under **Features**. The screens reload on their own. The **Air quality** item leaves the menu. Your sensors and levels are kept for when you turn it back on.
