#!/usr/bin/python3
"""Mac wizard that installs Terrace homeMuzik on a Linux server.

The password stays in memory for this run. It is not written to disk or the log.
A music-file copy that cannot finish is explained in the log. Setup still continues.
"""

import getpass
import json
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading

SOURCE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REMOTE_DIR = "/tmp/homemuzik-install/source"


def prefs_path():
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/homemuzik-setup.txt")
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "homemuzik-setup.txt")
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "homemuzik-setup.txt")
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9._-]{0,31}$")
HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,252}$")
PATH_RE = re.compile(r"^/[A-Za-z0-9._/-]+$")
PACKAGES = {
    "deb": ("install/install-debian.sh", "Ubuntu or Debian"),
    "rpm": ("install/install-rpm.sh", "Fedora, RHEL, or Rocky"),
    "other": ("install/install-other.sh", "Other Linux"),
}


def music_failure_reason(output, code):
    """One sentence for a failed music copy. The raw tool log can be long."""
    text = (output or "").strip()
    lower = text.lower()
    if "permission denied" in lower:
        return "The server refused the copy (permission denied)."
    if "no space left" in lower or "disk quota" in lower:
        return "The server ran out of disk space."
    if "command not found" in lower and "rsync" in lower:
        return "rsync is not installed on this computer."
    if "no such file" in lower or "not a directory" in lower:
        return "A folder in the music path does not exist."
    if "connection refused" in lower or "connection reset" in lower or "broken pipe" in lower:
        return "The connection to the server closed during the copy."
    if "authentication" in lower or "auth fail" in lower:
        return "The server rejected the sign-in during the copy."
    if text:
        last = text.splitlines()[-1].strip()
        if len(last) > 240:
            last = last[:240] + "..."
        return "The copy stopped (%s): %s" % (code, last)
    return "The copy stopped with status %s." % code


def load_prefs():
    values = {}
    try:
        with open(prefs_path(), "r", encoding="utf-8") as handle:
            for line in handle:
                if "=" not in line:
                    continue
                key, value = line.strip().split("=", 1)
                values[key] = value
    except OSError:
        pass
    return values


def save_prefs(values):
    path = prefs_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    lines = ["%s=%s\n" % (key, values[key]) for key in sorted(values)]
    with open(path, "w", encoding="utf-8") as handle:
        handle.writelines(lines)
    os.chmod(path, 0o600)


