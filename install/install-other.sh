#!/bin/bash
# Install Terrace homeMuzik on a Linux system that is not using the deb or RPM script.
#
# Run this on the server, from a copy of the terrace-plex project:
#   sudo ./install/install-other.sh
#
# This packaging installs Terrace, the service, and the music folder.
# It does not install Plex Media Server and it does not upgrade the system.
# Install Plex for this distribution yourself, then add a Music library.
#
# Optional settings match install-debian.sh:
#   TERRACE_PREFIX, TERRACE_SOURCE, TERRACE_PORT, HOMEMUZIK_MUSIC, HOMEMUZIK_DRY_RUN
#
# A second run keeps data/. The script does not print a Plex token and
# does not forward a port to the internet.
set -euo pipefail

PREFIX=${TERRACE_PREFIX:-/opt/homemuzik}
SOURCE=${TERRACE_SOURCE:-$(cd "$(dirname "$0")/.." && pwd)}
PORT=${TERRACE_PORT:-8787}
MUSIC=${HOMEMUZIK_MUSIC:-/srv/homemuzik/music}
DRY=${HOMEMUZIK_DRY_RUN:-0}
ADMIN=${HOMEMUZIK_ADMIN:-${SUDO_USER:-}}
ENV_FILE=/etc/homemuzik/terrace.env
UNIT=/etc/systemd/system/terrace.service
PYTHON=python3

log() { printf '%s\n' "$*"; }
die() { printf 'install-other: %s\n' "$*" >&2; exit 1; }

require_root() {
  [ "$(id -u)" -eq 0 ] || die "Run this with sudo."
}

require_systemd() {
  command -v systemctl >/dev/null 2>&1 || die "This packaging needs systemd. Terrace was not installed."
  if [ -r /etc/os-release ]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    log "System: ${PRETTY_NAME:-${ID:-Linux}}"
  else
    log "System: Linux"
  fi
}

require_python() {
  command -v python3 >/dev/null 2>&1 || die "python3 is not installed. Install Python 3.11 or newer, then run this installer again."
  python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' \
    || die "Terrace needs Python 3.11 or newer. Install it with this system's package manager, then run this installer again."
  python3 -c 'import venv' \
    || die "Python's venv module is missing. Install the matching venv package, then run this installer again."
  PYTHON=python3
}

require_admin() {
  [ -n "$ADMIN" ] && [ "$ADMIN" != root ] || die "Set HOMEMUZIK_ADMIN to the account that will copy MP3s."
  id "$ADMIN" >/dev/null 2>&1 || die "Account $ADMIN does not exist on this server."
}

require_source() {
  [ -f "$SOURCE/server.py" ] || die "Missing $SOURCE/server.py"
  [ -f "$SOURCE/terrace_qr.py" ] || die "Missing $SOURCE/terrace_qr.py"
  [ -f "$SOURCE/requirements.txt" ] || die "Missing $SOURCE/requirements.txt"
  [ -f "$SOURCE/ui/remote.html" ] || die "Missing $SOURCE/ui/remote.html"
}

