## Gallery submission

<!-- The guide: docs/SUBMIT-TO-GALLERY.md. One folder under gallery/ per entry. -->

- **Entry:** `gallery/<id>/`
- **Kind:** board / theme / custom tile / game
- **What it is for:**

## Checklist

- [ ] `python -m homeframe.packages.gallery check gallery/<id>` passes (from backend/, or let CI run it).
- [ ] The folder has exactly `gallery.json`, `<id>.homeframe` and one preview picture (a custom tile or a game: its `.hftile` or `.hfgame` and its `source/` too).
- [ ] Nothing personal in the words or the picture: no names, rooms or streets from a real home, no addresses, entity ids, network addresses or photos of a real home. The preview shows the demo house.
- [ ] It is my own work (or a remix of Homeframe's own), under CC0-1.0 or CC-BY-4.0 (a custom tile or a game: MIT, Apache-2.0 or CC0-1.0), and gallery.json names the same license as the file.
- [ ] `author` is my GitHub handle.
- [ ] I tried it: imported into the demo house (or my own Homeframe) and it looks as the preview shows.

### A game, also

- [ ] It is fine for a child of any age: no violence, gambling, ads, tracking or personal questions.
- [ ] Its name and words are nobody's trademark, and it isn't a copy of a game that is sold.
- [ ] I played a whole round with two phones.
- [ ] A new version: `version` is higher and `changes` says what is new.

A maintainer reviews it with the list in docs/SUBMIT-TO-GALLERY.md ("For the reviewer") and signs it. Until then the check says `wait`.
