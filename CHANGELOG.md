# Changelog

All notable changes to Homa Lawn. The format follows [Keep a Changelog](https://keepachangelog.com/)
and the desktop tool uses [Semantic Versioning](https://semver.org/). The phone app's releases are
numbered by build (`build-<N>`); each desktop release names the phone build it was made with.

## Unreleased

### Phone app

- **Lawnchair 16-dev `7405417`** (nightly of 2026-12-21, 75 upstream commits on from `c4fe52d`):
  upstream's fixes (folder drop and empty-preview crashes, widgets, the all-apps search keyboard,
  dock spacing, an ANR on popup restore) and its new options (folder cover mode, folder animation
  speed, single-app folders in the drawer), which `homalawn prefs` now lists.
- **A choice list shows the choice before it closes** (patch 0042). In every list setting and
  gesture the tapped row turns selected and the sheet closes a quarter second later; with the
  phone's animations off the sheet used to vanish in the same tap, so nothing showed the choice.
- **The gallery from the computer** (patch 0041). `homalawn gallery put FILE` and MCP
  `phone_gallery_put` save a picture or video in the phone's gallery without opening any app, for
  example a cover to pick inside an app; `gallery delete` / `phone_gallery_delete` remove it again
  (only what Homa Lawn saved).

### Desktop tool

- **Screen reads are never stale.** Every screen action waits until the phone's screen stops
  changing and returns it with fresh ids; `screen tree` and `screen shot` wait the same way. Before,
  a read right after a tap could still show the screen from before it.

## 0.2.0

### Phone app

- Built on a newer Lawnchair 16-dev (`c4fe52d`, 2026-11-11, was `59396cd` of 2026-11-02). From
  upstream: fewer launcher crashes (dropping items on the home screen, pinning shortcuts, folders
  with an empty preview, the widget picker on Android 13, starting the home screen on Android 14+),
  no more hang after a crash in some languages, faster first start on installs outside Play, and
  an optional "Tilt to swipe pages" setting while rearranging the home screen.

- **Android 17: Local network** (patch 0037). Android 17 blocks the link of an app like Homa Lawn
  until it may use the local network, so no computer could reach the phone, not even to pair. Homa
  Lawn now asks for it with its first prompt and again from **Pair a computer**, shows it as a
  needed permission (settings › **Permissions** › **Local network**) and in the **Setup reminders**
  notification, and reports it to the computer. Android 16 and older are unchanged.

- **The same phone after a reinstall** (patch 0038). The phone tells a paired computer a stable id
  of the device (derived from Android's id for the app, never the id itself), which survives
  reinstalling Homa Lawn or clearing its data.

- **Sharing files from the computer** (patch 0039). `launcher.share` and `launcher.share_chunk`
  receive a video or picture over the link in 8 MiB pieces, place it into `Movies/Homa Lawn` or
  `Pictures/Homa Lawn`, and open the target app's share screen when Homa Lawn is the default home
  app and the phone is unlocked.

- **Link, pairing, update and export hardening** (patch 0040). Connection limits run before thread
  allocation; IPv6 pairing rate-limits group `/64` prefixes; pairing results are isolated per peer
  and unrevealed pairing slots expire after 10 seconds unless extended by `pair.reveal`;
  `launcher.ping` reports `link_fp` for USB setup verification; Nova backup conversion caps
  unpacked archives at 128 MiB; failed update uploads no longer overwrite an already staged APK;
  and exported database files use unique names.

### Command line and agents

- **Two-sided pairing confirmation.** Pairing now confirms the four words on both screens: **Accept**
  on the unlocked phone and **Confirm** in the Homa Lawn window (or answering yes in `homalawn pair`;
  `homalawn setup` over adb verifies the phone's certificate fingerprint over the cable). Cancelling
  or rejecting on the computer unpairs cleanly before saving the pin.
- **Omarchy agent registration and Antigravity (`agy`).** `homalawn desktop install` now adds Homa
  Lawn's MCP server to Antigravity (`~/.gemini/config/mcp_config.json`), avoids triggering lazy
  downloads on Omarchy `mise` shims (`omp`, `hermes`, `openclaw`), preserves symlinked agent config
  files, and registers Claude Code across secondary Omarchy agent accounts.
- **One queue per phone for agents.** An agent session reserves a phone for a task with `claim`
  (`phone_claim`; waits in line, default 5 minutes, and says who holds the phone), gives back every
  phone it holds with `release` (`phone_release`), and `queue` (`phone_queue`) shows who holds each
  phone. Any phone action by an agent on a free phone reserves it by itself; on a phone another
  session holds it fails with `phone_busy` and names the holder. A reservation frees itself when its
  session ends (immediately when a window chat turn finishes) or after 10 minutes without an action.
  Commands you type yourself are never queued. The service must be running, else the action stops
  with `queue_down`. `homalawn setup` run by an agent reserves the phone too.
- `share FILE --app PACKAGE` (`phone_share`): put a video or picture into the phone's gallery and
  open an app's share screen with it. Big files go in 8 MiB pieces, over the Homa Lawn link only.
- `install APK` (`phone_install`): install a test app over the phone's own adb connection, matched
  by the phone's identity, never on another phone.
- **Multi-phone snapshot and wallpaper isolation.** Snapshot names avoid same-second collisions,
  held wallpaper state is tracked per phone instead of globally, and snapshot folders and files are
  created with private (`0700` / `0600`) permissions and validated names.

- A wallpaper that cannot be saved first no longer stops a change. A look, `wallpaper`, `undo` and
  `snapshot restore` replace it anyway, keep whatever part could be saved, and add one line:
  "The previous wallpaper could not be saved, so undo will not bring it back." Nothing asks and
  nothing fails; `--no-backup` / `no_backup` is gone (the save is always tried and never blocks).

- `homalawn setup` allows **Local network** on an Android 17 phone before pairing, and a pairing
  that times out names it as the likely cause.
- Pairing a phone again after Homa Lawn was reinstalled on it replaces its earlier pairing
  instead of adding a second, forever offline entry with the same name (`homalawn phones`, the
  window's phone picker); the pairing says "Replaced the earlier pairing of <phone> (Homa Lawn was
  reinstalled on it)." A phone paired before this learns its id the next time it is reached, so
  its next reinstall is caught too. Duplicates made before this change stay until unpaired.

### Desktop window

- **Omarchy theme overlays and plain-text agent replies.** Wallpaper & style supports Omarchy user
  theme overlays (merging stock backgrounds and colors) and filters out video backgrounds; the
  Agents chat renders replies as plain text so remote markdown images are never fetched; and Escape
  closes open folders, rails and confirmation bars step by step before closing the window.
- The Overview shows **In use** on a phone an agent session holds, with who holds it and how many
  wait.
- Wallpaper & style no longer asks **Replace current wallpaper?**: Apply goes ahead when the current
  wallpaper cannot be saved, and the result carries the one line saying undo will not bring it back.
- The Overview's **Permissions**, Add phone's steps, and the bar's warning include **Local network**
  (from phone apps that report it).
- A phone still on the app from before the rename now says so ("Old app": remove it from the
  phone, then add the phone again) instead of an error pointing at `homalawn update`, which
  refuses that app.

### Setup and packaging

- The check right after pairing waits for the phone's pairing screen to close instead of failing
  with "pairing_open" (seen on an Android 17 phone).
- `XDG_CONFIG_HOME` and `XDG_DATA_HOME` are respected; `homalawnd.service` orders after
  `wayland-session-waitenv.service`; Python 3.14 is tested in CI; and built wheels/sdists exclude
  development-only test harnesses.

## 0.1.0 — first public release

The first public release of Homa Lawn: an Android home screen built on Lawnchair 16, run from an
Omarchy computer.

### Phone app

- **Homa Lawn**, a build of Lawnchair 16 with a control layer on top: its own app (`app.homalawn`),
  its own name and icon (a phone on a sunset hill), signed with Homa Lawn's release key, updated in
  place with a version that grows with every build.
- **Settings in three groups**: **Your computer** (Computers, Wallpaper & style, Permissions),
  **Launcher** (Lawnchair's own settings, untouched) and **About**.
- **Computers**: every paired computer with **Online now** or **Last seen …**; tap one for its
  details and **Forget**; **Pair a computer**; **Forget all computers**.
- **Wallpaper & style**: the lock screen and the home screen each take one of the theme's
  wallpapers, a gradient made from its colors, or keep what they have, with a darken / lighten
  layer and parallax. **Source** picks which computer's wallpaper & style shows when several are
  paired (**Latest change** or one computer). One Apply bar; **Replace current wallpaper?** when the
  current wallpaper cannot be backed up.
- **Permissions**: Home app, Run in background and Notifications (needed), Screen control and
  Install updates (optional), each with its state, why it matters, and a tap to the right Android
  page. The settings row says **All set** or what needs attention.
- **Screen control** (optional): a paired computer or its agent can read and operate the screen
  of any app, through an accessibility service you switch on yourself.
- **Notifications only when a tap is needed**, in one group "From your computer": Pairing
  requests, Setup reminders and App updates. Nothing stays in the notification shade.
- **Launcher additions**: a "Search (instant)" gesture (app search with the keyboard up at once;
  a tap on the empty page closes it), a setting for the gap between icon and label, monochrome
  icons without an icon pack, tinted to the launcher's colors, and reordering home pages in edit
  mode that really moves the pages.
- The test build is labelled **Homa Lawn Test** and installs next to the release.

### Desktop window

- **A bar icon** in omarchy-shell: connected, offline, service down, a phone that needs attention,
  and updates in its tooltip.
- **The Homa Lawn window**: a phone picker at the top of the rail (your phones and **Add phone…**),
  and per phone **Overview**,
  **Home screen**, **Wallpaper & style**, **Search & gestures**, **History** and **Agents**, plus
  **Service**.
- **Add phone › New phone**: a QR code the phone's camera opens to download Homa Lawn, the taps
  on the phone, and **Pair** with four words to compare. **This phone already has Homa Lawn** pairs
  one that runs it.
- **Overview**: connection, the app version with **Update available** and **Update app**, the
  phone's permissions, its addresses (add a Tailscale name to reach it away from home), **Unpair**.
- **Home screen**: drag apps and widgets onto a picture of the phone drawn from its real
  measurements, make folders, change the grid, icon and label sizes, add pages.
- **Wallpaper & style**: **Source** (Follow Omarchy, Fixed theme, Off), **Wallpaper** for the lock
  and home screens with a crop frame, **Colors & icons**, and a live preview.
- **Search & gestures**: the drawer's search sources and the home-screen gestures.
- **History** with plain titles ("Home screen: 3 changes") and **Restore**; **Undo** in the header.
- **Agents**: a chat with your Omarchy default coding agent using only Homa Lawn's tools, recent
  agent changes with Restore, coding agents with **Connect**, and recipes.
- One pattern everywhere: changes are a draft until **Apply**; questions are asked in place before
  anything that cannot simply be undone.

### Command line and agents

- `homalawn`: `phones`, `pair`, `unpair`, `status`, `connect`, `addresses`, `setup`, `update`,
  `layout get/apply`, `apps`, `place`, `remove`, `folder create`, `widgets`, `widget add`, `grid`,
  `prefs`, `look`, `wallpaper` (home, lock or both, cropped to the screen), `screenshot`, `undo`,
  `snapshot save/list/restore`, `nova-import`, `screen …`, `desktop install/uninstall`, `serve`,
  `mcp`, and `--version`.
- **Undo across everything**: every change to the home screen, a setting, the grid, the wallpaper
  or Wallpaper & style is saved first and can be undone; each snapshot belongs to one phone.
- **Nova Launcher import**: move a `.novabackup` home screen onto the phone, undoable.
- **Several phones and several computers**: name a phone with `--phone`; each phone keeps its
  addresses and learns its Tailscale addresses.
- **`homalawn mcp`**: the operations and screen control as tools for AI agents, with `phone_list`
  and `phone_select`, safety rules handed to the agent, and recipes for jobs inside other apps
  (shipped in the package).

### Install and updates

- `uv tool install git+https://github.com/g00rek/homalawn.git`, then `homalawn desktop install`:
  it checks for Omarchy first, says each step, starts the service and adds Homa Lawn's tool server
  to the coding agents it finds (`--no-agents` skips it; `desktop uninstall` takes it out and says
  what stays).
- **No building needed**: the phone app comes from the newest GitHub release, checked by SHA-256
  and signing certificate before it is used.
- **First install by QR code**, no developer options or cable; `homalawn setup --new` does
  everything over Wireless debugging for test phones.
- **Updates over the link**: silent once **Install updates** is allowed; a locked phone installs at
  its next unlock.
- Building from source is optional: `scripts/build-lawnchair.sh` (the test build without a key),
  `scripts/make-signing-key.sh` for your own key, `scripts/release.sh` for draft releases.

### Security

- **The link**: TLS 1.3 with pinned certificates on both sides, directly over your network or
  Tailscale; no cloud, no telemetry. Unpaired computers learn nothing about the phone.
- **Pairing needs a person**: four words on both screens and **Accept** on the unlocked phone;
  taps from overlays, accessibility or the notification do not count; requests are rate-limited.
  Screen control is paused while a pairing request is open, so a paired computer can neither
  tap **Accept** nor read the words.
- **Updates** are accepted only for the same app, signed with the same key, not older, with a
  matching checksum.
- Access is removed from either side: **Forget** on the phone, **Unpair** on the computer.
