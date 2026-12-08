# Agents (MCP)

This guide covers Homa Lawn's tool server for AI coding agents: how it gets connected to your
agents, the tools it offers, the safety rules agents are given, and the recipes.

`homalawn mcp` is a tool server (Model Context Protocol, over stdio) that gives an agent the same
powers as the `homalawn` command, as typed tools: read and change the home screen, and, with
**Screen control** switched on on the phone, read and operate the screen of any app. Nothing has to
keep running: the agent starts the server when it needs it. It logs to stderr only.

## Connecting a coding agent

**It happens by itself.** `homalawn desktop install` adds the server to every supported coding agent
it finds on this computer and names them; the Homa Lawn service adds it to agents you install later.
Supported: Claude Code, Codex, Gemini, Hermes, GitHub Copilot CLI, Grok, Pi, Oh My Pi, Cursor CLI,
Crush and OpenClaw. Each is registered with its own `mcp add` command or in its own config file,
under the name `homalawn`, running `homalawn mcp`.

**To turn that off**, install with `homalawn desktop install --no-agents`: nothing is added, now or
later. Homa Lawn remembers what it added (`~/.local/state/homalawn/agents.json`), so:

- `homalawn desktop uninstall` removes exactly those entries and nothing else;
- an entry you remove yourself is never added back on its own.

**To connect one by hand**, use **Connect** in the window's **Agents › Coding agents**, or register
a stdio server whose command is `homalawn mcp` in any MCP client. For example, in Claude Code:

```sh
claude mcp add --scope user homalawn -- homalawn mcp
```

To pin a server to one device, set `HOMALAWN_PHONE` (a paired phone) or `HOMALAWN_SERIAL` (an adb
device, for example a test emulator) in its environment.

