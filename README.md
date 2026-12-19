# TerrazMuzik

TerrazMuzik is a room player for a music library on a computer you control. A small service on the home network holds the queue. A Cast speaker can play the sound, and so can the phone, tablet, or computer that has the page open. That device uses its current speakers, headphones, or a Bluetooth headset it is already using. Nothing is installed on that device.

Works with Plex. Plex is not part of this name, and this project does not ship the Plex server or the Plex logo.

The public download page is [https://liganode.com/terrazmuzik/](https://liganode.com/terrazmuzik/).

## License

TerrazMuzik is open source under the [MIT License](LICENSE). Copyright (c) 2026 LigaNode Research and Technology LLC.

Third-party libraries, the Outfit font, and the system tools the installers call keep their own licenses. Those terms are listed in [NOTICE](NOTICE).

SPDX-License-Identifier: MIT

## What you get

- A player service, `server.py`, and the touch page in `ui/`.
- A remote page, `ui/remote.html`, written for older browsers, including an iPad that can no longer be updated.
- Linux installers for Ubuntu or Debian, for Fedora, RHEL, or Rocky, and for another Linux system that already has Python 3.11.
- Setup from a Mac, Windows, or Linux computer. The setup signs in to your server over SSH and runs the matching installer.

The Ubuntu and Debian installer has been installed and used. The RPM installer and the other-Linux installer have had a dry run. They have not yet been confirmed on a clean machine. The Windows and Linux setup screens have not yet been run on those systems.

## What this is for

The modern Plex site and the current Plex apps need a new system. An iPad that no longer receives updates cannot run them. The TerrazMuzik remote is one page. On a Cast speaker, the server keeps the queue when that screen sleeps, so the room can keep playing. This device and Bluetooth play in the browser, so they pause if that page sleeps.

One remote on a table is enough for a shared room. A guest does not get the Plex login. The login stays in `data/session.json` on the home server, and the browser never receives that token.

## Run it on your own network

Do not forward port 8787 or port 32400 on the router. Those ports are the player and Plex. This project is for a private LAN. Away-from-home use, if you add it, belongs on a private tunnel.

You are responsible for the music you copy into the music folder.

## Install

On the Linux server, from a copy of this repository:

```bash
sudo HOMEMUZIK_ADMIN=youruser bash install/install-debian.sh
```

`HOMEMUZIK_ADMIN` is an existing Linux user who will copy music into `/srv/homemuzik/music`. The installer does not create that account, and it rejects root.

Fedora, RHEL, Rocky, or Alma:

```bash
sudo HOMEMUZIK_ADMIN=youruser bash install/install-rpm.sh
```

Another Linux system, when Plex is already installed and Python 3.11, systemd, and rsync are already present:

```bash
sudo HOMEMUZIK_ADMIN=youruser bash install/install-other.sh
```

From a Mac, open `install/setup-command.command`. From Windows, open `install/setup-windows.cmd` after Python 3 and the OpenSSH Client are installed. From Linux, run `bash install/setup-linux.sh`.

The password is used for that run. It is not written to the preferences file or the log. If the music copy fails, setup still finishes and the log says why.

Then open the address ending in `/remote.html` on the old device. Leave that device on the home network.

A local try, before any installer, on a machine with Python 3.11:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./serve.sh
```

Open `http://127.0.0.1:8787`. Sign in from Settings with a Plex code, then pick where the sound goes. Nothing plays until you pick one. This device uses the speakers or headphones already selected on that phone or computer. Bluetooth uses a headset that device is already using. A Cast speaker keeps the queue going if the screen sleeps, and it blends the last 5 seconds into the next song. UpNext, beside Next, lists the songs still waiting. `./serve.sh` listens on this computer only until you set `TERRACE_HOST=0.0.0.0`. After an Ubuntu upgrade that changes Python, run `sh refresh-python.sh` in the Terrace directory and restart the terrace service. That rebuilds Cast for the new Python and leaves the Plex login in place.

## Repository layout

| Path | What it is |
| --- | --- |
| `server.py` | Player service |
| `ui/` | Touch player and the old-browser remote |
| `install/` | Linux installers and the Mac, Windows, and Linux setup |
| `enclosure/` | Optional printed shell. See [docs/hardware.md](docs/hardware.md) |
| `requirements.txt` | Direct Python dependency, PyChromecast 14.0.10 |

This repository is the player and the installers. The download pages are a separate project and are not stored here.

## Release

A numbered release is a git tag and a GitHub Release. The steps are in [RELEASING.md](RELEASING.md).

## Security

Do not commit `data/`. That directory holds the Plex token. Report a vulnerability in private. See [SECURITY.md](SECURITY.md).

If the server has more than one LAN address, set `TERRACE_ADVERTISE_HOST` to the address the speakers can reach. The crossfade mix is fetched from that address.

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md). The remote page has to keep working on old WebKit. Contributions are accepted under the MIT License.

## Conduct and support

[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) is the rule for issues and pull requests. Questions about the project can go to info@liganode.com.

Donations are gifts, not a purchase and not paid support: [https://paypal.me/liganode](https://paypal.me/liganode).

## Trademarks

Plex and the Plex logo are trademarks of Plex Inc. Google Cast and Chromecast are trademarks of Google LLC. LigaNode Research and Technology LLC publishes TerrazMuzik. None of those other companies makes or sponsors this project.
