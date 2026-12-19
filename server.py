#!/usr/bin/env python3
"""Local service for the terrace player.

Serves the screen, signs in to Plex, and sends playback to a Google Cast speaker
or to the browser that pressed play. Browser playback uses that device's default
audio output, or a Bluetooth headset selected there. The Plex token stays in
data/session.json and is never sent to the browser.
"""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import unicodedata
import uuid
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse
from urllib.request import Request, urlopen

import terrace_qr

ROOT = Path(__file__).resolve().parent
UI = ROOT / "ui"
DATA = ROOT / "data"
SESSION_PATH = DATA / "session.json"
PLAYBACK_PATH = DATA / "playback.json"
CROSSFADE_SECONDS = 5.0
HOST = os.environ.get("TERRACE_HOST", "127.0.0.1")
PORT = int(os.environ.get("TERRACE_PORT", "8787"))
# Python 3.14, the Ubuntu 26.04 interpreter, rejects protobuf's C backend.
# Cast uses the pure Python backend instead.
os.environ.setdefault("PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION", "python")

CAST = {"devices": [], "error": None}
PLAYER = {
    "playing": False,
    "position": 0,
    "duration": 0,
    "title": "",
    "artist": "",
    "album_id": "",
    "track": 0,
    "state": "",
    "error": None,
    "rating_key": "",
    "output": "",
    "listener": "",
    "generation": 0,
}
LOCAL_OUTPUTS = ("local", "bluetooth")
CAST_LOCK = threading.Lock()
ACTIVE_CAST = {"cast": None, "browser": None}


def write_private_json(path, payload):
    """Replace a secret JSON file in one step so a reboot cannot leave it empty."""
    DATA.mkdir(exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2))
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)


def load_session():
    session = {}
    if SESSION_PATH.exists():
        try:
            loaded = json.loads(SESSION_PATH.read_text())
        except (OSError, json.JSONDecodeError):
            loaded = None
            broken = SESSION_PATH.with_name("session.json.broken")
            try:
                os.replace(SESSION_PATH, broken)
            except OSError:
                pass
        if isinstance(loaded, dict):
            session = loaded
    session.setdefault("client_id", str(uuid.uuid4()))
    session.setdefault("token", None)
    session.setdefault("account", None)
    session.setdefault("server_uri", None)
    session.setdefault("server_name", None)
    session.setdefault("library_key", None)
    session.setdefault("library_name", None)
    save_session(session)
    return session


def save_session(session):
    write_private_json(SESSION_PATH, session)


SESSION = load_session()


def default_playback():
    return {"mode": "blacklist", "salt": "", "pin": "", "blocked": []}


def load_playback():
    playback = default_playback()
    if not PLAYBACK_PATH.exists():
        return playback
    try:
        stored = json.loads(PLAYBACK_PATH.read_text())
    except (OSError, json.JSONDecodeError):
        return playback
    if not isinstance(stored, dict):
        return playback
    if stored.get("mode") in ("all", "blacklist"):
        playback["mode"] = stored["mode"]
    playback["salt"] = str(stored.get("salt") or "")
    playback["pin"] = str(stored.get("pin") or "")
    blocked = []
    seen = set()
    for item in stored.get("blocked") or []:
        if not isinstance(item, dict):
            continue
        key = str(item.get("ratingKey") or "")
        if not key or key in seen:
            continue
        seen.add(key)
        blocked.append({
            "ratingKey": key,
            "title": str(item.get("title") or ""),
            "artist": str(item.get("artist") or ""),
        })
    playback["blocked"] = blocked
    return playback


def save_playback(playback):
    write_private_json(PLAYBACK_PATH, playback)


PLAYBACK = load_playback()
PLAYBACK_LOCK = threading.Lock()
PIN_GUARD = {"fails": 0, "until": 0.0}


def playback_view():
    with PLAYBACK_LOCK:
        keys = [str(item.get("ratingKey") or "") for item in PLAYBACK["blocked"] if item.get("ratingKey")]
        return {
            "mode": PLAYBACK["mode"] if PLAYBACK["mode"] in ("all", "blacklist") else "blacklist",
            "pinSet": bool(PLAYBACK["pin"]),
            "blocked": len(keys),
            "keys": keys,
        }


def blocked_song_view():
    with PLAYBACK_LOCK:
        rows = []
        for item in PLAYBACK["blocked"]:
            key = str(item.get("ratingKey") or "")
            if not key:
                continue
            rows.append({
                "ratingKey": key,
                "title": str(item.get("title") or "") or "Untitled",
                "artist": str(item.get("artist") or ""),
            })
        return rows


def playback_payload():
    payload = public_status()
    payload["songs"] = blocked_song_view()
    return payload


def blocked_keys():
    """None means every song is allowed. A set means those rating keys stay out."""
    with PLAYBACK_LOCK:
        if PLAYBACK.get("mode") != "blacklist":
            return None
        return {str(item.get("ratingKey")) for item in PLAYBACK["blocked"] if item.get("ratingKey")}


def track_allowed(rating_key, keys=None):
    if keys is None:
        keys = blocked_keys()
    if keys is None:
        return True
    return str(rating_key or "") not in keys


def resolve_index(items, start, step, keys=None):
    if keys is None:
        keys = blocked_keys()
    try:
        index = int(start)
        step = 1 if int(step) >= 0 else -1
    except (TypeError, ValueError):
        return None
    seen = 0
    limit = len(items)
    while 0 <= index < limit and seen <= limit:
        if track_allowed(items[index].get("ratingKey"), keys):
            return index
        index += step
        seen += 1
    return None


def crossfade_due(player_state, position, duration):
    """True during the last 5 seconds of a song that is long enough to blend."""
    if player_state != "PLAYING":
        return False
    try:
        duration = float(duration)
        position = float(position)
    except (TypeError, ValueError):
        return False
    if duration < 8:
        return False
    remaining = duration - position
    return 0.8 <= remaining <= CROSSFADE_SECONDS + 0.05


def pin_digest(pin, salt):
    return hashlib.sha256(f"{salt}:{pin}".encode()).hexdigest()


def accept_pin(pin, create):
    """Return an error string, or None when the PIN is accepted."""
    pin = str(pin or "")
    now = time.time()
    with PLAYBACK_LOCK:
        if PIN_GUARD["until"] > now:
            return "Wrong PIN. Wait a moment and try again."
        if not re.fullmatch(r"\d{4}", pin):
            return "Enter a 4-digit PIN."
        if not PLAYBACK["pin"]:
            if not create:
                return "Choose a PIN first."
            PLAYBACK["salt"] = secrets.token_hex(16)
            PLAYBACK["pin"] = pin_digest(pin, PLAYBACK["salt"])
            PIN_GUARD["fails"] = 0
            save_playback(PLAYBACK)
            return None
        matched = hmac.compare_digest(PLAYBACK["pin"], pin_digest(pin, PLAYBACK["salt"]))
        if not matched:
            PIN_GUARD["fails"] = PIN_GUARD["fails"] + 1
            if PIN_GUARD["fails"] >= 5:
                PIN_GUARD["until"] = now + 30
                PIN_GUARD["fails"] = 0
            return "Wrong PIN."
        PIN_GUARD["fails"] = 0
        return None


def plex_headers(token=None):
    headers = {
        "Accept": "application/json",
        "X-Plex-Product": "Terrace",
        "X-Plex-Version": "1.0",
        "X-Plex-Client-Identifier": SESSION["client_id"],
        "X-Plex-Platform": "macOS",
        "X-Plex-Device": "Terrace",
        "X-Plex-Device-Name": "Terrace",
    }
    if token:
        headers["X-Plex-Token"] = token
    return headers


def plex_json(url, token=None, method="GET", data=None):
    req = Request(url, data=data, headers=plex_headers(token), method=method)
    try:
        with urlopen(req, timeout=15) as res:
            raw = res.read()
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"Plex returned {exc.code}: {detail}") from exc
    except URLError as exc:
        raise RuntimeError(f"Could not reach Plex: {exc.reason}") from exc
    if not raw:
        return {}
    return json.loads(raw)


def public_status():
    return {
        "linked": bool(SESSION.get("token")),
        "account": SESSION.get("account"),
        "server": SESSION.get("server_name"),
        "library": SESSION.get("library_name"),
        "outputs": public_outputs(),
        "castError": CAST.get("error"),
        "player": player_view(),
        "queue": queue_status(),
        "playback": playback_view(),
    }


def local_output(device_id):
    return device_id in LOCAL_OUTPUTS