The window's **Agents** section also has a chat with your Omarchy default agent that uses only
these tools; see [desktop-window.md](desktop-window.md#agents).

## Which phone

With one phone paired it is used by itself. With several, the agent calls `phone_list` (each
phone's name, whether it is connected, and which one the tools work on) and `phone_select` to pick
the one you mean. `HOMALAWN_PHONE` and `HOMALAWN_SERIAL` work as for the command.

## Tools

| Tool | What it does |
|---|---|
| `phone_list` / `phone_select` | the paired phones / work with this one from now on |
| `phone_status` | how the phone is reached and whether Homa Lawn answers |
| `phone_apps` | launchable apps |
| `phone_widgets` | widgets that can be added (default size, provider, label) |
| `phone_layout` | the home screen as JSON; each widget has a state (ready, needs setup, needs permission, loading) |
| `phone_prefs` | the launcher's settings |
| `phone_snapshots` | History, newest first |
| `phone_screenshot` | a screenshot, saved full size under `~/Pictures` (the server keeps its last 20) and returned scaled to 1280 px |
| `phone_place` | put an app at a cell (moves it if it is already there) |
| `phone_remove` | remove an app or item from the home screen |
| `phone_folder_create` | a folder holding the given apps |
| `phone_widget_add` | add a widget; returns within about 15 s, saying if it still needs its setup screen or a person's tap |
| `phone_layout_apply` | replace the whole home screen with a layout in `phone_layout`'s shape |
| `phone_grid` | set the grid (columns × rows) |
| `phone_nova_import` | move a Nova Launcher home screen (.novabackup) onto the phone; `dry_run` only reports |
| `phone_pref_set` | set a launcher setting |
| `phone_wallpaper` | set the home, lock or both wallpapers from an image file on this computer |
| `phone_snapshot_save` / `phone_snapshot_restore` | save the home screen under a name / restore a point in History |
| `phone_claim` / `phone_release` / `phone_queue` | reserve the phone for this session (waits in line) / give back every phone it holds / who holds each phone and who waits |
| `phone_share` | put a video or picture into an app's share screen on the phone |
| `phone_gallery_put` | save a picture or video in the phone's gallery, opening no app (for example a cover to pick in an app) |
| `phone_gallery_delete` | remove a picture or video `phone_gallery_put` saved |
| `phone_install` | install an APK on the phone over adb (for testing apps) |
| `phone_undo` | undo the last change on this phone; repeat to go further back |
| `screen_status` | is screen control on? |
| `screen_tree` | what is on the screen: items with ids (`n12`) and center points |
| `screen_tap` / `screen_long_press` | tap / touch and hold an item or a point |
| `screen_swipe` | swipe between two points |
| `screen_type` | put text into a field (replaces what it holds) |
| `screen_key` | back, home, recents, notifications, quick_settings |
| `screen_launch` | open an app by package name |
| `screen_shot` | a screenshot through screen control (any app), saved and returned like `phone_screenshot` |
| `recipe_list` / `recipe_get` | the recipes for jobs inside other apps / one recipe in full |

## Sharing the phone: the queue

Several agent sessions can work on the same computer, and a phone can only do one job at a time. So
the Homa Lawn service keeps one queue for each phone.

- **Reserve it for a task.** `phone_claim` (command `homalawn claim [--wait MINUTES]`) reserves the
  selected phone for the session. If another session has it, the call waits in line, says its place
  and who holds the phone, and gives up after `--wait` minutes (default 5; an agent's `wait_minutes`
  goes up to 30). Call it again to keep your place. `phone_release` (`homalawn release`) gives back
  every phone the session holds, and leaves every line it waits in, when the task is done.
  `phone_queue` (`homalawn queue`) shows who holds each phone and who waits.
- **It also happens by itself.** Any phone action by an agent on a free phone reserves it. On a phone
  another session holds, the action fails with `phone_busy` and names the holder: the name of its
  Herdr tab (a terminal manager, when used), or its folder ("Homa Lawn chat" for the window's chat). An MCP server and the commands
  one Claude Code session runs count as one session. The agent is told to call `phone_claim` and never to work around it.
- **It frees itself.** The reservation ends when the holding session's process ends, or after 10
  minutes without an action.
- **Your own commands are never queued.** A command you type yourself, with no agent session behind
  it, goes straight to the phone. The window's Agents chat queues like any other session.
- **The service must be running** (`homalawn desktop install`, or `homalawn serve`). Without it an
  agent's phone action stops with `queue_down`. `homalawn setup` run by an agent reserves the phone
  for the run.

The window's **Overview** shows **In use** on a phone that is held, with who holds it and how many
wait.

## Sharing a video or picture

`phone_share` (`homalawn share FILE --app PACKAGE [--text TEXT]`) takes a video or picture file on
this computer, puts it into the phone's gallery (Movies/Homa Lawn for a video, Pictures/Homa Lawn for
a picture) and opens that app's share screen with it, for example `--app com.instagram.android`.
`--text` goes along as the shared text. You finish the post in the app. A big file goes over the
link in pieces of 8 MiB, and every piece keeps the phone reserved, so a long film never loses it.
Sharing goes over Homa Lawn's link only: over adb it says the link does not answer and sends nothing.
It needs phone build 364 or newer (patch 0039), Homa Lawn set as the default home app, and the phone
unlocked; an older app says it is too old and nothing is copied. If the app is not on the phone or
takes no such file, it says so.

## Putting a picture in the gallery

`phone_gallery_put` (`homalawn gallery put FILE`) saves a picture or video from this computer in the
phone's gallery (Pictures/Homa Lawn or Movies/Homa Lawn) and opens no app, for example a cover an
app then picks from the gallery. It answers the name the gallery gave the file (Android adds " (1)"
when the folder already has one of that name) and its uri. `phone_gallery_delete`
(`homalawn gallery delete URI`) removes it again; it removes only what Homa Lawn saved. Link only,
like sharing; needs phone build 372 or newer (patch 0041).

## Installing a test app

`phone_install` (`homalawn install APK`) installs an APK on the phone over the phone's own adb
connection from this computer. The adb device is matched to the phone by its identity, so it never
lands on another phone. If that phone is not on adb from this computer, it says to connect it with
`homalawn connect` first.

## Safety rules

The server hands the agent its rules when it connects, and the command's rules apply underneath:

- Every home-screen change is saved to History first, and `phone_undo` reverts it. Changes made
  by an agent are listed in the window's **Agents › Recent agent changes**, each with **Restore**.
- Layouts are checked against the grid; the agent is told never to apply a layout it did not build
  from a fresh `phone_layout`.
- These taps belong to you, on any phone: **Accept**, **Allow**, **Install**, **Buy**, pairing or
  permission buttons, password or payment entry, and **Create** (or its "Always allow" box) on
  Android's widget dialog. The agent is told never to make them, but to ask you and then check.
- The agent stops and tells you, instead of working around it, at `screen_off` (screen control is
  off), a wrong certificate, closed pairing, `pairing_open` (the phone is showing a pairing
  request, which only a person answers) and anything asking for a password, payment, install or
  permission.
- `force` is used only after you agree.
- Pairing is not a tool. A named adb device never reaches the link.

Screen control is off until you switch it on on the phone, and it cannot see views apps mark as
sensitive (banking, passwords) on Android 14 and newer.

## Recipes

Recipes are written procedures for jobs inside other apps: allowing a new widget (Android's Create
dialog), adding a clock widget, using an icon pack, moving a Nova Launcher home screen, and adding
a Home Assistant widget. They ship inside the `homalawn` package
([`src/homalawn/recipes/`](../../src/homalawn/recipes/); format in its
[README](../../src/homalawn/recipes/README.md)), so they are there with any install.
`HOMALAWN_RECIPES` names another folder to read instead.

Each recipe says whether it has been walked through on a phone (`verified`); the window lists only
verified ones; an agent sees them all, with the unverified ones marked so it checks each step.
