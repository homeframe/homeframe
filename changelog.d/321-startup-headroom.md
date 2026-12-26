- **Faster start-up (#321):** wall screens load less at start. The phone face
  and its styles, a tile's sheet (lights, climate, locks, TVs and the rest),
  music mode's controls on a speaker sheet, the menu's Weather and People, and
  the tablet's Volume sheet now load when first needed and are fetched ahead
  right after the first paint, so they still open at once. The camera sheet
  stays in the start-up bundle, so the doorbell is never kept waiting.
