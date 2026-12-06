# Contributing

Thanks for looking at TerrazMuzik. The project is maintained by LigaNode Research and Technology LLC and released under the MIT License. A contribution you send for this repository is licensed under that same MIT License.

## Before you open a pull request

- Do not include `data/session.json`, `data/playback.json`, passwords, Plex tokens, or a music library.
- Do not include a personal folder path as a default in the setup window.
- Run `python3 -m compileall -q server.py terrace_qr.py install/setup-wizard.py`.
- Run `bash -n` on each file in `install/*.sh`.
- Keep `ui/remote.html` usable on the browser in an iPad that cannot be updated. That page avoids `const`, `let`, arrow functions, `async`/`await`, `??`, `?.`, flex `gap`, `aspect-ratio`, and the `inset` property.

## How to propose a change

1. Fork the repository and create a branch from `main`.
2. Make the change in that branch.
3. Open a pull request. Say what a person can do after the change that they could not do before.
4. Do not add a new dependency unless the pull request says why the standard library is not enough.

Issues are for defects and for concrete changes. A security report does not belong in a public issue. Use [SECURITY.md](SECURITY.md).

## What the pieces are

`server.py` is the player. Restart it after a Python change. The browser reads `ui/` from disk, so a page change does not need a restart.

`install/install-debian.sh` is the installer that has been used on a real server. Change it only when the pull request says which install step changed. `install/install-rpm.sh` and `install/install-other.sh` are present and have had dry runs.

The Mac window source is `install/HomemuzikSetup.swift`. `install/setup-command.command` compiles it. The built `.app` is not stored in git.

## Local player

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./serve.sh
```

Sign in from the page. The token stays in `data/session.json` on that computer. That file is gitignored. Leave it that way.
