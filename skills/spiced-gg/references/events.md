## Events

```js
window.spiced.track('level.complete', {
  level: '3',
  time_ms: '42000',
});
```

- Event names are lowercase words separated by dots, at most 64 characters, matching `^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$`.
- At most 10 attributes per event.
- Attribute keys are lowercase identifiers, at most 32 characters, matching `^[a-z][a-z0-9_]*$`.
- Values may be a string, number or boolean. Each is coerced to a string and refused past 200 characters. A nested object or array is rejected outright rather than flattened.
- At most 600 events per session per hour. Events past that limit are dropped the same as a refused one.

A refused event is dropped whole, and because `track()` resolves either way it
shows up as missing analytics rather than as an error.
