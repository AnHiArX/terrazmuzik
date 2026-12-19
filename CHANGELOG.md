# Changelog

The public download page records the archive people install. Source changes are listed here. Versions follow MAJOR.MINOR.PATCH.

## 0.3.5 - 2026-12-19

- UpNext sits beside Next on the main page and on the remote. Tap it to see the songs still waiting after the one that is playing.

## 0.3.4 - 2026-12-17

- Ubuntu 26.04 ships Python 3.14. An environment built on the previous Python still starts, and then Cast reports that it is not installed. `sh refresh-python.sh` rebuilds that environment for the current Python and leaves the Plex login in place. `./serve.sh` runs that check before it starts.
- Cast loads protobuf's pure Python backend, which is the backend that works on Python 3.14.

## 0.3.3 - 2026-12-09

- The sound list adds This device and Bluetooth, on the main page and on the remote page (`/remote` and `/remote.html`). This device plays through the phone, tablet, or computer's current speakers or headphones. Bluetooth plays through a headset that device is already using. On a browser that can list audio outputs, Bluetooth can ask which one. On the remote, Play starts the sound on that iPad.
- Cast speakers, the server queue, shuffle, decades, genres, the playback PIN, and the old-browser remote stay. A Cast speaker still blends the last 5 seconds and keeps playing if the screen sleeps. This device starts the next song when the current one ends, and it stops if that page sleeps.
- The browser receives the song through the player. That address does not include the Plex token.

## 0.3.2 - 2026-12-05

- The player uses the computer's first private LAN address for the crossfade mix. It no longer prefers one subnet. Set `TERRACE_ADVERTISE_HOST` when the computer has more than one LAN address.
- Donation links in this repository point at the LigaNode PayPal page.

## 0.3.1 - 2026-12-05

- TerrazMuzik is released under the MIT License. `LICENSE` and `NOTICE` are in the repository and in the download archive.
- The Mac setup window starts with an empty local music path. It no longer suggests a folder from the author's computer.
- `NOTICES.txt` inside the archive states the MIT License.
- The source tree ignores `data/`, local backups, and the built Mac app.

## 0.3.0 - 2026-11-27

- Setup from Windows (`install/setup-windows.cmd`) and from Linux (`install/setup-linux.sh`), using the same installer as the Mac window.
- The setup text leads with an iPad that can no longer be updated, and with old browsers.

## 0.2.0 - 2026-11-27

- Download archive of the player, the Mac setup window, and the three Linux installers.
- If the music copy fails, setup finishes and reports the reason.

## 0.1.0

- First preview of the download page and archive.