class Installer(object):
    def __init__(self, host, port, user, password, admin, music, music_local, terrace_port, package, log):
        self.host = host
        self.port = str(port)
        self.user = user
        self.password = password
        self.admin = admin
        self.music = music
        self.music_local = music_local
        self.terrace_port = str(terrace_port)
        self.package = package
        self.log = log
        self.proc = None
        self.tmpdir = None
        self.sock = None
        self.askpass = None
        self.use_master = sys.platform != "win32"
        self.music_warning = None

    def redact(self, text):
        if self.password:
            text = text.replace(self.password, "********")
        return text

    def say(self, text):
        self.log(self.redact(text))

    def env_for(self, askpass):
        env = os.environ.copy()
        env["SSH_ASKPASS"] = askpass
        env["SSH_ASKPASS_REQUIRE"] = "force"
        env["DISPLAY"] = env.get("DISPLAY") or ":0"
        env["HOMEMUZIK_ASKPASS_VALUE"] = self.password
        return env

    def ssh_cmd(self):
        command = [
            "ssh",
            "-p", self.port,
            "-T",
            "-o", "StrictHostKeyChecking=accept-new",
            "-o", "ConnectTimeout=15",
            "-o", "ServerAliveInterval=15",
            "-o", "NumberOfPasswordPrompts=1",
            "-o", "PreferredAuthentications=password,keyboard-interactive",
            "-o", "PubkeyAuthentication=no",
            "-o", "IdentitiesOnly=yes",
        ]
        if self.use_master and self.sock:
            command.extend([
                "-o", "ControlPath=" + self.sock,
                "-o", "ControlMaster=no",
            ])
        command.append("%s@%s" % (self.user, self.host))
        return command

    def run_ssh(self, command, stdin_text=None, check=True):
        cmd = self.ssh_cmd()
        cmd.append(command)
        return self.run(cmd, stdin_text=stdin_text, check=check)

    def run(self, cmd, stdin_text=None, stdin_bytes=None, check=True):
        askpass = self.askpass or os.path.join(self.tmpdir, "askpass")
        has_stdin = (stdin_bytes is not None) or (stdin_text is not None and stdin_text != "")
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE if has_stdin else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=self.env_for(askpass),
            start_new_session=True,
        )
        self.proc = proc
        errors = []

        def write_stdin():
            try:
                if stdin_bytes is not None:
                    proc.stdin.write(stdin_bytes)
                elif stdin_text is not None:
                    proc.stdin.write(stdin_text.encode("utf-8"))
                proc.stdin.flush()
            except Exception as exc:
                errors.append(str(exc))
            finally:
                try:
                    proc.stdin.close()
                except Exception:
                    pass

        writer = None
        if has_stdin:
            writer = threading.Thread(target=write_stdin)
            writer.start()

        while True:
            line = proc.stdout.readline()
            if not line:
                break
            self.say(line.decode("utf-8", "replace").rstrip("\n"))

        if writer is not None:
            writer.join()
        code = proc.wait()
        self.proc = None
        if errors:
            raise RuntimeError("Could not send data to server (%s)." % errors[0])
        if check and code != 0:
            raise RuntimeError("Command failed (%s)." % code)
        return code

    def write_askpass(self):
        if sys.platform == "win32":
            path = os.path.join(self.tmpdir, "askpass.cmd")
            # The password stays in the environment. It is not written into this file.
            text = (
                "@echo off\r\n"
                "powershell.exe -NoProfile -Command "
                "\"[Console]::Out.WriteLine($env:HOMEMUZIK_ASKPASS_VALUE)\"\r\n"
            )
            with open(path, "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
            return path
        path = os.path.join(self.tmpdir, "askpass")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\nprintf '%s\\n' \"$HOMEMUZIK_ASKPASS_VALUE\"\n")
        os.chmod(path, stat.S_IRWXU)
        return path

    def prepare(self):
        self.tmpdir = tempfile.mkdtemp(prefix="homemuzik-")
        os.chmod(self.tmpdir, 0o700)
        self.askpass = self.write_askpass()
        self.sock = os.path.join(self.tmpdir, "cm.sock") if self.use_master else None
        self.say("Signing in to %s." % self.host)
        if not self.use_master:
            self.say("Each step signs in on its own.")
            self.run_ssh("mkdir -p " + shlex.quote(REMOTE_DIR))
            return
        err_path = os.path.join(self.tmpdir, "ssh-master.err")
        err_file = open(err_path, "w", encoding="utf-8")
        cmd = [
            "ssh",
            "-p", self.port,
            "-M", "-S", self.sock, "-f", "-N",
            "-o", "StrictHostKeyChecking=accept-new",
            "-o", "ConnectTimeout=15",
            "-o", "ServerAliveInterval=15",
            "-o", "NumberOfPasswordPrompts=1",
            "-o", "PreferredAuthentications=password,keyboard-interactive",
            "-o", "PubkeyAuthentication=no",
            "-o", "IdentitiesOnly=yes",
            "%s@%s" % (self.user, self.host),
        ]
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=err_file,
            env=self.env_for(self.askpass),
            start_new_session=True,
        )
        self.proc = proc
        code = proc.wait()
        self.proc = None
        err_file.close()
        with open(err_path, "r", encoding="utf-8", errors="replace") as handle:
            master_err = handle.read().strip()
        if master_err:
            self.say(master_err)
        if code != 0:
            raise RuntimeError("Could not sign in to %s." % self.host)
        self.run_ssh("mkdir -p " + shlex.quote(REMOTE_DIR))

    def copy_project(self):
        self.say("Packing Terrace project files locally.")
        quoted = shlex.quote(REMOTE_DIR)
        self.run_ssh("rm -rf %s && mkdir -p %s" % (quoted, quoted))
        archive = os.path.join(self.tmpdir, "source.tar")
        env = os.environ.copy()
        env["COPYFILE_DISABLE"] = "1"
        packed = subprocess.run(
            [
                "tar", "--format", "ustar", "-C", SOURCE, "-cf", archive,
                "--exclude", "data",
                "--exclude", ".venv",
                "--exclude", "enclosure",
                "--exclude", "reference",
                "--exclude", "__pycache__",
                "--exclude", ".DS_Store",
                "--exclude", "*.pyc",
                ".",
            ],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        if packed.returncode != 0:
            detail = packed.stdout.decode("utf-8", "replace").strip()
            if detail:
                self.say(detail)
            raise RuntimeError("Could not pack the Terrace files.")
        listing = subprocess.check_output(["tar", "-tf", archive], text=True)
        if "./server.py\n" not in listing and "server.py\n" not in listing:
            raise RuntimeError("Could not pack the Terrace files.")
        if "data/session.json" in listing or "data/playback.json" in listing:
            raise RuntimeError("Refusing to copy session data.")

        self.say("Uploading Terrace archive to the server via SCP.")
        remote_tar = "/tmp/homemuzik-install/source.tar"
        scp_cmd = [
            "scp",
            "-P", self.port,
            "-o", "StrictHostKeyChecking=accept-new",
            "-o", "PubkeyAuthentication=no",
            "-o", "IdentitiesOnly=yes",
        ]
        if self.use_master and self.sock:
            scp_cmd.extend([
                "-o", "ControlPath=" + self.sock,
                "-o", "ControlMaster=no",
            ])
        scp_cmd.extend([archive, "%s@%s:%s" % (self.user, self.host, remote_tar)])

        scp_proc = subprocess.run(
            scp_cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=self.env_for(self.askpass),
        )

        if scp_proc.returncode != 0:
            output = scp_proc.stdout.decode("utf-8", "replace").strip()
            if output:
                self.say(output)
            raise RuntimeError("Could not upload Terrace files via SCP.")

        os.remove(archive)

        self.say("Extracting files on the server.")
        self.run_ssh("tar -xvf %s -C %s && rm -f %s" % (shlex.quote(remote_tar), quoted, shlex.quote(remote_tar)))

    def note_music(self, reason):
        self.music_warning = "Music files were not copied. %s Copy them later into %s as %s." % (
            reason, self.music, self.admin,
        )
        self.say(self.music_warning)

    def copy_music(self):
        try:
            self._copy_music()
        except Exception as exc:
            self.note_music(str(exc).rstrip(".") + ".")

    def _copy_music(self):
        if not self.music_local:
            self.note_music("No local music folder was entered.")
            return
        if not os.path.exists(self.music_local):
            self.note_music("The local folder %s does not exist on this computer." % self.music_local)
            return
        if not os.path.isdir(self.music_local):
            self.note_music("%s is not a folder." % self.music_local)
            return

        self.say("Copying music from %s to %s." % (self.music_local, self.music))
        stage_dir = "/tmp/homemuzik-music-stage"
        self.run_ssh("rm -rf %s && mkdir -p %s" % (shlex.quote(stage_dir), shlex.quote(stage_dir)))

        ssh_e = (
            "ssh -p %s -o StrictHostKeyChecking=accept-new "
            "-o PubkeyAuthentication=no -o IdentitiesOnly=yes"
        ) % self.port
        if self.use_master and self.sock:
            ssh_e += " -o ControlPath=%s -o ControlMaster=no" % self.sock
        rsync_cmd = [
            "rsync",
            "-avz",
            "-e", ssh_e,
            self.music_local.rstrip("/") + "/",
            "%s@%s:%s/" % (self.user, self.host, stage_dir),
        ]

        rsync_proc = subprocess.run(
            rsync_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=self.env_for(self.askpass),
        )

        if rsync_proc.returncode != 0:
            output = rsync_proc.stdout.decode("utf-8", "replace")
            self.note_music(music_failure_reason(output, rsync_proc.returncode))
            try:
                self.run_ssh("rm -rf " + shlex.quote(stage_dir), check=False)
            except Exception:
                pass
            return

        move_inner = "mkdir -p %s && cp -rn %s/. %s/ && chown -R %s:%s %s && rm -rf %s" % (
            shlex.quote(self.music),
            shlex.quote(stage_dir),
            shlex.quote(self.music),
            shlex.quote(self.admin),
            shlex.quote(self.admin),
            shlex.quote(self.music),
            shlex.quote(stage_dir),
        )
        if self.user == "root":
            code = self.run_ssh(move_inner, check=False)
        else:
            code = self.run_ssh(
                "sudo -S -p '' -- bash -c " + shlex.quote(move_inner),
                stdin_text=self.password + "\n",
                check=False,
            )
        if code != 0:
            self.note_music(
                "The files reached a temporary folder on the server, and the move into %s stopped with status %s."
                % (self.music, code)
            )
            return

        self.say("Music files copied.")

    def remote_install(self):
        script_name, label = PACKAGES[self.package]
        self.say("Installing with the %s packaging." % label)
        self.say("This can take several minutes. Playback on that server stops while it runs.")
        env_parts = ["HOMEMUZIK_ADMIN=%s" % shlex.quote(self.admin)]
        if self.music:
            env_parts.append("HOMEMUZIK_MUSIC=%s" % shlex.quote(self.music))
        if self.terrace_port:
            env_parts.append("TERRACE_PORT=%s" % shlex.quote(self.terrace_port))
        script = shlex.quote(REMOTE_DIR + "/" + script_name)
        inner = "env %s bash %s" % (" ".join(env_parts), script)
        if self.user == "root":
            command = inner
            stdin_text = None
        else:
            command = "sudo -S -p '' -- " + inner
            stdin_text = self.password + "\n"
        self.run_ssh(command, stdin_text=stdin_text)

    def close_master(self):
        if not self.sock or not os.path.exists(self.sock):
            return
        subprocess.call(
            ["ssh", "-S", self.sock, "-O", "exit", "%s@%s" % (self.user, self.host)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def cleanup(self):
        self.close_master()
        if self.tmpdir and os.path.isdir(self.tmpdir):
            shutil.rmtree(self.tmpdir, ignore_errors=True)
        self.password = ""

    def go(self):
        try:
            self.prepare()
            self.copy_project()
            self.copy_music()
            self.remote_install()
            self.say("Setup finished.")
            if self.music_warning:
                self.say(self.music_warning)
        finally:
            self.cleanup()


def run_install(data):
    host = str(data.get("host") or "")
    user = str(data.get("user") or "")
    password = str(data.get("password") or "")
    admin = str(data.get("admin") or user)
    music = str(data.get("music") or "/srv/homemuzik/music")
    music_local = str(data.get("music_local") or "")
    package = str(data.get("package") or "deb")
    if package not in PACKAGES:
        print("Setup stopped: choose Ubuntu/Debian, RPM, or Other Linux.", flush=True)
        return 1
    try:
        ssh_port = int(data.get("ssh_port") or 22)
        terrace_port = int(data.get("terrace_port") or 8787)
    except (TypeError, ValueError):
        print("Setup stopped: ports must be numbers.", flush=True)
        return 1
    if not HOST_RE.match(host) or not NAME_RE.match(user) or not password:
        print("Setup stopped: the server, username, or password is missing.", flush=True)
        return 1
    if not NAME_RE.match(admin) or admin == "root":
        print("Setup stopped: the music account must be a normal user.", flush=True)
        return 1
    if not PATH_RE.match(music):
        print("Setup stopped: the music folder must be an absolute path.", flush=True)
        return 1
    save_prefs({
        "host": host,
        "ssh_port": str(ssh_port),
        "user": user,
        "admin": admin,
        "music": music,
        "music_local": music_local,
        "terrace_port": str(terrace_port),
        "package": package,
    })

    def emit(line):
        print(line, flush=True)

    installer = Installer(
        host, ssh_port, user, password, admin, music, music_local, terrace_port, package, emit,
    )

    def stop(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    try:
        installer.go()
    except KeyboardInterrupt:
        print("Setup stopped.", flush=True)
        return 1
    except Exception as exc:
        print("Setup stopped: %s" % exc, flush=True)
        return 1
    return 0


def run_from_stdin():
    raw = sys.stdin.read()
    try:
        data = json.loads(raw)
    except ValueError:
        print("Setup stopped: the wizard sent an unreadable request.", flush=True)
        return 1
    return run_install(data)


def ask_value(label, default):
    suffix = " [%s]" % default if default else ""
    try:
        value = input("%s%s: " % (label, suffix))
    except EOFError:
        print()
        return None
    value = value.strip()
    return default if value == "" else value


def run_prompt():
    print("TerrazMuzik setup", flush=True)
    print("The remote page is for an iPad that can no longer be updated,", flush=True)
    print("and for old hardware whose browser cannot run the modern Plex site.", flush=True)
    print("This step installs the player on a Linux server at home.", flush=True)
    print("The password is used for this run and is not saved.", flush=True)
    print(flush=True)
    missing = [name for name in ("ssh", "scp", "tar") if shutil.which(name) is None]
    if missing:
        print("Setup stopped: install %s, then run this again." % ", ".join(missing), flush=True)
        if sys.platform == "win32":
            print("On Windows, turn on the OpenSSH Client optional feature.", flush=True)
        return 1
    prefs = load_prefs()
    host = ask_value("Server IP", prefs.get("host", ""))
    if host is None:
        print("Setup stopped.", flush=True)
        return 1
    ssh_port = ask_value("SSH port", prefs.get("ssh_port", "22"))
    user = ask_value("Username", prefs.get("user", ""))
    admin = ask_value("Music account", prefs.get("admin", user or ""))
    music = ask_value("Server music path", prefs.get("music", "/srv/homemuzik/music"))
    music_local = ask_value("Local music path", prefs.get("music_local", ""))
    terrace_port = ask_value("Terrace port", prefs.get("terrace_port", "8787"))
    print("Linux package:", flush=True)
    print("  1  Ubuntu or Debian", flush=True)
    print("  2  Fedora, RHEL, or Rocky", flush=True)
    print("  3  Other Linux", flush=True)
    current = {"deb": "1", "rpm": "2", "other": "3"}.get(prefs.get("package", "deb"), "1")
    choice = ask_value("Choice", current)
    package = {"1": "deb", "2": "rpm", "3": "other"}.get(choice or "", "")
    if not package:
        print("Setup stopped: choose 1, 2, or 3.", flush=True)
        return 1
    try:
        password = getpass.getpass("Password: ")
    except EOFError:
        print()
        print("Setup stopped.", flush=True)
        return 1
    if host is None or user is None or music is None:
        print("Setup stopped.", flush=True)
        return 1
    return run_install({
        "host": host,
        "ssh_port": ssh_port,
        "user": user,
        "password": password,
        "admin": admin or user,
        "music": music,
        "music_local": music_local or "",
        "terrace_port": terrace_port,
        "package": package,
    })


def main():
    if "--install" in sys.argv:
        sys.exit(run_from_stdin())
    if "--prompt" in sys.argv:
        sys.exit(run_prompt())
    print("On a Mac, open install/setup-command.command")
    print("On Windows, open install/setup-windows.cmd")
    print("On Linux, run install/setup-linux.sh")
    return 0


if __name__ == "__main__":
    main()