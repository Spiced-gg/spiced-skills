## Phones and small screens

The play page is one 44 pixel bar and then your game. The frame fills everything
under it, at whatever size and shape the device is. Nothing scales, letterboxes
or rotates a build, so a game that lays out at one size only gets cropped rather
than fitted.

Two declarations describe mobile support and neither enforces anything:

- `min_width` and `min_height` in `platform.json` are shown to moderators
  and on the store page, as "Best at 1280 × 720 or larger". Nothing stops a
  phone opening a game that declares 1280x720.
  Declare the smallest page the build actually lays out for.
- "This game plays on phones and tablets" on the listing is the developer's own
  claim, and it is what players filter the catalogue on. Leave it unticked until
  the game is playable on a phone.

Every action needs a control that is not a key. A phone has no keyboard, no
Escape and no Tab, so a game whose only way to commit a move is Enter is a game
a phone player cannot finish.

Tuning, in the order it usually matters:

- Design for the smallest screen first. Reserve space for essential controls
  and status information, then size the playfield to fit the remaining space.
- Support both orientations, or choose one. The frame is whatever aspect the device
  gives it, unless the listing says otherwise: set Landscape or Portrait under
  Mobile on the listing and the play page turns the game to match on a phone held
  the other way. The play bar also has a full screen button. A portrait layout
  may need to move a side panel below the playfield or make it accessible through
  a button.
- Keep touch controls large enough to tap and far enough apart to avoid
  accidental presses. The platform's own play bar is 44 pixels tall.
- Make information and controls available without hover on touch devices.
- Check labels and longer messages at the smallest declared size, using the
  game's fonts. Include text-width checks where practical.
- Test on a phone or in browser device emulation. Include small viewports such
  as 360x640 and 390x844 in your checks.
- The frame is sandboxed with `allow-scripts`, `allow-same-origin` and
  `allow-pointer-lock`, and is allowed fullscreen, gamepad, autoplay and
  cross-origin isolation. Pointer lock is not something a touch device offers, so
  a build that needs it needs a second way to aim.