def active_output_id():
    """Output that pause, seek, and skip should control.

    A live queue wins. After that queue is cleared, the song that just started
    wins, so This device is not left pointing at the previous Cast speaker.
    """
    with QUEUE_LOCK:
        if QUEUE.get("active") and QUEUE.get("device_id"):
            return str(QUEUE.get("device_id") or "")
    return str(PLAYER.get("output") or "")


def public_error(exc):
    """A playback error safe to show in the browser. The Plex token stays here."""
    text = str(exc)
    token = str(SESSION.get("token") or "")
    if token:
        text = text.replace(token, "")
    if "X-Plex-Token" in text:
        return "Playback did not start."
    return text[:300]


def player_view():
    output = str(PLAYER.get("output") or "")
    key = str(PLAYER.get("rating_key") or "")
    audible = bool(PLAYER.get("playing") or PLAYER.get("state") in ("PLAYING", "PAUSED"))
    local = local_output(output) and bool(key) and audible
    return {
        "playing": PLAYER["playing"],
        "position": PLAYER["position"],
        "duration": PLAYER["duration"],
        "title": PLAYER["title"],
        "artist": PLAYER["artist"],
        "albumId": PLAYER["album_id"],
        "track": PLAYER["track"],
        "state": PLAYER.get("state") or "",
        "error": PLAYER["error"],
        "ratingKey": key,
        "output": output,
        "local": local,
        "stream": f"/api/stream/{quote(key, safe='')}" if local else "",
        "listener": PLAYER.get("listener") or "",
        "generation": int(PLAYER.get("generation") or 0),
    }


def public_outputs():
    rows = [
        {"id": item["id"], "kind": "cast", "name": item["name"]}
        for item in CAST["devices"]
    ]
    rows.append({
        "id": "local",
        "kind": "local",
        "name": "This device",
    })
    rows.append({
        "id": "bluetooth",
        "kind": "bluetooth",
        "name": "Bluetooth",
    })
    return rows


def choose_server(resources):
    servers = [item for item in resources if item.get("provides") == "server"]
    for server in servers:
        for conn in server.get("connections") or []:
            if conn.get("local") and not conn.get("relay"):
                return server, conn.get("uri")
    for server in servers:
        for conn in server.get("connections") or []:
            if not conn.get("relay"):
                return server, conn.get("uri")
    return None, None


def refresh_account():
    token = SESSION.get("token")
    if not token:
        return
    user = plex_json("https://plex.tv/api/v2/user", token)
    SESSION["account"] = user.get("username") or user.get("title") or user.get("email")
    resources = plex_json("https://plex.tv/api/v2/resources?includeHttps=1", token)
    server, uri = choose_server(resources if isinstance(resources, list) else [])
    if not server or not uri:
        SESSION["server_name"] = None
        SESSION["server_uri"] = None
        SESSION["library_key"] = None
        SESSION["library_name"] = None
        save_session(SESSION)
        return
    SESSION["server_name"] = server.get("name")
    SESSION["server_uri"] = uri.rstrip("/")
    sections = plex_json(f"{SESSION['server_uri']}/library/sections", token)
    libraries = (sections.get("MediaContainer") or {}).get("Directory") or []
    music = next((item for item in libraries if item.get("type") == "artist"), None)
    if music:
        SESSION["library_key"] = str(music.get("key"))
        SESSION["library_name"] = music.get("title") or "Music"
    else:
        SESSION["library_key"] = None
        SESSION["library_name"] = None
    save_session(SESSION)


PLACEHOLDER_THUMBS = set()


