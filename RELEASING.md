# Releasing

A release of this repository is a git tag and a GitHub Release. The download pages are a separate project. They are not part of this repository.

## Before the tag

1. Update `CHANGELOG.md` and set `VERSION` to the same number.
2. Confirm `data/` is not tracked: `git ls-files data` prints nothing.
3. Confirm the Mac music-path default is empty in `install/HomemuzikSetup.swift`.
4. Run `python3 -m compileall -q server.py terrace_qr.py install/setup-wizard.py`.
5. Run `bash -n` on each file in `install/*.sh`.

## Tag and GitHub Release

```bash
git tag -a vX.Y.Z -m "TerrazMuzik X.Y.Z"
git push origin main
git push origin vX.Y.Z
gh release create vX.Y.Z --title "TerrazMuzik X.Y.Z" --notes-file CHANGELOG.md
```

Use the section for that version as the notes if the full changelog is too long.

The download archive is built from this source by the separate site project. Check that the archive contains `LICENSE` and does not contain `session.json` before attaching it to the GitHub Release.
