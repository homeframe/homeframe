# The demo house's photographs

Pictures the demo house shows where a real house would show its own: the front
door's camera, the album and playlist covers, the recipes' photos, and the TV
app's film posters and backdrops. Every one is made up for the project, with
Higgsfield (image and video generation): no real place, person, record or film
is in them, and nobody's face. They belong to the project (licensing/inventory.toml).

| Path | What | Shown by |
| --- | --- | --- |
| `door.webp` | The front door's camera, a still (1280×720) | the in-browser demo (`shim/pictures.js`), the TV app's demo |
| `door-live.webp` | The same camera, a few seconds moving (animated WebP, 960×540) | the in-browser demo's live camera (its MJPEG picture) |
| `door-live.mp4` | The same few seconds as H.264, for the TV app's camera player | the TV app's demo (`DemoNet.kt`) |
| `covers/<name>.webp` | Album and playlist covers (512×512), no lettering: the screens set the title beside them | the in-browser demo, the TV app's demo |
| `dishes/<recipe>.webp` | The recipes' photos (800×450), by the recipe's slug (`shim/meals.js`) | the in-browser demo |
| `films/<title>.webp`, `films/<title>-backdrop.webp` | Film and show posters (400×600) and backdrops (1280×720) for the TV's Plex rows; the app sets the title on the poster | the TV app's demo (`DemoArt.kt`) |

A name is the title in lower case with hyphens ("Quiet Hours" is
`quiet-hours`). A cover, recipe or film with no picture here is painted from its
name, as before.

To add one: generate it without text, logos or faces, make it the size above
(WebP, quality about 75), and add its name to the list that shows it
(`shim/pictures.js` `COVERS` or `DISHES`; the TV app finds its files by name).