def fold_text(value):
    text = unicodedata.normalize("NFKD", value or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = "".join(ch if ch.isalnum() else " " for ch in text.casefold())
    return " ".join(text.split())


def alpha_key(value):
    parts = re.split(r"(\d+)", fold_text(value))
    key = []
    for part in parts:
        if not part:
            continue
        key.append((0, int(part)) if part.isdigit() else (1, part))
    return tuple(key)


def album_year(item):
    try:
        return int(item.get("year")) if item.get("year") else 0
    except (TypeError, ValueError):
        return 0


def album_dict(item, photo=None):
    genres = []
    for genre in item.get("Genre") or []:
        if isinstance(genre, dict) and genre.get("tag"):
            genres.append(genre["tag"])
    year = album_year(item) or None
    has_photo = bool(item.get("thumb")) if photo is None else bool(photo)
    return {
        "id": str(item.get("ratingKey")),
        "title": item.get("title") or "Untitled",
        "artist": item.get("parentTitle") or item.get("originalTitle") or "",
        "photo": has_photo,
        "year": year,
        "genres": genres,
        "lazy": True,
        "tracks": [],
    }


def dedupe_albums(items, remember_placeholders=True):
    """One card per copy of a release. A cover shared by different titles is not reused."""
    thumb_titles = defaultdict(set)
    for item in items:
        thumb = item.get("thumb") or ""
        if thumb:
            thumb_titles[thumb].add(fold_text(item.get("title")))
    placeholders = {thumb for thumb, titles in thumb_titles.items() if len(titles) > 1}
    global PLACEHOLDER_THUMBS
    if remember_placeholders:
        PLACEHOLDER_THUMBS = placeholders
    else:
        placeholders = placeholders | PLACEHOLDER_THUMBS

    def has_own_cover(item):
        thumb = item.get("thumb") or ""
        return bool(thumb) and thumb not in placeholders

    loose = defaultdict(list)
    groups = defaultdict(list)
    for item in items:
        title = fold_text(item.get("title"))
        artist = fold_text(item.get("parentTitle") or item.get("originalTitle") or "")
        thumb = item.get("thumb") or ""
        if not has_own_cover(item):
            # Same title and artist with a shared or missing picture is one release.
            loose[(title, artist)].append(item)
        else:
            groups[(title, artist, album_year(item), int(item.get("leafCount") or 0), thumb)].append(item)
    albums = []
    for batch in list(loose.values()) + list(groups.values()):
        batch.sort(key=lambda item: int(item.get("leafCount") or 0), reverse=True)
        primary = batch[0]
        album = album_dict(primary, photo=has_own_cover(primary))
        ids = []
        for item in batch:
            rating = str(item.get("ratingKey") or "")
            if rating.isdigit() and rating not in ids:
                ids.append(rating)
        album["ids"] = ids
        albums.append(album)
    albums.sort(key=lambda album: (alpha_key(album["title"]), alpha_key(album["artist"]), album.get("year") or 0))
    return albums


def album_rows():
    token = SESSION.get("token")
    key = SESSION.get("library_key")
    base = SESSION.get("server_uri")
    if not (token and key and base):
        return []
    rows = []
    start = 0
    page = 200
    while start < 2000:
        query = urlencode({
            "sort": "titleSort:asc",
            "X-Plex-Container-Start": start,
            "X-Plex-Container-Size": page,
        })
        payload = plex_json(f"{base}/library/sections/{key}/albums?{query}", token)
        container = payload.get("MediaContainer") or {}
        metadata = container.get("Metadata") or []
        rows.extend(metadata)
        total = container.get("totalSize")
        start += len(metadata)
        if not metadata or len(metadata) < page or (total is not None and start >= int(total)):
            break
    return dedupe_albums(rows)


def library_stamp():
    token = SESSION.get("token")
    base = SESSION.get("server_uri")
    key = SESSION.get("library_key")
    if not (token and base and key):
        return ""
    payload = plex_json(f"{base}/library/sections", token)
    for item in (payload.get("MediaContainer") or {}).get("Directory") or []:
        if str(item.get("key")) == str(key):
            return f"{item.get('updatedAt') or 0}:{item.get('contentChangedAt') or 0}"
    return ""


def track_identity(item, duration):
    artist = item.get("originalTitle") or item.get("grandparentTitle") or ""
    return (fold_text(item.get("title")), fold_text(artist), duration // 2)


def track_rows(album_ids):
    token = SESSION["token"]
    base = SESSION["server_uri"]
    ids = []
    for album_id in album_ids:
        for part in str(album_id).split(","):
            part = part.strip()
            if part.isdigit() and part not in ids:
                ids.append(part)
    ids = ids[:250]

    def children(album_id):
        try:
            payload = plex_json(f"{base}/library/metadata/{quote(album_id)}/children", token)
        except RuntimeError:
            return []
        return (payload.get("MediaContainer") or {}).get("Metadata") or []

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=6) as pool:
        batches = list(pool.map(children, ids))
    rows = []
    seen = set()
    for metadata in batches:
        for item in metadata:
            if item.get("type") not in (None, "track"):
                continue
            duration = int(item.get("duration") or 0) // 1000
            identity = track_identity(item, duration)
            if len(ids) > 1:
                identity = identity[:2]
            if identity in seen:
                continue
            seen.add(identity)
            rows.append([item.get("title") or "Untitled", duration, str(item.get("ratingKey"))])
    if len(ids) > 1:
        rows.sort(key=lambda row: (alpha_key(row[0]), row[1]))
    return rows


def shuffle_tracks(size):
    token = SESSION.get("token")
    key = SESSION.get("library_key")
    base = SESSION.get("server_uri")
    if not (token and key and base):
        return []
    try:
        size = int(size)
    except (TypeError, ValueError):
        size = 40
    size = max(1, min(size, 80))
    keys = blocked_keys()
    fetch = size if keys is None else min(80, max(size * 3, size))
    query = urlencode({
        "type": 10,
        "sort": "random",
        "X-Plex-Container-Start": 0,
        "X-Plex-Container-Size": fetch,
    })
    payload = plex_json(f"{base}/library/sections/{key}/all?{query}", token)
    metadata = (payload.get("MediaContainer") or {}).get("Metadata") or []
    rows = []
    for item in metadata:
        if item.get("type") not in (None, "track"):
            continue
        rating_key = str(item.get("ratingKey") or "")
        if not track_allowed(rating_key, keys):
            continue
        duration = int(item.get("duration") or 0) // 1000
        rows.append({
            "title": item.get("title") or "Untitled",
            "duration": duration,
            "ratingKey": str(item.get("ratingKey") or ""),
            "albumId": str(item.get("parentRatingKey") or ""),
            "artist": item.get("grandparentTitle") or item.get("originalTitle") or "",
            "album": item.get("parentTitle") or "",
        })
        if len(rows) >= size:
            break
    return rows


def search_library(query):
    token = SESSION.get("token")
    key = SESSION.get("library_key")
    base = SESSION.get("server_uri")
    if not (token and key and base) or not query:
        return {"albums": [], "tracks": []}
    albums = plex_json(
        f"{base}/library/sections/{key}/search?type=9&query={quote(query)}",
        token,
    )
    tracks = plex_json(
        f"{base}/library/sections/{key}/search?type=10&query={quote(query)}",
        token,
    )
    album_meta = (albums.get("MediaContainer") or {}).get("Metadata") or []
    track_meta = (tracks.get("MediaContainer") or {}).get("Metadata") or []
    found_albums = dedupe_albums(album_meta[:40], remember_placeholders=False)[:20]
    found_tracks = []
    seen_tracks = set()
    for item in track_meta:
        duration = int(item.get("duration") or 0) // 1000
        identity = track_identity(item, duration)[:2]
        if identity in seen_tracks:
            continue
        seen_tracks.add(identity)
        found_tracks.append({
            "albumId": str(item.get("parentRatingKey")),
            "title": item.get("title") or "Untitled",
            "artist": item.get("grandparentTitle") or "",
            "duration": duration,
            "ratingKey": str(item.get("ratingKey")),
            "index": int(item.get("index") or 1) - 1,
        })
        if len(found_tracks) >= 20:
            break
    return {"albums": found_albums, "tracks": found_tracks}


CASTS = {}


def stream_for(rating_key):
    token = SESSION["token"]
    base = SESSION["server_uri"]
    payload = plex_json(f"{base}/library/metadata/{quote(str(rating_key))}", token)
    meta = ((payload.get("MediaContainer") or {}).get("Metadata") or [{}])[0]
    media = (meta.get("Media") or [{}])[0]
    part = (media.get("Part") or [{}])[0]
    part_key = part.get("key") or ""
    container = (media.get("container") or part_key.rsplit(".", 1)[-1] or "").lower()
    types = {
        "mp3": "audio/mpeg",
        "flac": "audio/flac",
        "m4a": "audio/mp4",
        "aac": "audio/aac",
        "mp4": "audio/mp4",
        "ogg": "audio/ogg",
        "wav": "audio/wav",
        "aiff": "audio/aiff",
        "alac": "audio/mp4",
    }
    if container not in types:
        raise RuntimeError(f"This song is a {container or 'unknown'} file, which cannot be played directly.")
    return f"{base}{part_key}?X-Plex-Token={quote(token)}", types[container], meta


def cast_host_list():
    raw = os.environ.get("TERRACE_CAST_HOSTS", "")
    return [part.strip() for part in raw.split(",") if part.strip()]


def lan_ipv4():
    """Private IPv4 addresses on real interfaces, and each network capped at a /24.

    A second NIC on the speaker network is included. Docker and tunnel interfaces are not.
    """
    import ipaddress
    import ifaddr

    skip = ("docker", "br-", "veth", "virbr", "tailscale", "zt", "wg", "lo")
    addresses = []
    networks = []
    try:
        adapters = ifaddr.get_adapters()
    except Exception:
        return addresses, networks
    for adapter in adapters:
        name = adapter.nice_name or ""
        if name.startswith(skip):
            continue
        for addr in adapter.ips:
            if not addr.is_IPv4:
                continue
            try:
                iface = ipaddress.ip_interface(f"{addr.ip}/{addr.network_prefix}")
            except ValueError:
                continue
            if iface.ip.is_loopback or not iface.ip.is_private:
                continue
            addresses.append(str(iface.ip))
            network = iface.network
            if network.prefixlen < 24:
                network = ipaddress.ip_network(f"{iface.ip}/24", strict=False)
            if network.num_addresses <= 256 and network not in networks:
                networks.append(network)
    return addresses, networks


def hosts_with_cast_port(hosts):
    import socket
    from concurrent.futures import ThreadPoolExecutor

    def open_port(host):
        sock = socket.socket()
        sock.settimeout(0.3)
        try:
            sock.connect((host, 8009))
            return host
        except OSError:
            return None
        finally:
            sock.close()

    with ThreadPoolExecutor(max_workers=32) as pool:
        return [host for host in pool.map(open_port, hosts) if host]


def cast_from_host(host, zconf):
    import pychromecast
    from pychromecast.dial import get_device_info
    from pychromecast.models import CastInfo, HostServiceInfo

    status = get_device_info(host, timeout=2)
    if status is None or status.uuid is None:
        return None
    info = CastInfo(
        services={HostServiceInfo(host, 8009)},
        uuid=status.uuid,
        model_name=status.model_name,
        friendly_name=status.friendly_name,
        host=host,
        port=8009,
        cast_type=status.cast_type,
        manufacturer=status.manufacturer,
    )
    try:
        return pychromecast.get_chromecast_from_cast_info(info, zconf, timeout=5, tries=1)
    except Exception:
        return None


def scan_cast():
    try:
        import pychromecast
    except ImportError:
        CAST["devices"] = []
        CAST["error"] = (
            "Cast support is not installed. From the Terrace directory run: sh refresh-python.sh"
        )
        return
    except Exception as exc:
        CAST["devices"] = []
        CAST["error"] = f"Cast support did not load: {exc}"
        return
    addresses, networks = lan_ipv4()
    try:
        import zeroconf
        # Listen on every real IPv4 interface. mDNS stays on that link, so a NIC
        # in the speaker broadcast domain is what makes the speakers visible.
        zconf = zeroconf.Zeroconf(
            interfaces=addresses or zeroconf.InterfaceChoice.All,
            ip_version=zeroconf.IPVersion.V4Only,
        )
        infos, browser = pychromecast.discover_chromecasts(
            timeout=8,
            zeroconf_instance=zconf,
            known_hosts=cast_host_list() or None,
        )
    except Exception as exc:
        CAST["devices"] = []
        CAST["error"] = f"Could not search for Cast speakers: {exc}"
        return
    previous = ACTIVE_CAST.get("browser")
    if previous is not None and previous is not browser:
        try:
            previous.stop_discovery()
        except Exception:
            pass
    ACTIVE_CAST["browser"] = browser
    found = []
    seen = set()
    for info in infos:
        try:
            cast = pychromecast.get_chromecast_from_cast_info(info, browser.zc, timeout=5, tries=1)
        except Exception:
            continue
        seen.add(cast.uuid)
        found.append(cast)
    extra = list(dict.fromkeys(cast_host_list()))
    if not found:
        sweep = []
        for network in networks:
            sweep.extend(str(ip) for ip in network.hosts() if str(ip) not in addresses)
        extra.extend(host for host in hosts_with_cast_port(sweep) if host not in extra)
    for host in extra:
        cast = cast_from_host(host, browser.zc)
        if cast is None or cast.uuid in seen:
            continue
        seen.add(cast.uuid)
        found.append(cast)
    devices = []
    CASTS.clear()
    for cast in found:
        name = cast.name or cast.cast_info.friendly_name
        CASTS[str(cast.uuid)] = cast
        devices.append({"id": str(cast.uuid), "name": name})
    CAST["devices"] = devices
    if devices:
        CAST["error"] = None
        print(f"Cast speakers: {len(devices)}", flush=True)
        return
    CAST["error"] = "No Cast speakers answered on the networks this machine is connected to."


def silence(cast):
    try:
        cast.media_controller.stop()
    except Exception:
        pass
    try:
        cast.quit_app()
    except Exception:
        pass


def stop_active_cast():
    cast = ACTIVE_CAST.get("cast")
    if cast is not None:
        silence(cast)
    ACTIVE_CAST["cast"] = None
    PLAYER["playing"] = False
    SEEK_HOLD["until"] = 0


QUEUE = {
    "items": [],
    "index": 0,
    "device_id": "",
    "volume": 0.35,
    "active": False,
    "advancing": False,
    "heard": False,
    "started_at": 0.0,
    "expected_end": 0.0,
    "handoff": False,
    "fade_token": "",
    "faded_index": -1,
    "expect_mix": False,
    "load_failed": 0.0,
    "blend_until": 0.0,
}
QUEUE_LOCK = threading.Lock()


def queue_status():
    with QUEUE_LOCK:
        items = QUEUE["items"]
        index = QUEUE["index"] if items else 0
        upcoming = []
        if QUEUE["active"]:
            for item in items[index + 1:]:
                upcoming.append({
                    "title": str(item.get("title") or ""),
                    "artist": str(item.get("artist") or ""),
                })
        return {
            "active": bool(QUEUE["active"]),
            "index": index,
            "length": len(items),
            "upcoming": upcoming,
        }


def clear_queue():
    with QUEUE_LOCK:
        QUEUE["active"] = False
        QUEUE["items"] = []
        QUEUE["index"] = 0
        QUEUE["device_id"] = ""
        QUEUE["heard"] = False
        QUEUE["expected_end"] = 0.0
        QUEUE["advancing"] = False
        QUEUE["handoff"] = False
        QUEUE["fade_token"] = ""
        QUEUE["faded_index"] = -1
        QUEUE["expect_mix"] = False
        QUEUE["blend_until"] = 0.0
    stop_mixes()


def track_has_ended(player_state, position, duration, idle_reason, heard, expected_end, now, started_at):
    """True when a queued song is finished and the next one should start."""
    if now - started_at < 4:
        return False
    if player_state == "PAUSED":
        return False
    reason = str(idle_reason or "").upper()
    if heard and player_state == "IDLE":
        if "FINISHED" in reason or reason in ("", "NONE", "0"):
            return True
        # A finished single item is sometimes reported as cancelled once the receiver exits.
        if "CANCEL" in reason and expected_end and now >= expected_end - 1:
            return True
    if heard and duration > 1 and position >= duration - 1 and player_state != "BUFFERING":
        return True
    if expected_end and now >= expected_end + 1 and player_state not in ("PLAYING", "BUFFERING", "PAUSED"):
        return True
    return False


def remember_track(item, device_id, volume, index):
    duration = int(item.get("duration") or 0)
    now = time.time()
    with QUEUE_LOCK:
        QUEUE["heard"] = False
        QUEUE["started_at"] = now
        QUEUE["index"] = index
        QUEUE["device_id"] = device_id
        QUEUE["volume"] = volume
        QUEUE["expected_end"] = now + duration + 5 if duration > 1 else 0.0
    PLAYER.update({
        "playing": True,
        "position": 0,
        "duration": duration,
        "title": item.get("title") or "",
        "artist": item.get("artist") or "",
        "album_id": item.get("albumId") or "",
        "track": index,
        "state": "PLAYING",
        "error": None,
        "rating_key": str(item.get("ratingKey") or ""),
        "output": device_id,
        "generation": int(PLAYER.get("generation") or 0) + 1,
    })


def play_queued_item(item, device_id, volume, index, restart_app=True, cast_volume=None):
    _url, _content_type, meta = stream_for(item["ratingKey"])
    played = dict(item)
    played["title"] = meta.get("title") or item.get("title") or ""
    played["artist"] = meta.get("grandparentTitle") or item.get("artist") or ""
    played["ratingKey"] = str(item.get("ratingKey") or "")
    if local_output(device_id):
        stop_active_cast()
        remember_track(played, device_id, volume, index)
        return
    level = volume if cast_volume is None else cast_volume
    cast_play(device_id, _url, _content_type, meta, level, restart_app=restart_app)
    remember_track(played, device_id, volume, index)


def finish_queue_move():
    with QUEUE_LOCK:
        QUEUE["advancing"] = False
        QUEUE["heard"] = False
        QUEUE["started_at"] = time.time()


def move_queue(delta, force=False):
    with QUEUE_LOCK:
        if (not force and QUEUE["advancing"]) or not QUEUE["items"]:
            return False
        step = 1 if delta >= 0 else -1
        nxt = resolve_index(QUEUE["items"], QUEUE["index"] + delta, step)
        if nxt is None:
            if delta > 0:
                QUEUE["active"] = False
            return False
        item = dict(QUEUE["items"][nxt])
        device_id = QUEUE["device_id"]
        volume = QUEUE["volume"]
        QUEUE["advancing"] = True
        QUEUE["active"] = True
    try:
        play_queued_item(item, device_id, volume, nxt)
        return True
    except Exception:
        with QUEUE_LOCK:
            QUEUE["active"] = False
        raise
    finally:
        finish_queue_move()


def play_queue_index(index, cast_volume=None, restart_app=True):
    with QUEUE_LOCK:
        if not QUEUE["items"] or index < 0 or index >= len(QUEUE["items"]):
            QUEUE["active"] = False
            return False
        item = dict(QUEUE["items"][index])
        device_id = QUEUE["device_id"]
        volume = QUEUE["volume"]
        QUEUE["advancing"] = True
        QUEUE["active"] = True
    try:
        play_queued_item(item, device_id, volume, index, restart_app=restart_app, cast_volume=cast_volume)
        return True
    except Exception:
        with QUEUE_LOCK:
            QUEUE["active"] = False
        raise
    finally:
        finish_queue_move()


MIXES = {}
MIX_LOCK = threading.Lock()


def stop_mixes():
    with MIX_LOCK:
        mixes = list(MIXES.values())
        MIXES.clear()
    for mix in mixes:
        mix.stop()


def playback_origin():
    host = os.environ.get("TERRACE_ADVERTISE_HOST", "").strip()
    if not host:
        addresses, _networks = lan_ipv4()
        if addresses:
            host = addresses[0]
    if not host:
        host = "127.0.0.1"
    return f"http://{host}:{PORT}"


def mix_command(url_a, url_b, start_seconds, fade_seconds):
    fade = max(1.0, min(CROSSFADE_SECONDS, float(fade_seconds)))
    start = max(0.0, float(start_seconds))
    binary = shutil.which("ffmpeg")
    graph = (
        f"[0:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
        f"apad=whole_dur={fade:.3f},atrim=0:{fade:.3f}[a];"
        f"[1:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[b];"
        f"[a][b]acrossfade=d={fade:.3f}:c1=tri:c2=tri"
    )
    return [
        binary,
        "-nostdin", "-hide_banner", "-loglevel", "error",
        "-ss", f"{start:.3f}", "-t", f"{fade:.3f}", "-i", url_a,
        "-i", url_b,
        "-filter_complex", graph,
        "-vn", "-f", "mp3", "-b:a", "192k", "-write_xing", "0",
        "pipe:1",
    ]


def fade_level(target, step, steps, direction):
    if steps <= 0:
        return target
    if direction == "out":
        return target * (1 - (step / steps))
    return target * (step / steps)


class MixStream:
    def __init__(self, proc):
        self.proc = proc
        self.parts = []
        self.done = False
        self.cv = threading.Condition()
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        try:
            while True:
                blob = self.proc.stdout.read(8192)
                if not blob:
                    break
                with self.cv:
                    self.parts.append(blob)
                    self.cv.notify_all()
        except Exception:
            pass
        finally:
            with self.cv:
                self.done = True
                self.cv.notify_all()

    def wait_ready(self, timeout):
        deadline = time.time() + timeout
        with self.cv:
            while not self.parts and not self.done and time.time() < deadline:
                self.cv.wait(timeout=0.2)
            return bool(self.parts)

    def stop(self):
        try:
            if self.proc.poll() is None:
                self.proc.kill()
        except Exception:
            return

    def generate(self):
        index = 0
        while True:
            with self.cv:
                while index >= len(self.parts) and not self.done:
                    self.cv.wait(timeout=0.5)
                if index >= len(self.parts) and self.done:
                    return
                chunk = self.parts[index]
                index += 1
            yield chunk


def handoff_alive(token):
    with QUEUE_LOCK:
        return QUEUE.get("fade_token") == token and QUEUE.get("active")


def cancel_handoff(restore=True):
    with QUEUE_LOCK:
        QUEUE["fade_token"] = ""
        QUEUE["handoff"] = False
        QUEUE["advancing"] = False
        QUEUE["expect_mix"] = False
        QUEUE["blend_until"] = 0.0
        volume = QUEUE.get("volume") or 0
    stop_mixes()
    if not restore:
        return
    cast = ACTIVE_CAST.get("cast")
    if cast is None:
        return
    try:
        cast.set_volume(max(0, min(1, float(volume))))
    except Exception:
        return


def forget_song(rating_key):
    """Drop a rating key from the live queue. Returns play, stop, keep, or idle."""
    cancel_handoff(restore=False)
    key = str(rating_key or "")
    with QUEUE_LOCK:
        if not QUEUE["items"]:
            return "idle"
        old = list(QUEUE["items"])
        index = QUEUE["index"] if 0 <= QUEUE["index"] < len(old) else 0
        current = str(old[index].get("ratingKey") or "")
        items = [item for item in old if str(item.get("ratingKey") or "") != key]
        removed_before = 0
        for at, item in enumerate(old):
            if at >= index:
                break
            if str(item.get("ratingKey") or "") == key:
                removed_before += 1
        QUEUE["items"] = items
        QUEUE["faded_index"] = -1
        if not items:
            QUEUE["active"] = False
            QUEUE["index"] = 0
            return "stop" if current == key else "idle"
        new_index = index - removed_before
        if current == key:
            if new_index >= len(items):
                QUEUE["active"] = False
                return "stop"
            QUEUE["index"] = new_index
            QUEUE["active"] = True
            return "play"
        if new_index < 0:
            new_index = 0
        if new_index >= len(items):
            new_index = len(items) - 1
        QUEUE["index"] = new_index
        return "keep"


def set_cast_volume(level):
    cast = ACTIVE_CAST.get("cast")
    if cast is None:
        return
    try:
        cast.set_volume(max(0, min(1, float(level))))
    except Exception:
        return


def play_overlap(token, current, nxt, nxt_index, device_id, volume, position):
    binary = shutil.which("ffmpeg")
    if not binary:
        return False
    try:
        url_a, _type_a, _meta_a = stream_for(current["ratingKey"])
        url_b, _type_b, meta_b = stream_for(nxt["ratingKey"])
    except Exception:
        return False
    if not handoff_alive(token):
        return False
    duration = float(current.get("duration") or 0)
    remaining = max(1.0, min(CROSSFADE_SECONDS, duration - float(position or 0)))
    start = max(0.0, float(position or 0))
    try:
        proc = subprocess.Popen(
            mix_command(url_a, url_b, start, remaining),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    mix = MixStream(proc)
    mix_token = uuid.uuid4().hex
    with MIX_LOCK:
        old = list(MIXES.values())
        MIXES.clear()
        MIXES[mix_token] = mix
    for item in old:
        item.stop()
    if not mix.wait_ready(6):
        mix.stop()
        with MIX_LOCK:
            MIXES.pop(mix_token, None)
        return False
    if not handoff_alive(token):
        mix.stop()
        return False
    url = f"{playback_origin()}/api/crossfade/{mix_token}"
    with QUEUE_LOCK:
        QUEUE["expect_mix"] = True
        QUEUE["load_failed"] = 0.0
    try:
        cast_play(device_id, url, "audio/mpeg", meta_b, volume, restart_app=False)
    except Exception:
        try:
            cast_play(device_id, url, "audio/mpeg", meta_b, volume, restart_app=True)
        except Exception:
            mix.stop()
            with QUEUE_LOCK:
                QUEUE["expect_mix"] = False
            return False
    if not handoff_alive(token):
        stop_active_cast()
        return False
    played = dict(nxt)
    played["title"] = meta_b.get("title") or nxt.get("title") or ""
    played["artist"] = meta_b.get("grandparentTitle") or nxt.get("artist") or ""
    played["ratingKey"] = str(nxt.get("ratingKey") or "")
    remember_track(played, device_id, volume, nxt_index)
    with QUEUE_LOCK:
        QUEUE["blend_until"] = time.time() + 8
    print("Crossfade blended into the next song", flush=True)
    return True


def volume_crossfade(token, nxt_index):
    with QUEUE_LOCK:
        target = float(QUEUE.get("volume") or 0.35)
        started = QUEUE.get("started_at") or time.time()
        duration = 0.0
        if QUEUE["items"] and 0 <= QUEUE["index"] < len(QUEUE["items"]):
            duration = float(QUEUE["items"][QUEUE["index"]].get("duration") or 0)
    remaining = CROSSFADE_SECONDS
    if duration > 1:
        elapsed = max(0.0, time.time() - started)
        remaining = min(CROSSFADE_SECONDS, max(0.0, duration - elapsed))
    if remaining < 0.4:
        remaining = 0
    steps = 10 if remaining else 1
    pause = remaining / steps
    for step in range(1, steps + 1):
        if not handoff_alive(token):
            return False
        with QUEUE_LOCK:
            target = float(QUEUE.get("volume") or target)
        set_cast_volume(fade_level(target, step, steps, "out"))
        time.sleep(pause)
    if not handoff_alive(token):
        return False
    try:
        played = play_queue_index(nxt_index, cast_volume=0, restart_app=False)
    except Exception as exc:
        PLAYER["error"] = public_error(exc)
        return False
    if not played or not handoff_alive(token):
        return False
    with QUEUE_LOCK:
        QUEUE["blend_until"] = time.time() + CROSSFADE_SECONDS + 3
    for step in range(1, steps + 1):
        if not handoff_alive(token):
            return False
        with QUEUE_LOCK:
            target = float(QUEUE.get("volume") or target)
        set_cast_volume(fade_level(target, step, steps, "in"))
        time.sleep(CROSSFADE_SECONDS / steps)
    with QUEUE_LOCK:
        target = float(QUEUE.get("volume") or target)
    set_cast_volume(target)
    print("Crossfade faded into the next song", flush=True)
    return True


def run_handoff(token, index, nxt_index):
    try:
        with QUEUE_LOCK:
            if index < 0 or nxt_index < 0 or nxt_index >= len(QUEUE["items"]) or index >= len(QUEUE["items"]):
                return
            current = dict(QUEUE["items"][index])
            nxt = dict(QUEUE["items"][nxt_index])
            device_id = QUEUE["device_id"]
            volume = QUEUE["volume"]
        position = PLAYER.get("position") or 0
        blended = False
        if shutil.which("ffmpeg"):
            blended = play_overlap(token, current, nxt, nxt_index, device_id, volume, position)
        if blended:
            return
        if not handoff_alive(token):
            return
        volume_crossfade(token, nxt_index)
    except Exception as exc:
        PLAYER["error"] = public_error(exc)
    finally:
        with QUEUE_LOCK:
            if QUEUE.get("fade_token") == token:
                QUEUE["fade_token"] = ""
                QUEUE["handoff"] = False
                QUEUE["advancing"] = False


def maybe_start_crossfade(player_state, position, duration, started):
    if time.time() - started < 6:
        return False
    if not crossfade_due(player_state, position, duration):
        return False
    with QUEUE_LOCK:
        if not QUEUE["active"] or QUEUE["advancing"] or QUEUE["handoff"] or not QUEUE["items"]:
            return False
        index = QUEUE["index"]
        if QUEUE.get("faded_index") == index:
            return False
        nxt = resolve_index(QUEUE["items"], index + 1, 1)
        if nxt is None:
            return False
        token = uuid.uuid4().hex
        QUEUE["handoff"] = True
        QUEUE["fade_token"] = token
        QUEUE["advancing"] = True
        QUEUE["faded_index"] = index
    threading.Thread(target=run_handoff, args=(token, index, nxt), daemon=True).start()
    return True


class _QueueStatusListener:
    """Wake the queue watcher when the speaker pushes a status. Playback does not wait on a browser."""

    def new_media_status(self, status):
        QUEUE_WAKE.set()

    def load_media_failed(self, queue_item_id, error_code):
        with QUEUE_LOCK:
            if QUEUE.get("expect_mix"):
                QUEUE["load_failed"] = time.time()
        QUEUE_WAKE.set()


QUEUE_WAKE = threading.Event()
QUEUE_LISTENER = _QueueStatusListener()
QUEUE_LISTENING = set()


def ensure_queue_listener(cast):
    if cast is None:
        return
    ident = id(cast)
    if ident in QUEUE_LISTENING:
        return
    try:
        cast.media_controller.register_status_listener(QUEUE_LISTENER)
        QUEUE_LISTENING.add(ident)
    except Exception:
        return
    QUEUE_WAKE.set()


def consider_queue_advance():
    with QUEUE_LOCK:
        if not QUEUE["active"] or QUEUE["advancing"]:
            return
        started = QUEUE["started_at"]
        heard = QUEUE["heard"]
        expected = QUEUE["expected_end"]
        item_duration = 0.0
        if local_output(QUEUE.get("device_id")):
            return
        if QUEUE["items"]:
            try:
                item_duration = float(QUEUE["items"][QUEUE["index"]].get("duration") or 0)
            except (TypeError, ValueError, IndexError):
                item_duration = 0.0
    cast = ACTIVE_CAST.get("cast")
    if cast is None:
        return
    ensure_queue_listener(cast)
    try:
        cast.media_controller.update_status()
    except Exception:
        pass
    try:
        status = cast.media_controller.status
    except Exception:
        return
    player_state = status.player_state or ""
    position = status.adjusted_current_time
    if position is None:
        position = status.current_time or 0
    try:
        position = float(position or 0)
    except (TypeError, ValueError):
        position = 0.0
    try:
        duration = float(status.duration or 0)
    except (TypeError, ValueError):
        duration = 0.0
    if duration <= 1:
        duration = item_duration
    now = time.time()
    with QUEUE_LOCK:
        if not QUEUE["active"] or QUEUE["advancing"]:
            return
        if player_state in ("PLAYING", "BUFFERING"):
            QUEUE["heard"] = True
            heard = True
            if player_state == "PLAYING" and duration > 1:
                QUEUE["expected_end"] = now + max(0.0, duration - position)
                expected = QUEUE["expected_end"]
        elif not expected and item_duration > 1:
            QUEUE["expected_end"] = started + item_duration + 5
            expected = QUEUE["expected_end"]
        handoff = QUEUE.get("handoff")
        expect_mix = QUEUE.get("expect_mix")
        load_failed = QUEUE.get("load_failed") or 0
        mix_index = QUEUE["index"]
        blend_until = QUEUE.get("blend_until") or 0
    if now < blend_until:
        return
    if expect_mix and load_failed and not heard and not handoff and now - load_failed < 20:
        with QUEUE_LOCK:
            QUEUE["expect_mix"] = False
            QUEUE["load_failed"] = 0.0
        try:
            play_queue_index(mix_index, restart_app=True)
        except Exception as exc:
            PLAYER["error"] = public_error(exc)
            PLAYER["playing"] = False
        return
    if player_state == "PLAYING" and expect_mix:
        with QUEUE_LOCK:
            QUEUE["expect_mix"] = False
    if handoff:
        return
    if maybe_start_crossfade(player_state, position, duration, started):
        return
    if track_has_ended(player_state, position, duration, getattr(status, "idle_reason", None), heard, expected, now, started):
        try:
            move_queue(1)
        except Exception as exc:
            PLAYER["error"] = public_error(exc)
            PLAYER["playing"] = False


def queue_watcher():
    """Advance the speaker queue from this process. A locked iPad does not run this loop."""
    while True:
        QUEUE_WAKE.wait(1)
        QUEUE_WAKE.clear()
        try:
            consider_queue_advance()
        except Exception:
            continue


def cast_play(device_id, url, content_type, meta, volume, restart_app=True):
    with CAST_LOCK:
        cast = CASTS.get(device_id)
        if cast is None:
            scan_cast()
            cast = CASTS.get(device_id)
        if cast is None:
            raise RuntimeError("That Cast speaker did not answer. Look for speakers again.")
        previous = ACTIVE_CAST.get("cast")
        if previous is not None and previous is not cast:
            silence(previous)
        cast.wait(timeout=8)
        # A speaker already running another app ignores a new song until that app quits.
        # A crossfade stays in the current app so the blend is not cut by a restart.
        if restart_app:
            try:
                cast.quit_app()
            except Exception:
                pass
            cast.wait(timeout=8)
        cast.set_volume(max(0, min(1, float(volume))))
        thumb = meta.get("thumb") or meta.get("parentThumb") or ""
        image = None
        if thumb and SESSION.get("server_uri"):
            image = f"{SESSION['server_uri']}{thumb}?X-Plex-Token={SESSION['token']}"
        cast.media_controller.play_media(
            url,
            content_type,
            title=meta.get("title") or "Terrace",
            thumb=image,
            current_time=0,
            autoplay=True,
            stream_type="BUFFERED",
            metadata={
                "metadataType": 3,
                "title": meta.get("title") or "",
                "artist": meta.get("grandparentTitle") or meta.get("originalTitle") or "",
                "albumName": meta.get("parentTitle") or "",
                "images": [{"url": image}] if image else [],
            },
        )
        cast.media_controller.block_until_active(timeout=12)
        ACTIVE_CAST["cast"] = cast
        ensure_queue_listener(cast)


SEEK_HOLD = {"until": 0.0, "position": 0}


def read_cast_player():
    cast = ACTIVE_CAST.get("cast")
    if cast is None:
        return
    try:
        status = cast.media_controller.status
        if time.time() < SEEK_HOLD["until"]:
            PLAYER["position"] = SEEK_HOLD["position"]
        else:
            position = status.adjusted_current_time
            if position is None:
                position = status.current_time or 0
            PLAYER["position"] = max(0, int(position))
        if status.duration:
            PLAYER["duration"] = int(status.duration)
        PLAYER["state"] = status.player_state or ""
        PLAYER["playing"] = PLAYER["state"] == "PLAYING"
    except Exception:
        return


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        if args and str(args[0]).startswith(("GET /api/art", "GET /api/stream")):
            return
        super().log_message(fmt, *args)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/status":
            if not local_output(PLAYER.get("output")):
                read_cast_player()
            return self.send_json(public_status())
        if parsed.path == "/api/library/stamp":
            try:
                return self.send_json({"updated": library_stamp()})
            except RuntimeError as exc:
                return self.send_json({"error": str(exc)}, 502)
        if parsed.path == "/api/library":
            try:
                return self.send_json({"albums": album_rows(), "updated": library_stamp()})
            except RuntimeError as exc:
                return self.send_json({"error": str(exc)}, 502)
        if parsed.path.startswith("/api/album/"):
            album_id = parsed.path.rsplit("/", 1)[-1]
            extra = (parse_qs(parsed.query).get("ids") or [""])[0]
            album_ids = [album_id] + [part for part in extra.split(",") if part and part != album_id]
            try:
                return self.send_json({"tracks": track_rows(album_ids)})
            except RuntimeError as exc:
                return self.send_json({"error": str(exc)}, 502)
        if parsed.path == "/api/shuffle":
            size = (parse_qs(parsed.query).get("size") or ["40"])[0]
            try:
                return self.send_json({"tracks": shuffle_tracks(size)})
            except RuntimeError as exc:
                return self.send_json({"error": str(exc)}, 502)
        if parsed.path == "/api/search":
            query = (parse_qs(parsed.query).get("q") or [""])[0]
            try:
                return self.send_json(search_library(query))
            except RuntimeError as exc:
                return self.send_json({"error": str(exc)}, 502)
        if parsed.path.startswith("/api/art/"):
            return self.send_art(parsed.path.rsplit("/", 1)[-1])
        if parsed.path.startswith("/api/stream/"):
            return self.send_stream(parsed.path.rsplit("/", 1)[-1])
        if parsed.path.startswith("/api/crossfade/"):
            return self.send_crossfade(parsed.path.rsplit("/", 1)[-1])
        if parsed.path == "/api/auth/poll":
            return self.poll_auth()
        if parsed.path.startswith("/api/"):
            return self.send_json({"error": "Not found"}, 404)
        if parsed.path in ("/remote", "/remote/"):
            return self.send_file("/remote.html")
        return self.send_file(parsed.path)

    def do_POST(self):
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw.decode() or "{}")
        except json.JSONDecodeError:
            body = {}
        if parsed.path == "/api/auth/start":
            return self.start_auth()
        if parsed.path == "/api/auth/out":
            SESSION["token"] = None
            SESSION["account"] = None
            SESSION["server_uri"] = None
            SESSION["server_name"] = None
            SESSION["library_key"] = None
            SESSION["library_name"] = None
            save_session(SESSION)
            return self.send_json(public_status())
        if parsed.path == "/api/cast/scan":
            scan_cast()
            return self.send_json(public_status())
        if parsed.path == "/api/play":
            return self.play(body)
        if parsed.path == "/api/queue":
            return self.queue(body)
        if parsed.path == "/api/transport":
            return self.transport(body)
        if parsed.path == "/api/playback":
            return self.playback(body)
        return self.send_json({"error": "Not found"}, 404)

    def start_auth(self):
        try:
            pin = plex_json(
                "https://plex.tv/api/v2/pins?strong=true",
                method="POST",
                data=b"",
            )
        except RuntimeError as exc:
            return self.send_json({"error": str(exc)}, 502)
        SESSION["pin_id"] = pin.get("id")
        code = pin.get("code")
        link = (
            "https://app.plex.tv/auth#?"
            f"clientID={SESSION['client_id']}&code={code}"
            "&context[device][product]=Terrace"
        )
        save_session(SESSION)
        return self.send_json({"code": code, "url": link})

    def poll_auth(self):
        pin_id = SESSION.get("pin_id")
        if not pin_id:
            return self.send_json(public_status())
        try:
            pin = plex_json(f"https://plex.tv/api/v2/pins/{pin_id}")
        except RuntimeError as exc:
            return self.send_json({"error": str(exc)}, 502)
        token = pin.get("authToken")
        if token:
            SESSION["token"] = token
            SESSION["pin_id"] = None
            try:
                refresh_account()
            except RuntimeError as exc:
                save_session(SESSION)
                status = public_status()
                status["error"] = str(exc)
                return self.send_json(status)
        return self.send_json(public_status())

    def checked_output(self, device_id):
        if not SESSION.get("token"):
            return None, ( {"error": "Sign in to Plex first."}, 400 )
        if local_output(device_id):
            return {"id": device_id, "kind": "local"}, None
        device = next((item for item in CAST["devices"] if item["id"] == device_id), None)
        if device is None:
            PLAYER["error"] = "Choose a Cast speaker in Settings. The sample names are not real devices."
            return None, (public_status(), 400)
        return device, None

    def play(self, body):
        rating_key = body.get("ratingKey")
        device_id = body.get("outputId")
        if not rating_key:
            return self.send_json({"error": "No song selected."}, 400)
        if not track_allowed(rating_key):
            return self.send_json({"error": "That song is set aside. Play all songs to hear it."}, 403)
        device, rejected = self.checked_output(device_id)
        if rejected:
            return self.send_json(*rejected)
        clear_queue()
        PLAYER["listener"] = str(body.get("listener") or "")
        try:
            url, content_type, meta = stream_for(rating_key)
            if local_output(device_id):
                stop_active_cast()
            else:
                cast_play(device_id, url, content_type, meta, body.get("volume", 0.35))
        except Exception as exc:
            PLAYER["error"] = public_error(exc)
            PLAYER["playing"] = False
            return self.send_json(public_status(), 502)
        PLAYER.update({
            "playing": True,
            "position": 0,
            "duration": int(body.get("duration") or 0),
            "title": meta.get("title") or body.get("title") or "",
            "artist": meta.get("grandparentTitle") or body.get("artist") or "",
            "album_id": body.get("albumId") or "",
            "track": int(body.get("track") or 0),
            "error": None,
            "rating_key": str(rating_key),
            "state": "PLAYING",
            "output": device_id,
            "generation": int(PLAYER.get("generation") or 0) + 1,
        })
        return self.send_json(public_status())

    def queue(self, body):
        device_id = body.get("outputId")
        device, rejected = self.checked_output(device_id)
        if rejected:
            return self.send_json(*rejected)
        tracks = []
        for item in body.get("tracks") or []:
            if not isinstance(item, dict):
                continue
            rating_key = str(item.get("ratingKey") or "")
            if not rating_key:
                continue
            tracks.append({
                "ratingKey": rating_key,
                "title": item.get("title") or "",
                "artist": item.get("artist") or "",
                "albumId": str(item.get("albumId") or ""),
                "duration": int(item.get("duration") or 0),
            })
        if not tracks:
            return self.send_json({"error": "No songs in the queue."}, 400)
        try:
            index = int(body.get("index") or 0)
        except (TypeError, ValueError):
            index = 0
        index = min(max(index, 0), len(tracks) - 1)
        keys = blocked_keys()
        if keys is not None:
            chosen = tracks[index]["ratingKey"]
            kept = [item for item in tracks if track_allowed(item["ratingKey"], keys)]
            if not kept:
                return self.send_json({"error": "Those songs are set aside. Play all songs to hear them."}, 403)
            if not track_allowed(chosen, keys):
                later = [item for item in tracks[index:] if track_allowed(item["ratingKey"], keys)]
                chosen = later[0]["ratingKey"] if later else kept[0]["ratingKey"]
            index = 0
            for at, item in enumerate(kept):
                if item["ratingKey"] == chosen:
                    index = at
                    break
            tracks = kept
        try:
            volume = float(body.get("volume", 0.35))
        except (TypeError, ValueError):
            volume = 0.35
        PLAYER["listener"] = str(body.get("listener") or "")
        cancel_handoff(restore=False)
        with QUEUE_LOCK:
            QUEUE["items"] = tracks
            QUEUE["index"] = index
            QUEUE["device_id"] = device_id
            QUEUE["volume"] = volume
            QUEUE["active"] = True
            QUEUE["advancing"] = True
            QUEUE["handoff"] = False
            QUEUE["fade_token"] = ""
            QUEUE["faded_index"] = -1
            QUEUE["expect_mix"] = False
            QUEUE["blend_until"] = 0.0
            item = dict(tracks[index])
        try:
            play_queued_item(item, device_id, volume, index)
        except Exception as exc:
            with QUEUE_LOCK:
                QUEUE["active"] = False
                QUEUE["advancing"] = False
            PLAYER["error"] = public_error(exc)
            PLAYER["playing"] = False
            return self.send_json(public_status(), 502)
        finally:
            with QUEUE_LOCK:
                if QUEUE["advancing"]:
                    QUEUE["advancing"] = False
        return self.send_json(public_status())

    def transport(self, body):
        action = body.get("action")
        if local_output(active_output_id()):
            return self.transport_local(body)
        cast = ACTIVE_CAST.get("cast")
        if action in ("stop", "pause", "next", "previous", "seek"):
            cancel_handoff(restore=action != "stop")
        if cast is None:
            return self.send_json(public_status())
        mc = cast.media_controller
        try:
            if action == "stop":
                clear_queue()
                stop_active_cast()
            elif action == "pause":
                mc.pause()
                PLAYER["playing"] = False
                PLAYER["state"] = "PAUSED"
            elif action == "play":
                mc.play()
                PLAYER["playing"] = True
                PLAYER["state"] = "PLAYING"
            elif action == "next":
                move_queue(1)
            elif action == "previous":
                move_queue(-1)
            elif action == "volume":
                try:
                    level = max(0, min(1, float(body.get("value") or 0)))
                except (TypeError, ValueError):
                    level = 0
                cast.set_volume(level)
                with QUEUE_LOCK:
                    QUEUE["volume"] = level
            elif action == "seek":
                position = float(body.get("position") or 0)
                mc.seek(position)
                PLAYER["position"] = int(position)
                SEEK_HOLD["until"] = time.time() + 2.5
                SEEK_HOLD["position"] = int(position)
        except Exception as exc:
            PLAYER["error"] = public_error(exc)
        return self.send_json(public_status())

    def transport_local(self, body):
        action = body.get("action")
        if action in ("stop", "pause", "next", "previous", "seek", "ended"):
            cancel_handoff(restore=False)
        try:
            if action == "stop":
                clear_queue()
                stop_active_cast()
                PLAYER["playing"] = False
                PLAYER["state"] = "IDLE"
                PLAYER["rating_key"] = ""
                PLAYER["title"] = ""
                PLAYER["artist"] = ""
            elif action == "pause":
                PLAYER["playing"] = False
                PLAYER["state"] = "PAUSED"
            elif action == "play":
                PLAYER["playing"] = True
                PLAYER["state"] = "PLAYING"
            elif action == "next":
                if not move_queue(1):
                    PLAYER["playing"] = False
                    PLAYER["state"] = "IDLE"
            elif action == "previous":
                if not move_queue(-1):
                    PLAYER["position"] = 0
                    PLAYER["generation"] = int(PLAYER.get("generation") or 0) + 1
            elif action == "ended":
                key = str(body.get("ratingKey") or "")
                current = str(PLAYER.get("rating_key") or "")
                if key and current and key != current:
                    return self.send_json(public_status())
                with QUEUE_LOCK:
                    busy = bool(QUEUE.get("advancing"))
                if busy:
                    return self.send_json(public_status())
                if not move_queue(1):
                    PLAYER["playing"] = False
                    PLAYER["state"] = "IDLE"
                    PLAYER["rating_key"] = ""
            elif action == "volume":
                try:
                    level = max(0, min(1, float(body.get("value") or 0)))
                except (TypeError, ValueError):
                    level = 0
                with QUEUE_LOCK:
                    QUEUE["volume"] = level
            elif action == "seek":
                try:
                    position = max(0, int(float(body.get("position") or 0)))
                except (TypeError, ValueError):
                    position = 0
                PLAYER["position"] = position
                PLAYER["generation"] = int(PLAYER.get("generation") or 0) + 1
                SEEK_HOLD["until"] = time.time() + 2.5
                SEEK_HOLD["position"] = position
            elif action == "progress":
                key = str(body.get("ratingKey") or "")
                current = str(PLAYER.get("rating_key") or "")
                if key and current and key != current:
                    return self.send_json(public_status())
                if time.time() >= SEEK_HOLD["until"]:
                    try:
                        position = max(0, int(float(body.get("position") or 0)))
                    except (TypeError, ValueError):
                        position = PLAYER["position"]
                    PLAYER["position"] = position
                if PLAYER["position"] > 4:
                    with QUEUE_LOCK:
                        QUEUE["heard"] = True
        except Exception as exc:
            PLAYER["error"] = public_error(exc)
        return self.send_json(public_status())

    def playback(self, body):
        action = body.get("action")
        if action == "mode":
            mode = body.get("mode")
            if mode not in ("all", "blacklist"):
                return self.send_json({"error": "Unknown playback mode."}, 400)
            with PLAYBACK_LOCK:
                PLAYBACK["mode"] = mode
                save_playback(PLAYBACK)
            return self.send_json(public_status())
        if action == "block":
            had_pin = bool(PLAYBACK.get("pin"))
            err = accept_pin(body.get("pin"), create=True)
            if err:
                return self.send_json({"error": err, "pinSet": had_pin}, 403)
            key = str(body.get("ratingKey") or PLAYER.get("rating_key") or "")
            if not key:
                return self.send_json({"error": "No song is playing."}, 400)
            title = str(body.get("title") or PLAYER.get("title") or "")
            artist = str(body.get("artist") or PLAYER.get("artist") or "")
            with PLAYBACK_LOCK:
                if not any(str(item.get("ratingKey")) == key for item in PLAYBACK["blocked"]):
                    PLAYBACK["blocked"].append({
                        "ratingKey": key,
                        "title": title,
                        "artist": artist,
                    })
                PLAYBACK["mode"] = "blacklist"
                save_playback(PLAYBACK)
            outcome = forget_song(key)
            if outcome == "play":
                try:
                    with QUEUE_LOCK:
                        index = QUEUE["index"]
                    play_queue_index(index)
                except Exception as exc:
                    PLAYER["error"] = public_error(exc)
            elif outcome == "stop" or outcome == "idle":
                if outcome == "stop" or str(PLAYER.get("rating_key") or "") == key:
                    stop_active_cast()
                    PLAYER["playing"] = False
                    if str(PLAYER.get("rating_key") or "") == key:
                        PLAYER["rating_key"] = ""
            return self.send_json(public_status())
        if action == "reset":
            err = accept_pin(body.get("pin"), create=False)
            if err:
                return self.send_json({"error": err, "pinSet": bool(PLAYBACK.get("pin"))}, 403)
            with PLAYBACK_LOCK:
                PLAYBACK["blocked"] = []
                PLAYBACK["mode"] = "all"
                save_playback(PLAYBACK)
            return self.send_json(public_status())
        if action == "list":
            err = accept_pin(body.get("pin"), create=False)
            if err:
                return self.send_json({"error": err, "pinSet": bool(PLAYBACK.get("pin"))}, 403)
            return self.send_json(playback_payload())
        if action == "release":
            err = accept_pin(body.get("pin"), create=False)
            if err:
                return self.send_json({"error": err, "pinSet": bool(PLAYBACK.get("pin"))}, 403)
            key = str(body.get("ratingKey") or "")
            if not key:
                return self.send_json({"error": "No song selected."}, 400)
            with PLAYBACK_LOCK:
                PLAYBACK["blocked"] = [
                    item for item in PLAYBACK["blocked"]
                    if str(item.get("ratingKey") or "") != key
                ]
                save_playback(PLAYBACK)
            return self.send_json(playback_payload())
        if action == "qr":
            had_pin = bool(PLAYBACK.get("pin"))
            err = accept_pin(body.get("pin"), create=True)
            if err:
                return self.send_json({"error": err, "pinSet": had_pin}, 403)
            page = playback_origin() + "/remote.html"
            try:
                png = terrace_qr.qr_png(page)
            except ValueError:
                return self.send_json({"error": "Could not make the code."}, 500)
            payload = public_status()
            payload["qr"] = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
            return self.send_json(payload)
        return self.send_json({"error": "Unknown playback action."}, 400)

    def send_crossfade(self, token):
        if not re.fullmatch(r"[0-9a-f]{32}", str(token or "")):
            return self.send_json({"error": "Not found"}, 404)
        with MIX_LOCK:
            mix = MIXES.get(token)
        if mix is None:
            return self.send_json({"error": "Not found"}, 404)
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            for chunk in mix.generate():
                self.wfile.write(chunk)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    def send_stream(self, rating_key):
        rating_key = unquote(str(rating_key or ""))
        if not rating_key or not SESSION.get("token"):
            return self.send_json({"error": "Not found"}, 404)
        try:
            url, content_type, _meta = stream_for(rating_key)
        except Exception:
            return self.send_json({"error": "That song cannot be played on this device."}, 404)
        headers = {}
        requested = self.headers.get("Range")
        if requested:
            headers["Range"] = requested
        try:
            upstream = urlopen(Request(url, headers=headers), timeout=30)
        except HTTPError as exc:
            if exc.code not in (200, 206):
                return self.send_json({"error": "The song did not load."}, 502)
            upstream = exc
        except URLError:
            return self.send_json({"error": "The song did not load."}, 502)
        code = getattr(upstream, "status", None) or getattr(upstream, "code", 200)
        if code not in (200, 206):
            code = 200
        length = upstream.headers.get("Content-Length")
        self.send_response(code)
        self.send_header("Content-Type", upstream.headers.get("Content-Type", content_type))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "private, no-store")
        ranged = upstream.headers.get("Content-Range")
        if ranged:
            self.send_header("Content-Range", ranged)
        if length:
            self.send_header("Content-Length", length)
        else:
            self.close_connection = True
        self.end_headers()
        try:
            while True:
                chunk = upstream.read(64 * 1024)
                if not chunk:
                    break
                self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return
        finally:
            upstream.close()

    def send_art(self, album_id):
        token = SESSION.get("token")
        base = SESSION.get("server_uri")
        if not (token and base and album_id.isdigit()):
            return self.send_json({"error": "No artwork"}, 404)
        url = f"{base}/library/metadata/{album_id}/thumb?X-Plex-Token={token}"
        try:
            with urlopen(Request(url, headers=plex_headers(token)), timeout=15) as res:
                data = res.read()
                kind = res.headers.get("Content-Type", "image/jpeg")
        except (HTTPError, URLError):
            return self.send_json({"error": "No artwork"}, 404)
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "private, max-age=3600")
        self.end_headers()
        self.wfile.write(data)

    def send_file(self, path):
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        target = (UI / rel).resolve()
        if UI not in target.parents and target != UI:
            return self.send_json({"error": "Not found"}, 404)
        if not target.is_file():
            return self.send_json({"error": "Not found"}, 404)
        kind = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "text/javascript; charset=utf-8",
            ".ttf": "font/ttf",
            ".txt": "text/plain; charset=utf-8",
            ".png": "image/png",
        }.get(target.suffix, "application/octet-stream")
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, payload, status=200):
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


def main():
    threading.Thread(target=scan_cast, daemon=True).start()
    threading.Thread(target=queue_watcher, daemon=True).start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Terrace is at http://{HOST}:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
