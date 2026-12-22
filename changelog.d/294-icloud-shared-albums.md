- **iCloud shared albums from iOS 27 (#294):** Design → Pictures → An album
  from a link takes the newer `photos.icloud.com/shared/album/…` links too.
  They were refused as "not an iCloud shared album link". The album has to be
  open to anyone with the link; links from iOS 26 and earlier work as before.
- **iCloud photos shown late (#294):** Apple's download links expire after some
  minutes. A photo whose link has run out gets a new one, instead of staying
  missing until the album is next read.
