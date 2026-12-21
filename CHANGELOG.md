# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.3] - 2026-12-21

### Added

- Linux cue sounds, synthesized in-process as a short WAV and played through `paplay` / `pw-play` / `aplay` / `ffplay` (first available): a bright high "ding" (1760 Hz bell, 0.72 s) for approval / question / plan-review / self-test cards, and a falling fourth-tone "dong" (520 → 220 Hz, 0.62 s) for the run-finished card.
- `soundTone` field in the Linux payload (`dong` for 任务完成, `ding` otherwise).

### Changed

- `sound` now defaults to `true` (was `false`), so the cues play out of the box; set `sound: false` to mute.

## [0.2.2] - 2026-12-21

### Changed (Linux / Ubuntu card)

- **Click returns to the matching conversation**: the card now activates the session's browser window and cycles its tabs (Ctrl+Tab via XTest) until the tab title contains both the session title and the DSH marker, instead of only focusing the browser window.
- **Auto-close is conversation-scoped**: the card only closes when the specific DSH conversation tab is in front (title must match the session title + marker). Another browser page or another DSH conversation no longer closes it.
- **No timer close unless configured**: the default stays `durationMs: 0`; a card that is never returned to and never manually closed stays on screen.
- New `title_matches`, `is_target_conversation` and `focus_conversation` helpers; tests cover title matching for the right conversation, other tabs and other DSH conversations.

## [0.2.1] - 2026-12-21

### Changed (Linux / Ubuntu card)

- Card is slightly larger: 300 px min width, 14/18 px padding, 14 px radius, 16/13/12 px text.
- Entrance animation: slides in from the bottom-right while fading in (320 ms, ease-out cubic) instead of a plain fade.
- Color breathing: background, text, border, close button and glow interpolate between the dark (`#2C2C2E`) and light (`#E6E6EA`) palettes driven by `k = 0.5 - 0.5 * cos(2πt / 4s)`, so the card gently pulses between dark and light.
- New `card_css(k)` helper and tests asserting the dark/light endpoints and animation parameters.

## [0.2.0] - 2026-12-21

### Added

- **Linux / Ubuntu support (X11)**: cards now render on Linux through a GTK 3 helper (`lib/linux-card.py`, launched with `python3`) instead of PowerShell/WPF. Same dark DSH look, bottom-right placement, click-to-focus, × close, auto-close on return, foreground suppression, client attribution, sound and `traceFile` diagnostics.
- X11 probing via `libX11` (`_NET_ACTIVE_WINDOW` / `_NET_WM_PID` / `_NET_CLIENT_LIST`): foreground process and title detection, find window by title or process, and `_NET_ACTIVE_WINDOW` activation (with unminimize).
- `notify-send` fallback when GTK 3 / PyGObject is unavailable.
- Linux DSH process names (`dsh`, `dsh-desktop`, `deepseek-harness`) and `.exe`-suffix-insensitive process matching, so one `clientProcesses` list works across Windows and Linux.
- `buildLinuxScript`, `buildLinuxProbeScript`, `buildLinuxPayload`, `spawnLinuxDialog`, `isDshProcess` and `LINUX_DSH_PROCESSES` exports; new Linux test suite.

### Changed

- `spawnDialog` dispatches to the Linux renderer on Linux; `drain()` no longer rejects Linux with "Windows-only".
- READMEs, locales and package metadata now document both platforms.

### Known limitations

- Wayland: the card still shows, but foreground detection and window activation are unavailable, so it does not auto-close or jump back on click.

## [0.1.6] - 2026-10-29

### Added

- **Client attribution (L2)**: each session remembers the process name of the app that started it (foreground process sampled when the root agent enters `running`), so a card stays quiet while that app is in front — e.g. Obsidian driving DSH through Claudian. New config: `attributeByClient` (default `true`) and `clientProcesses` (default `[]`, e.g. `['Obsidian.exe']`).
- Cards compare the foreground **process name** (`DeepSeek Harness.exe` or the attributed client) before the title fallback; click-to-focus targets the attributed client's window, falling back to the DSH window.

### Changed

- Foreground diagnostics text: `skip: client foreground exe=… title=…` and `auto-close: client foreground exe=… title=…` (was `dsh foreground title=…`).
- `dshWindowTitleMarker` is now a fallback only; process matching takes precedence.

### Known limitations

- Attribution is sampled once, when the root agent starts; a session whose client could not be determined falls back to the DSH-only rule, so its card stays quiet while the DSH window is in front even if the run was started elsewhere.

## [0.1.5] - 2026-10-28

First release of `dsh-popup-cards`, based on
[`dsh-popup-notify`](https://github.com/yiumanlenong/dsh-popup-notify) 0.1.4 by
yiumanlenong (MIT). The event integration comes from upstream; the presentation
and the interaction model are new.

### Added

- DSH-styled card: dark `#2C2C2E` panel, 12 px radius, 1 px `#1FFFFFFF` border,
  soft shadow, 160 ms fade-in, fixed to the bottom-right corner of the primary
  display's work area (24 px above the taskbar).
- Card body intentionally limited to two facts — task name (session title) and
  confirmation type — plus a small configurable hint line.
- Click-to-focus: clicking the card brings the DSH window to the front (restoring
  it if minimised) and then closes the card.
- Close button: a top-right `×` closes the card without switching back to DSH.
- Auto-close on return: while a card is open the foreground window is polled
  (default 400 ms); coming back to DSH closes the card by itself.
- Foreground suppression: no card while the DSH window is already in front.
- `durationMs` for toast-style auto-dismiss (`0` keeps the card until clicked).
- `title`, `testOnStart` and `traceFile` self-test/diagnostic switches.

### Changed

- Replaced the `MessageBox` used by upstream with a WPF `Window` (same
  `powershell.exe` + `-EncodedCommand` transport).
- Sound is off by default and is now a single toggle.
- Removed the upstream message-template options (`approvalMessage`,
  `approvalReasonSuffix`, `questionMessage`, `questionCountSuffix`,
  `planReviewMessage`, `completeMessage`, `completeReasonSuffix`,
  `projectSuffix`, `plainDialog`): the card no longer renders message bodies.
- Hint text defaults to `点击回到 DSH`.

### Fixed

- Approvals no longer silently skip the plugin when the DSH Web bridge answers
  first: the `approval/request` listener is registered with `prepend` and still
  calls `next()`, preserving fail-closed behaviour.
- The card's border no longer renders pale yellow (WPF colours are
  `#AARRGGBB`; the border uses `#1FFFFFFF`, not `#FFFFFF1F`).

## [0.1.4] — upstream

MessageBox-based notifications for approvals, questions, plan reviews and run
completion. See the upstream
[repository](https://github.com/yiumanlenong/dsh-popup-notify) for its history.
