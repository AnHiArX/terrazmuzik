# Optional printed shell

These notes are for a 7-inch case. The room player runs without it. Install steps and the license are in the repository README.

A portrait music player for a covered terrace. It shows a simple touch screen and plays a Plex library. The sound can go to a Google Cast speaker, or to the speakers, headphones, or Bluetooth headset already in use on the device that has the page open. The player itself has one wire, the power lead.

The screen is the official 7-inch Raspberry Pi Touch Display 2. A Raspberry Pi 5 sits on the back of that panel, inside a printed shell. The Pi is one way to open the page. A Cast speaker pulls the music from the Plex server over Wi-Fi, so there is no audio cable. This device plays in the browser instead.

This folder has two things you can use before the parts arrive:

- `ui/` is the touch interface, opened in a browser at the real 720×1280 size.
- `enclosure/terrace-case.scad` is the printable body: front shell, back, stand, and a small fit gauge.

The shelves in the interface are samples, so the feel can be judged without a server. Pointing it at the house Plex is the next piece of work, once you are happy with the screen.

## Parts

| Part | Why this one | About |
| --- | --- | --- |
| Raspberry Pi 5, 4 GB | Wi-Fi reaches Plex and the Cast speaker. The page can also play on this Pi's current audio output. 4 GB is enough. | $105 official, April 2026. Street price moves with memory costs. |
| Official 27 W USB-C power supply | The only cable. A phone charger is a poor match for a Pi 5. | $12 |
| Touch Display 2, 7-inch | Portrait, 720×1280, anti-glare, about 500 nits. In production until at least January 2030. The box includes the ribbon cables, the GPIO power lead, and the screws that hold the Pi. | $60 list |
| microSD card, 32 GB or 64 GB, A2 | The Pi boots from this. Flash it before the case is closed. | $10 |
| Official Active Cooler | Sits on the Pi and is shorter than the USB sockets, so it fits. Worth it. | a few dollars |
| USB-C right-angle adapter, short | The power plug stays inside the shell and the cable leaves through the bottom notch. | $8 |
| 4× M3×10 mm flat-head screws | Hold the back plate on. They cut their own thread in the printed holes. | a few dollars |
| PETG, charcoal or a warm stone colour | About 200 g for the shell, back, and stand. Fine for a covered terrace that does not get direct sun. | — |
| A Google Cast speaker on the same Wi-Fi | Where the sound comes out. A Nest Mini, Nest Audio, a Cast-enabled speaker, or a Chromecast plugged into one. It uses its own power cord. | the one you already have |

Roughly $200 before tax, plus filament and the Cast speaker. Buy the display, the Pi, and the official power supply from a Raspberry Pi reseller so the cables in the display box match.

Skip an internal speaker. A driver behind a 7-inch panel will not fill a terrace. A Bluetooth headset already connected to the Pi, iPad, or phone can be picked in the sound list. It is not required.

## What not to expect outdoors

The display is specified for a dry place, from −20 °C to +70 °C. The shell is not sealed. Covered and out of the rain is the right spot. Direct sun will wash the picture out even at 500 nits; shade is what this panel is for.

If the terrace Wi-Fi is weak where the player will sit, fix that with the house network. The player itself stays on Wi-Fi only.

## The case

Outer size is about **137 × 206 × 42 mm**. The screen opening is 90 × 157 mm, a little larger than the pixels, so the bezel does not crop the picture. The glass is held by that lip, not by screws through the panel.

The cable notch is the bottom. Mount the Pi on the four standoffs that come on the display, with the USB-C socket toward that notch. HDMI and the other sockets stay inside and are not used.

Four round pads on the back plate are meant to rest on the corners of the display's metal pan, clear of the Pi. Their length is a guess from the drawing (`pan_z` in the OpenSCAD file, default 8.5 mm from the front of the glass). First assembly is a fit check:

- Back will not close: the pads are long. Raise `pan_z` a little, or file the pads.
- Glass knocks: the pads are short. Lower `pan_z`, or stick a layer of foam tape on them.

Do not tighten the four screws hard. Snug is enough. The glass should not be clamped.

### Printing

The front shell is 206 mm tall. It fits a 220 × 220 mm bed with no brim. A 250 mm bed is more comfortable. An 180 mm bed (Bambu A1 mini) is too small.

| Part | How to print | Notes |
| --- | --- | --- |
| `gauge.stl` | Flat, no supports | Print this first. A corner of the real display should seat in it. If it binds, raise `fit` from 0.8 and export again. |
| `front.stl` | Face down, no supports | The outer face is the first layer, so it comes out smooth. |
| `back.stl` | Outer face down, no supports | Pads point up. |
| `stand.stl` | Flat, no supports | The player leans back 12°. |

PETG, 0.2 mm layers, 4 walls, 15–20% infill. The screw holes are sized for an M3 thread to cut itself. If a hole prints tight, run a 2.5 mm drill through it by hand.

Export, from `enclosure/` with OpenSCAD installed:

```bash
./export.sh
```

Or open `terrace-case.scad` and set `part` to `front`, `back`, `stand`, or `gauge`.

## The screen, on this Mac

Opening `ui/index.html` itself only shows the sample shelves. Sign-in and Cast need the local service:

```bash
./serve.sh
```

Then open http://127.0.0.1:8787 . Settings is the last tab. Sign in there with a Plex code, then pick where the sound goes. Nothing plays until you pick one. This device and Bluetooth use the audio already selected on that computer. The Plex token stays in `data/session.json` and is not shown in the browser.

- Home is albums and three playlists.
- An album opens its songs. Play starts the song and goes to the now-playing screen.
- The bar above the tabs is the song that is on. Tap it to return. Pause is on the right of that bar.
- Search matches albums, artists, and songs in the sample shelves.
- Volume is on the now-playing screen. It starts at 35 so the terrace is not surprised. On a Cast speaker this is that speaker's volume. On an iPhone or iPad, the side buttons control This device.
- The pill at the top right is the sound output. Tap it. This device and Bluetooth are first. Google Cast follows. The names in the sample are stand-ins.

The sample names are invented. Nothing here is from a real catalogue.

## Once the Pi is on the bench

1. Flash Raspberry Pi OS, 64-bit, with the desktop, onto the microSD card. Do this before the card is shut inside the case.
2. Connect the display the way the booklet shows: ribbon to the Pi 5 display socket, power lead from the GPIO header. The display has no supply of its own.
3. Boot once on a desk. In Screen Configuration, rotate so the picture is upright with the cable notch at the bottom.
4. Put the Cast speaker on the same Wi-Fi as the Plex server. For Cast, the browser asks a small service to speak the Cast protocol, and the speaker streams from Plex. The usual library for that is pychromecast. Pick This device when the sound should come from the Pi, iPad, or computer that has the page open.
5. Optional: connect a Bluetooth headset in the device's own settings, then pick Bluetooth in the sound list. Leave it unused otherwise.
6. Chromium in kiosk mode shows the touch face in `ui/`. Wiring that face to your library, and to the real Cast devices, is the next piece of work.

Taking the back off is four screws. That is also how the card comes out if the system needs to be reflashed.
