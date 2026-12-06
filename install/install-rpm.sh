#!/bin/bash
# Install Plex Media Server and Terrace homeMuzik on Fedora, RHEL, Rocky, or Alma.
#
# Run this on the server, from a copy of the terrace-plex project:
#   sudo ./install/install-rpm.sh
#
# The account that will copy music is SUDO_USER, or HOMEMUZIK_ADMIN.
# Optional settings match install-debian.sh:
#   TERRACE_PREFIX, TERRACE_SOURCE, TERRACE_PORT, HOMEMUZIK_MUSIC, HOMEMUZIK_DRY_RUN
#
# Plex is installed from https://repo.plex.tv/rpm/ after the published
# PlexSign.v2.key fingerprints are checked. A second run keeps data/.
# This script does not print a Plex token and does not forward a port.
set -euo pipefail

PREFIX=${TERRACE_PREFIX:-/opt/homemuzik}
SOURCE=${TERRACE_SOURCE:-$(cd "$(dirname "$0")/.." && pwd)}
PORT=${TERRACE_PORT:-8787}
MUSIC=${HOMEMUZIK_MUSIC:-/srv/homemuzik/music}
DRY=${HOMEMUZIK_DRY_RUN:-0}
ADMIN=${HOMEMUZIK_ADMIN:-${SUDO_USER:-}}
PLEX_KEY_URL=https://downloads.plex.tv/plex-keys/PlexSign.v2.key
PLEX_FPR_PRIMARY=6EFFEB478A6559D75C7C4FE706C521790B9CFFDE
PLEX_FPR_SIGN=B406F0897A39A570804260540A05F1E6E7AFD573
ENV_FILE=/etc/homemuzik/terrace.env
UNIT=/etc/systemd/system/terrace.service
PYTHON=python3
PM=dnf

log() { printf '%s\n' "$*"; }
die() { printf 'install-rpm: %s\n' "$*" >&2; exit 1; }

run() {
  if [ "$DRY" = 1 ]; then
    printf 'dry-run:'
    printf ' %q' "$@"
    printf '\n'
    return 0
  fi
  "$@"
}

require_root() {
  [ "$(id -u)" -eq 0 ] || die "Run this with sudo."
}

require_rpm() {
  [ -r /etc/os-release ] || die "This installer supports Fedora, RHEL, Rocky, and Alma."
  # shellcheck disable=SC1091
  . /etc/os-release
  case ${ID:-} in
    fedora|rhel|centos|rocky|almalinux|ol) ;;
    *)
      case ${ID_LIKE:-} in
        *rhel*|*fedora*) ;;
        *) die "This installer supports Fedora, RHEL, Rocky, and Alma. This machine is ${ID:-unknown}." ;;
      esac
      ;;
  esac
  if command -v dnf >/dev/null 2>&1; then
    PM=dnf
  elif command -v yum >/dev/null 2>&1; then
    PM=yum
  else
    die "This machine has neither dnf nor yum."
  fi
  log "System: ${PRETTY_NAME:-$ID}"
}

python_ok() {
  command -v "$1" >/dev/null 2>&1 || return 1
  "$1" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'
}