require_port() {
  case $PORT in
    ''|*[!0-9]*) die "TERRACE_PORT must be a number." ;;
  esac
  [ "$PORT" -ge 1 ] && [ "$PORT" -le 65535 ] || die "TERRACE_PORT is out of range."
  case $PREFIX in
    /*) ;;
    *) die "TERRACE_PREFIX must be an absolute path." ;;
  esac
  case $PREFIX in
    /|/usr|/etc|/var|/home|/srv) die "Refusing to install into $PREFIX." ;;
  esac
  case $MUSIC in
    /*) ;;
    *) die "HOMEMUZIK_MUSIC must be an absolute path." ;;
  esac
  case $MUSIC in
    /|/srv|/opt|/home|/var) die "HOMEMUZIK_MUSIC must be a folder under a path, not $MUSIC." ;;
  esac
}

lan_ip() {
  local ip=""
  if command -v ip >/dev/null 2>&1; then
    ip=$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for (i = 1; i <= NF; i++) if ($i == "src") { print $(i + 1); exit }}')
  fi
  case $ip in
    10.*|192.168.*|172.1[6-9].*|172.2[0-9].*|172.3[0-1].*) printf '%s\n' "$ip" ;;
    *) printf '\n' ;;
  esac
}

port_busy() {
  command -v ss >/dev/null 2>&1 || return 1
  ss -ltn | awk '{print $4}' | grep -Eq "(^|:|\\])${PORT}$"
}

our_unit() {
  [ -f "$UNIT" ] && grep -Fq "$PREFIX/server.py" "$UNIT"
}

refuse_other_terrace() {
  if [ -f "$UNIT" ] && ! our_unit; then
    die "A Terrace service is already installed. It was left as it is."
  fi
  if port_busy && ! our_unit; then
    die "TCP $PORT is already in use. The existing player was left as it is."
  fi
}

note_tools() {
  log "This packaging does not upgrade the system and does not install Plex."
  if command -v ffmpeg >/dev/null 2>&1; then
    log "ffmpeg is already installed."
  else
    log "ffmpeg is not installed. Terrace still runs. A blended song ending needs ffmpeg from this distribution."
  fi
  if ! command -v rsync >/dev/null 2>&1; then
    die "rsync is not installed. Install it, then run this installer again."
  fi
}

enable_ssh() {
  if [ "$DRY" = 1 ]; then
    log "dry-run: systemctl enable --now ssh or sshd, when that unit exists"
    return 0
  fi
  systemctl enable --now ssh >/dev/null 2>&1 || systemctl enable --now sshd >/dev/null 2>&1 || true
}

lan_firewall() {
  local net port
  if [ "$DRY" = 1 ]; then
    log "dry-run: if firewalld or ufw is active, allow LAN clients to SSH, Plex, and Terrace"
    return 0
  fi
  if systemctl is-active --quiet firewalld; then
    for net in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16; do
      for port in 22 32400 "$PORT"; do
        firewall-cmd --permanent \
          --add-rich-rule="rule family=\"ipv4\" source address=\"${net}\" port protocol=\"tcp\" port=\"${port}\" accept" \
          >/dev/null
      done
    done
    firewall-cmd --reload >/dev/null
    log "Firewall: LAN clients may use SSH, Plex, and Terrace. Nothing was opened to the public internet."
    return 0
  fi
  command -v ufw >/dev/null 2>&1 || {
    log "No active firewall tool was changed."
    return 0
  }
  ufw status 2>/dev/null | grep -q '^Status: active' || {
    log "No active firewall tool was changed."
    return 0
  }
  for net in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16; do
    ufw allow from "$net" to any port 22 proto tcp >/dev/null
    ufw allow from "$net" to any port 32400 proto tcp >/dev/null
    ufw allow from "$net" to any port "$PORT" proto tcp >/dev/null
  done
  log "Firewall: LAN clients may use SSH, Plex, and Terrace. Nothing was opened to the public internet."
}

prepare_accounts() {
  local shell
  if [ "$DRY" = 1 ]; then
    log "dry-run: group homemuzik, user terrace, music folder $MUSIC"
    return 0
  fi
  shell=$(command -v nologin || true)
  [ -n "$shell" ] || shell=/usr/sbin/nologin
  getent group homemuzik >/dev/null || groupadd --system homemuzik
  if id terrace >/dev/null 2>&1; then
    usermod -aG homemuzik terrace
  else
    useradd --system --no-create-home --shell "$shell" --user-group terrace
    usermod -aG homemuzik terrace
  fi
  if id plex >/dev/null 2>&1; then
    usermod -aG homemuzik plex
  else
    log "The plex account does not exist yet. After you install Plex, add that account to the homemuzik group so it can read the music."
  fi
  usermod -aG homemuzik "$ADMIN"
  install -d -m 0755 "$(dirname "$MUSIC")"
  install -d -o root -g homemuzik "$MUSIC"
  chmod 2770 "$MUSIC"
}

install_terrace_files() {
  if [ "$DRY" = 1 ]; then
    log "dry-run: copy Terrace into $PREFIX without data/"
    return 0
  fi
  install -d -m 0755 "$PREFIX" "$PREFIX/data"
  cp -p "$SOURCE/server.py" "$SOURCE/terrace_qr.py" "$SOURCE/serve.sh" "$SOURCE/requirements.txt" "$PREFIX/"
  rsync -a --delete --exclude '.DS_Store' "$SOURCE/ui/" "$PREFIX/ui/"
  if [ ! -d "$PREFIX/.venv" ]; then
    "$PYTHON" -m venv "$PREFIX/.venv"
  fi
  "$PREFIX/.venv/bin/pip" install --upgrade pip
  "$PREFIX/.venv/bin/pip" install -r "$PREFIX/requirements.txt"
  chown -R terrace:terrace "$PREFIX"
  chmod 700 "$PREFIX/data"
  if [ -f "$PREFIX/data/session.json" ]; then
    chmod 600 "$PREFIX/data/session.json"
  fi
  if [ -f "$PREFIX/data/playback.json" ]; then
    chmod 600 "$PREFIX/data/playback.json"
  fi
}

write_service() {
  local ip=$1
  if [ "$DRY" = 1 ]; then
    log "dry-run: write $ENV_FILE and $UNIT, then start terrace"
    return 0
  fi
  install -d -m 0755 /etc/homemuzik
  {
    printf 'TERRACE_HOST=0.0.0.0\n'
    printf 'TERRACE_PORT=%s\n' "$PORT"
    if [ -n "$ip" ]; then
      printf 'TERRACE_ADVERTISE_HOST=%s\n' "$ip"
    fi
  } > "$ENV_FILE"
  chmod 644 "$ENV_FILE"
  cat > "$UNIT" <<EOF
[Unit]
Description=Terrace homeMuzik
After=network-online.target plexmediaserver.service
Wants=network-online.target

[Service]
Type=simple
User=terrace
Group=terrace
WorkingDirectory=$PREFIX
EnvironmentFile=$ENV_FILE
ExecStart=$PREFIX/.venv/bin/python -u $PREFIX/server.py
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable terrace
}

wait_http() {
  local url=$1 tries=0
  while [ "$tries" -lt 45 ]; do
    if curl -fsS --max-time 3 -o /dev/null "$url"; then
      return 0
    fi
    tries=$((tries + 1))
    sleep 1
  done
  return 1
}

finish() {
  local ip=$1 plex_ok=no terrace_ok=no music_ok=no code=0
  if [ "$DRY" = 1 ]; then
    log "dry-run: would test Terrace and $MUSIC, and would report that Plex was not installed by this packaging"
    return 0
  fi
  log "Starting Terrace. Playback stops until it returns."
  systemctl restart terrace
  if systemctl cat plexmediaserver >/dev/null 2>&1; then
    systemctl restart plexmediaserver || true
    if wait_http "http://127.0.0.1:32400/identity"; then
      plex_ok=yes
    fi
  fi
  if [ "$plex_ok" != yes ]; then
    log "Plex was not installed by this packaging. Install Plex Media Server for this system, then add a Music library at $MUSIC."
  fi
  if wait_http "http://127.0.0.1:${PORT}/api/status"; then terrace_ok=yes; else code=1; fi
  if [ -d "$MUSIC" ] && runuser -u "$ADMIN" -- test -w "$MUSIC"; then
    if id plex >/dev/null 2>&1 && ! runuser -u plex -- test -r "$MUSIC"; then
      log "The music folder exists, and the plex account cannot read it yet."
      code=1
    else
      music_ok=yes
    fi
  else
    code=1
  fi
  [ -n "$ip" ] || ip=127.0.0.1
  log ""
  log "Copy MP3 files into $MUSIC as $ADMIN."
  log "When Plex is installed, open http://${ip}:32400/web on this network and add a Music library at that folder."
  log "Control playback at http://${ip}:${PORT}/remote.html"
  log ""
  log "--- homemuzik-result ---"
  log "package=other"
  log "music=$MUSIC"
  log "plex_url=http://${ip}:32400/web"
  log "terrace_url=http://${ip}:${PORT}/remote.html"
  log "plex_ok=$plex_ok"
  log "terrace_ok=$terrace_ok"
  log "music_ok=$music_ok"
  log "--- end ---"
  return "$code"
}

main() {
  local ip
  require_port
  require_source
  if [ "$DRY" = 1 ]; then
    log "Dry run. No packages or files will be changed."
  else
    require_root
    require_systemd
    require_admin
    require_python
    refuse_other_terrace
  fi
  ip=$(lan_ip || true)
  note_tools
  enable_ssh
  lan_firewall
  prepare_accounts
  install_terrace_files
  write_service "$ip"
  finish "$ip"
}

main "$@"
