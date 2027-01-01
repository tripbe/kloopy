# Gesture guide: background performance

How much the on-screen gesture guide (`kloopy --hud`) costs while it waits for a gesture,
before and after it stopped polling the trackball (branch `hud-reader`, 2026-12-20).

## What changed

- **Before (`main` a89929b, 0.3.x):** the guide polled the trackball with a non-blocking read
  every 50 ms while idle (8 ms during a gesture), renewed the event lease every 4 s from a
  timer, and reread the labels (button map and gestures) with each renewal. A 250 ms timer
  kept the main thread awake so Python could see SIGINT/SIGTERM.
- **After (`hud-reader`):**
  - one reader thread per trackball owns the device and blocks until a report arrives:
    hidraw `select()` with a wake pipe; hidapi reads capped at 2 s;
  - the same thread renews the lease every 4 s (lease 10 s), so the GUI thread never touches HID;
  - labels are read when a gesture starts (after START is passed on) only after Kloopy said it
    wrote to the trackball, or when older than 60 s (0.9; before: older than 2 s, about a dozen
    exchanges at most gestures), and after a reconnect, not with every renewal;
  - commands for a trackball run in its reader thread (0.9): hidapi then waits in 0.2 s steps
    while switching by program is on or a ring is held open, else in 2 s steps;
  - `signal.set_wakeup_fd` plus a `QSocketNotifier` replaces the 250 ms timer;
  - the mock devices in the tests keep the old polling path.

## Results

Idle: no gesture, trackballs untouched for the whole sample.

### Linux (KDE Plasma, Wayland; A+ and Nano 2 connected, hidraw; 30 s samples)

| | Polling (`main`) | Waiting, first version | Waiting, fixed |
|---|---|---|---|
| CPU (one core) | 1.5% | 0.13% | 0.03% |
| Wakeups per second | 338 | 17.8 | 1.9 |
| Threads | 12 | 6 | 6 |
| Memory (RSS) | 90 MB | 76 MB | 76 MB |

- In the fixed version the wakeups split into: main thread 0.23/s, the two readers 0.80/s and
  0.83/s, D-Bus 0.03/s. All of it is the lease renewal (8 per trackball in 30 s).
- The first waiting version still renewed *and* reread the labels every 4 s (about 14 HID
  transfers instead of 1), and still had the 250 ms signal timer.
- An earlier sample of the first version (15.5/s) was taken while the Nano 2 was in use: with
  the "Click / hold for gestures" firmware every click is a gesture START…END. That's
  correct behaviour, not idle cost.

### macOS (MacBook Pro 2014, Intel, Big Sur 11; Adept connected; frozen 0.3.0 app)

| | Polling (0.3.0 app) | Waiting (`hud-reader` 40be0d8, from source) |
|---|---|---|
| CPU (one core) | 0.6–0.9% | 0.13% |
| Idle wakeups per second (`top` idlew) | 27 | 0.8 |
| Threads | | 7 |
| Memory (RSS) | 75 MB | 57 MB (from source with Python 3.14, not the frozen app: not comparable) |

Still to test: whether the App Nap activity token is needed at all, or the lighter flags
(0x00EFFFFF, which allows idle system sleep), with the Mac on battery.

### Windows 11 (A+ on gestures-per-layer firmware; Python 3.12.10, Qt 6.12.0)

| | Polling (source, same hud.py as `main`) | Waiting (`hud-reader` 40be0d8) |
|---|---|---|
| CPU (one core) | 0.34–0.57% | 0.10% |
| Context switches per second | 76 | 4.5–7.9 |
| Threads | 3 | 6–9 (varies: hidapi and Windows worker threads) |
| Memory (working set) | 66 MB | 48 MB (23 MB private) |

Two 30 s windows, ball untouched. In a traced run of 9 gestures, the labels were read at each
gesture's start in 15–31 ms, before the 250 ms delay ran out.

## How it was measured

- **Linux:** CPU from `utime+stime` in `/proc/<pid>/stat` over 30 s; wakeups are voluntary plus
  nonvoluntary context switches summed over `/proc/<pid>/task/*/status`; RSS from
  `/proc/<pid>/status`.
- **macOS:** `ps -o %cpu,rss,time` twice 10 s apart; idle wakeups from the difference in
  `top -l 1 -pid <pid> -stats idlew` over 20 s.
- **Windows:** `TotalProcessorTime` over 30 s; context switches from
  `Win32_PerfRawData_PerfProc_Thread.ContextSwitchesPersec` (cumulative) filtered by
  `IDProcess`, difference over 30 s; working set from `Get-Process`.

Wakeups are counted differently on each system, so compare before and after on the same
system, not across systems.

## Decisions

- **Lease stays at 10 s, renewed every 4 s.** A 30 s lease renewed every ~20 s would bring the
  total under 1 wakeup/s, but after a crashed guide the trackball would keep sending gesture
  events for up to 30 s. About 1 wakeup/s per trackball is negligible.
- **No lighter separate process.** Most of the ~75 MB is Qt and Python; the ring needs Qt
  anyway. Trimming Kloopy's own imports saves only a few MB.