require_python() {
  if python_ok python3; then
    PYTHON=python3
    return 0
  fi
  log "The default python3 is older than 3.11. Installing python3.11 from this distribution."
  if [ "$DRY" = 1 ]; then
    PYTHON=python3.11
    return 0
  fi
  "$PM" -y install python3.11 || true
  if python_ok python3.11; then
    PYTHON=python3.11
    return 0
  fi
  die "Terrace needs Python 3.11 or newer. python3.11 could not be installed."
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

pkg() {
  if [ "$DRY" = 1 ]; then
    printf 'dry-run: %s' "$PM"
    printf ' %q' "$@"
    printf '\n'
    return 0
  fi
  "$PM" "$@"
}

install_packages() {
  log "Updating package lists and upgrading installed packages."
  pkg -y upgrade
  log "Installing the packages Plex and Terrace need."
  pkg -y install \
    ca-certificates curl gnupg2 python3 openssh-server rsync iproute
  if [ "$DRY" = 1 ]; then
    log "dry-run: install ffmpeg when this distribution provides it"
    return 0
  fi
  if "$PM" -y install ffmpeg; then
    log "ffmpeg is installed."
  else
    log "ffmpeg was not installed. Terrace still runs. A blended song ending needs ffmpeg from this distribution or from RPM Fusion."
  fi
}

install_plex_repo() {
  local tmp fpr saw_primary=0 saw_sign=0 policy="" candidate=""
  tmp=$(mktemp)
  if [ "$DRY" = 1 ]; then
    log "dry-run: download and check the Plex signing key, then write /etc/yum.repos.d/plex.repo"
    log "dry-run: install the latest plexmediaserver from repo.plex.tv"
    rm -f "$tmp"
    return 0
  fi
  curl -fsSL -o "$tmp" "$PLEX_KEY_URL"
  while IFS= read -r fpr; do
    [ -n "$fpr" ] || continue
    case $fpr in
      "$PLEX_FPR_PRIMARY") saw_primary=1 ;;
      "$PLEX_FPR_SIGN") saw_sign=1 ;;
      *) rm -f "$tmp"; die "Plex signing key fingerprint was not recognized." ;;
    esac
  done < <(gpg --show-keys --with-colons "$tmp" | awk -F: '$1 == "fpr" { print $10 }')
  [ "$saw_primary" = 1 ] && [ "$saw_sign" = 1 ] || { rm -f "$tmp"; die "Plex signing key is missing a published fingerprint."; }
  install -d -m 0755 /etc/pki/rpm-gpg
  install -m 0644 "$tmp" /etc/pki/rpm-gpg/PlexSign.v2.key
  rpm --import /etc/pki/rpm-gpg/PlexSign.v2.key
  rm -f "$tmp"
  rm -f /etc/yum.repos.d/plex*.repo
  cat > /etc/yum.repos.d/plex.repo <<'EOF'
[PlexTv]
name=Plex.tv
baseurl=https://repo.plex.tv/rpm/
enabled=1
gpgcheck=1
repo_gpgcheck=0
gpgkey=file:///etc/pki/rpm-gpg/PlexSign.v2.key
EOF
  log "Checking the package tool for the latest Plex Media Server."
  "$PM" -y makecache
  policy=$("$PM" -q repoquery --qf '%{repoid}' plexmediaserver 2>/dev/null || true)
  printf '%s\n' "$policy" | grep -q 'PlexTv' \
    || die "The Plex package that would be installed is not from repo.plex.tv."
  candidate=$("$PM" -q repoquery --latest-limit=1 --qf '%{name}-%{version}-%{release}' plexmediaserver 2>/dev/null || true)
  [ -n "$candidate" ] || die "The package tool has no installable Plex version after the update."
  log "Latest Plex package is $candidate."
  "$PM" -y install plexmediaserver
}

enable_ssh() {
  if [ "$DRY" = 1 ]; then
    log "dry-run: systemctl enable --now sshd"
    return 0
  fi
  systemctl enable --now sshd || systemctl enable --now ssh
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
  command -v ufw >/dev/null 2>&1 || return 0
  ufw status 2>/dev/null | grep -q '^Status: active' || return 0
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
  id plex >/dev/null 2>&1 && usermod -aG homemuzik plex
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
    log "dry-run: would test Plex, Terrace, and $MUSIC"
    return 0
  fi
  log "Restarting Plex and Terrace so the music folder is visible. Playback stops until they return."
  systemctl enable plexmediaserver || true
  systemctl restart plexmediaserver || true
  systemctl restart terrace
  if wait_http "http://127.0.0.1:32400/identity"; then plex_ok=yes; else code=1; fi
  if wait_http "http://127.0.0.1:${PORT}/api/status"; then terrace_ok=yes; else code=1; fi
  if [ -d "$MUSIC" ] && id plex >/dev/null 2>&1 && runuser -u plex -- test -r "$MUSIC" && runuser -u "$ADMIN" -- test -w "$MUSIC"; then
    music_ok=yes
  else
    code=1
  fi
  [ -n "$ip" ] || ip=127.0.0.1
  log ""
  log "Copy MP3 files into $MUSIC as $ADMIN."
  log "Open http://${ip}:32400/web on this network. Sign in if Plex asks, then add a Music library at that folder."
  log "Control playback at http://${ip}:${PORT}/remote.html"
  log ""
  log "--- homemuzik-result ---"
  log "package=rpm"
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
    require_rpm
    require_admin
  fi
  ip=$(lan_ip || true)
  install_packages
  if [ "$DRY" != 1 ]; then
    require_python
    refuse_other_terrace
  fi
  install_plex_repo
  enable_ssh
  lan_firewall
  prepare_accounts
  install_terrace_files
  write_service "$ip"
  finish "$ip"
}

main "$@"
