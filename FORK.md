# This fork

The branch `chris` is a build of TuxTalk with changes the original doesn't have,
or doesn't have yet. Settings, downloads, the GNOME extension's id and the
program's folder (`/opt/talktype`) are the original's, so one replaces the other
in place and keeps your settings.

It started at the original's 0.30.0 test build (`40ed2d4c`, tagged `v0.30.0b1`).

## What's in it

Each change was made on a branch of its own and merged:

| Branch | What it does |
|---|---|
| `microphone-level` | A quiet voice is less often taken for silence |
| `processor-fallback` | Parakeet goes on on the processor while the graphics card is full |
| `phrase-joins` | A sentence dictated in two goes stays one sentence |
| `optional-dictation-keys` | Either dictation key can be switched off |
| `settings-grid` | Preferences' settings share one column and one height |
| `calmer-preferences`, `plain-titles` | Quieter Preferences, tabs and titles in plain words |
| `visible-focus` | The control the keyboard is on has a ring |
| `follow-desktop-theme` | Light and dark windows, as the desktop has them |
| `automatic-updates` | The AppImage can update itself |
| `automatic-updates-rpm` | The .rpm can update itself through dnf (switched off here, below) |
| `pause-ai` | Pause the AI in the menu frees its graphics memory |
| `ai-sleeps` | The AI gives its memory back after 5 minutes without use |

And, only here:

- The version ends in `+chris.N`: `0.30.0+chris.1` is newer than 0.30.0 and
  older than 0.30.1, for pip, rpm, dpkg and the update check
  (`compare_versions` in `install/update_checker.py`).
- Check for Updates, the AppImage's update information, the GNOME extension's
  download and the release notes read this repository's releases. Without one,
  the check says you're up to date.
- The .rpm isn't signed and has no timer for dnf's automatic updates. That
  timer reads the original's repository.
- Feedback goes to this repository's issues.
- A crashing speech engine or AI leaves no core dump.

Still from the original's releases: the Vulkan engine and Parakeet Ultra
(`ENGINE_URL` in `engines/whisper_vulkan.py`, `RELEASE_URL` in
`engines/parakeet_ultra.py`).

**Don't add the original's dnf repository** next to this build: `dnf upgrade`
would replace it with the original's next version.

## Building it

Podman and `fpm`, `rpmbuild` are needed (RELEASE.md, Steps 3 and 10):

```bash
./scripts/build-release.sh
TUXTALK_UNSIGNED=1 ./scripts/build-rpm.sh
```

The second makes `tuxtalk-<version>-1.x86_64.rpm` from the first one's AppImage
and adds it to `SHA256SUMS.txt`.

Before each build that goes on a computer, raise the number after `chris.` in
`pyproject.toml`, `src/tuxtalk/__init__.py` and the README's From source
command: dnf and the update check see a new build only by it.

## Installing it, and going back

On Fedora, in the folder with the package:

```bash
sudo dnf install ./tuxtalk-0.30.0+chris.1-1.x86_64.rpm
```

That replaces an installed TuxTalk, the original's too. dnf warns that it
skipped the signature check, as it does for every file it's given by hand.
Then quit TuxTalk from its menu and open it again.

Back to the original, with its .rpm from its release page:

```bash
sudo dnf downgrade ./tuxtalk-0.29.0-1.x86_64.rpm
```

Settings, words, commands and downloaded models stay, both ways: neither
package touches your home folder. If you switched the hold-to-talk key off,
choose one again before going back, as 0.29.0 expects one. Don't use
`dnf remove` for the change: it takes the hotkey helper away with it.

## Publishing a release

Only needed for updates from within TuxTalk, the GNOME extension and the source
install. Tag it `v<version>` (`v0.30.0+chris.1`), as a full release, with these
files:

- the .rpm, and the AppImage with its `.zsync` file
- `tuxtalk-gnome-extension.zip` (`./scripts/package-extension.sh`): on GNOME,
  TuxTalk downloads the extension from the latest release
- `SHA256SUMS.txt` with every one of them: TuxTalk installs nothing without it

GitHub reads the issue forms from the default branch, so make `chris` that, or
"New issue" offers the original's Discussions.

## Taking in a new release of the original

```bash
git fetch upstream --tags
git switch chris
git merge v0.31.0
```

The original takes some of these branches over in its own version. Where it
did, its version replaces ours, tests and texts included:

- **In its 0.31:** `processor-fallback`, `microphone-level`,
  `optional-dictation-keys` and `visible-focus`.
- **Some time after:** `settings-grid`, and `automatic-updates` once its
  downloads are signed.
- **To weigh:** 0.31 gets light and dark windows of its own, so compare them
  with `follow-desktop-theme` and keep one of the two, not a mix.
- **Ours alone:** `phrase-joins`, `plain-titles`, `calmer-preferences`,
  `automatic-updates-rpm`, `pause-ai` and `ai-sleeps`. They stay, and so does
  everything under "only here" above.

Then:

1. Set the version to the new one with `+chris.1`.
2. Look for addresses of the original that came in:
   `git grep -n "ronb1964/TuxTalk" -- src scripts gnome-extension .github README.md`.
   The two downloads above, the hotkey helper's service file and the README's
   thanks keep theirs.
3. If the .rpm got the update timer back in `scripts/build-rpm.sh`, take it out.
4. Run `packaging/update-translations.sh` and translate what it leaves empty.
   A .po file merged as text can hold a message twice.
5. If the GNOME extension changed on both sides, give it a version above both.
6. Run the tests (DEV_SETUP.md) and build.
