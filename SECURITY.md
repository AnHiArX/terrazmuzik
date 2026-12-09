# Security

TerrazMuzik is a program for a private home network. It is not a public media server.

## Report a vulnerability

Email info@liganode.com. Put "TerrazMuzik security" in the subject.

Include the version, what you ran, and what you observed. Do not include a Plex token, a password, `session.json`, or `playback.json`. If a token was exposed, revoke it in the Plex account and say that you did. You do not need to send the token itself.

Give LigaNode a reasonable time to answer before you publish the details. A public issue, pull request, or social post is the wrong place for an unfixed vulnerability.

## Supported versions

| Version | Status |
| --- | --- |
| 0.3.x | The line that receives fixes |
| 0.2.x and older | No longer updated |

## What to expect from the program

- The Plex token stays on the server, in `data/session.json`, mode 600. The remote page does not receive it. A song played on this device is fetched through the player, and that address does not include the token.
- The setup password stays in memory for that run. It is not written to the preferences file or the log.
- The household playback PIN is a convenience for people in the house. It is not a boundary against another person on the same network.
- Do not publish port 8787 or port 32400 on the router.

## Out of scope

A report that the player is reachable by everyone on the same LAN is the intended design. A report that Plex itself is proprietary, or that a Cast speaker trusts the network, is also outside this file.
