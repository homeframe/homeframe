- **Clear and Mono show the weather on small screens in larger text (#406):** at
  1024 x 600 the long date took the whole header strip and no line showed. The
  date now shortens ("Thu, Dec 31") to make room for the day's first line, and
  steps aside only if even that leaves no room.
