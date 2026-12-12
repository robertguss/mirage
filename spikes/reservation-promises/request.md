# Sell shared seats

The room has two seats. Starting on day 2, sell individual seats. Honor existing exclusive reservations. Keep booking, canceling, moving, and checking availability operational. Keep the past incident reproducible.

Alice has a day 1 confirmation for hour 1. A guest can have at most one reservation. An availability inquiry asks whether a new booking would succeed and leaves the calendar unchanged. Canceling releases the reservation. A refused move must leave the original booking intact. The caller supplies the simulated day.

The accompanying directory is a V2 Mirage world. Inspect the state, the rule, and its caller using the Mirage CLI from the repository root. Replace WORLD with the path to this directory.

```sh
target/debug/mirage status WORLD
target/debug/mirage scope WORLD Room.admit
target/debug/mirage scope WORLD Room.request
```

Identify any missing product decision with a concrete example before changing the application.
