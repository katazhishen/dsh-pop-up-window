# dsh-popup-cards

> As the second author, I only adapted the plugin for Linux and improved the visual presentation.  
作为第二作者，我只优化了在 Linux 系统上的适配，并优化了展示效果。

[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![platform: Windows / Linux](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-0078D4.svg)](#requirements)
[![DeepSeek Harness](https://img.shields.io/badge/DeepSeek%20Harness-%E2%89%A50.2.1--rc.2-4D6BFE.svg)](https://github.com/topics/dsh-plugin)
[![topic: dsh-plugin](https://img.shields.io/badge/topic-dsh--plugin-4D6BFE.svg)](https://github.com/topics/dsh-plugin)

Topmost desktop cards (Windows and Linux/Ubuntu) that tell you when DeepSeek Harness needs you — while you are looking at another app.

When a tool asks for permission, the model asks a question, a plan waits for review, or a run finishes, a small card appears in the bottom-right corner of your screen. It looks like the DeepSeek Harness client (rounded panel, slightly larger on Linux), stays until you deal with it, and never blocks the agent turn. On Linux/Ubuntu the card slides in from the bottom-right and its colors breathe between dark and light along a cosine curve.

[中文说明](README.zh-CN.md)

![Popup card in the bottom-right corner](assets/screenshots/01-card.png)

## Why

DeepSeek Harness already shows approvals and questions in its own window. That is useless when you are editing code in another app, reading a browser tab, or waiting for a long build. This plugin brings that moment to your desktop with a card that survives window switching, and lets you jump straight back:

- **Click the card** → jump back to this session's DSH conversation: on Linux the browser window is activated and its tabs are cycled until the one whose title carries the session title and the DSH marker is in front; then the card closes.
- **Click the × in the top-right corner** → the card closes, and DSH stays where it is.
- **Switch back to the matching conversation yourself** → the card closes only when this session's conversation tab is in front; another browser page or another DSH conversation does not close it.
- **Never return and never close it** → the card stays put (default `durationMs: 0`); it does not disappear on a timer.
- **Already looking at DSH** → nothing pops up (the in-app prompt is enough).

The card itself only carries two facts, by design: **which task** and **what kind of confirmation** it is. No message bodies, no tool arguments, no code.

## Install

Requirements: Windows 10/11 with PowerShell 5.1, or Linux/Ubuntu with an X11 session and `python3` + `python3-gi` (GTK 3); DeepSeek Harness `>= 0.2.1-rc.2`.

**Desktop app (recommended).** Settings → Plugins → Install, and paste the repository URL:

```
https://github.com/katazhishen/dsh-pop-up-window
```

**Command line.** From the profile directory (the desktop profile is managed by the app):

```sh
dsh plugin --profile desktop add https://github.com/katazhishen/dsh-pop-up-window
```

**Local checkout.**

```sh
dsh plugin --profile desktop add link:D:\path\to\dsh-popup-cards
```

The plugin loads immediately after installation — DSH hot-reloads profile patch files, so no restart is needed.

> Naming: the plugin package is `dsh-popup-cards` and the package name matches `name:` in `cordis.patch.yml`. This fork lives in the `dsh-pop-up-window` repository; install from the URL above — a local checkout directory name does not matter.

> Windows and Linux (X11) are supported. On macOS the plugin loads but skips popups (a warning is written to the DSH log). On Wayland the card still shows, but foreground detection/activation degrades gracefully (no skip, no click-to-focus).

## Configuration

Everything is optional. Add overrides to your profile's `cordis.patch.yml` — the object replaces the defaults, so repeat any key you still want:

```yaml
- id: popup-notify
  config:
    sound: true
    durationMs: 8000
    hintText: '点击回到 DSH'
```

| Key | Default | Meaning |
| --- | --- | --- |
| `notifyOnApproval` | `true` | Pop when a tool waits for permission. |
| `notifyOnQuestion` | `true` | Pop when the model asks a question or submits a plan for review. |
| `notifyOnComplete` | `true` | Pop when a root agent goes from `running` to `idle`. |
| `ignoreSubagents` | `true` | Stay quiet for sub-agents, background delegations and workflow workers. |
| `skipWhenDSHFocused` | `true` | Skip the card while DSH (or the client that started the session) is in the foreground. |
| `dshWindowTitleMarker` | `— DeepSeek Harness` | Title fallback: a matching window title also counts as DSH. |
| `attributeByClient` | `true` | Remember which client started each session (foreground process name) and stay quiet while it is in front. |
| `clientProcesses` | `[]` | Client process names that take part in attribution, e.g. `['Obsidian.exe']` on Windows or `['chrome']` on Linux; DSH itself must not be listed. |
| `activateDSHOnClick` | `true` | Clicking the card returns to this session's DSH conversation (on Linux it switches browser tabs) before closing. |
| `autoCloseOnDSHFocus` | `true` | Close the card when you return to the session's client (or DSH) on your own. |
| `foregroundPollMs` | `400` | Foreground check interval while a card is open (clamped to 100–2000). |
| `sound` | `true` | Play a cue when a card opens: on Linux a bright "ding" for approval/question/plan/self-test and a falling "dong" for a finished run; on Windows the system Asterisk sound. |
| `durationMs` | `0` | Auto-close after N ms; `0` keeps the card until you click it. |
| `hintText` | `点击回到 DSH` | Small third line; set to `''` to hide it. |
| `completeCooldownMs` | `10000` | Minimum gap between two "run finished" cards for the same session. |
| `title` | `DeepSeek Harness` | Task name used by the self-test card. |
| `testOnStart` | `false` | Pop one card on load to prove the PowerShell path works. |
| `traceFile` | `''` | Append diagnostics (why a card opened, skipped, closed) to this file. |

### Self-test

```yaml
- id: popup-notify
  config:
    testOnStart: true
```

Reload the profile and one card appears immediately. The self-test card skips the foreground suppression and never auto-closes, so you can inspect it; click it (or the ×) to dismiss. Set `testOnStart: false` to stop.

## Behaviour details

The card is a borderless, always-on-top WPF window hosted by a short-lived `powershell.exe` (hidden, `-NonInteractive`, script passed via `-EncodedCommand`). It is positioned 24 px above the bottom-right corner of the primary display's work area, so it never covers the taskbar, and it fades in over 160 ms. On Linux/Ubuntu the GTK 3 card uses the same placement, slides in while fading (320 ms, ease-out), and pulses its palette between dark and light with a 4 s cosine wave.

- **One card at a time.** Later notifications queue; the next one opens when the current one closes.
- **No focus stealing.** The window does not activate itself.
- **Detached process.** A card lives in its own process, so a long approval wait never blocks a turn. The plugin only tracks the process exit to drain the queue.
- **Fail-open.** If the foreground check or the Win32 helper fails to compile, the card still shows; a broken detector never eats a notification.
- **Closing is never "answering".** Dismissing a card does not approve anything — you still answer in DSH. Cards are a reminder, not a remote control.

Foreground detection is primarily **process based**, with the window title only as a fallback: every time you send a message (root agent enters `running`) the plugin records the foreground window's process name against that session, and the card compares `DeepSeek Harness.exe` first, then that session's client process (e.g. `Obsidian.exe`). A title match still suppresses the card when the process name cannot be read.

## How it works

The plugin listens to three Cordis events and never replaces DSH's own UI:

| Event | What it means |
| --- | --- |
| `approval/request` (waterfall) | A tool needs your approval. Registered with `prepend` and always calls `next()`, so the built-in bridge still answers it. |
| `tools/pre-execute` (waterfall) | `ask_user_question` → "question", `exit_plan_mode` → "plan review". Always calls `next()`, so the tool still runs. |
| `agent/status` | `running → idle` for a root agent → "run finished"; the `running` edge also records the session's client attribution. |

The first line of the card is the session title (`ctx.get('sessionTitle')`), falling back to the working-directory name, then to the first 8 characters of the session id.

## Requirements

- Windows 10 or 11, or Linux/Ubuntu with an X11 session.
- Windows: PowerShell 5.1 (`powershell.exe`), which ships with Windows.
- Linux: `python3`, `python3-gi` (GTK 3) and `libX11` — all standard on Ubuntu desktops. Without GTK the plugin falls back to `notify-send`; without X11 the card still shows but cannot detect or focus windows.
- DeepSeek Harness `>= 0.2.1-rc.2`.
- No npm dependencies, no native modules, no build step, no network access.

## Limitations

- **Windows and Linux (X11) only.** macOS falls back to "no popup" (logged once per spawn). On Wayland, foreground detection and window activation are unavailable, so the card still appears but does not auto-close or jump back on click.
- **Not actionable.** The card cannot approve or reject; it only tells you something is waiting.
- **Attribution is a heuristic.** The session's client is inferred from the foreground process at the moment you send a message; it is sampled once, on the root agent's `running` edge. Switching windows while the run is in progress does not change it, but messages forwarded from a browser (or sent while the foreground is something else) fall back to the DSH-only rule — such an unattributed card stays quiet while the DSH window is in front, even if the run was started elsewhere. `dshWindowTitleMarker` remains a title fallback.
- **Not a notification centre.** No history, no badge, no per-type styling: that is deliberate, so the card stays a glanceable prompt.
- **PowerShell startup.** Creating a card costs roughly the cold-start of `Add-Type`/WPF (a few hundred milliseconds); cards are serialized, so bursts queue instead of racing.

## Development

```sh
npm test          # node --test: pure functions + config/metadata checks
npm run pack:check
```

The test suite runs without Windows: it asserts the generated PowerShell/Python scripts contain the expected gates and handlers, checks locale/manifest metadata, and (when `DISPLAY` is set on Linux) shows a short-lived card through the real renderer. Rendering a card needs Windows + PowerShell or Linux + GTK 3.

Report bugs: <https://github.com/katazhishen/dsh-pop-up-window/issues>.

## Attribution

This project is based on [dsh-popup-notify](https://github.com/yiumanlenong/dsh-popup-notify) by **yiumanlenong** (MIT). The upstream copyright notice is kept in [LICENSE](LICENSE); the card UI, the interaction model and the fixes listed in [CHANGELOG.md](CHANGELOG.md) were added here.

## License

[MIT](LICENSE)
