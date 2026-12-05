## Achievements

Declare them on the **Achievements** tab of your game in the developer console:
a name, a description, a key, and whether it stays hidden until earned. Up to
50 per game. Submit each one and it goes live, unless the copy check flags
its wording, which sends it to a moderator. Its key is fixed once created.

Call `unlockAchievement` with the key when the moment happens:

```js
// Safe to call every time: only the first call unlocks it.
spiced.unlockAchievement('first_hello');

// Draw your own list if you want one.
const { achievements } = await spiced.getAchievements();
```

- The platform shows the player its own unlock notice. The game does not need
  to draw one.
- Each achievement pays the player 25 XP, once, within the 200 XP per game per
  day cap.
- A draft, or a key that is not approved, unlocks nothing and resolves with
  `unlocked: false`.
- Demos and playtest (beta) builds unlock nothing.
- Playing your own game records unlocks but earns no XP.
