# ![EaseView — A colour overlay for Windows](screenshots/easeview.svg)

<p align="center">
  <a href="https://github.com/Ropaxyz/EaseView/actions/workflows/build.yml"><img alt="Windows build" src="https://github.com/Ropaxyz/EaseView/actions/workflows/build.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/Ropaxyz/EaseView/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/Ropaxyz/EaseView/actions/workflows/tests.yml/badge.svg?branch=main"></a>
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-008673"></a>
</p>

<p align="center">
  <strong><a href="https://github.com/Ropaxyz/EaseView/actions/workflows/build.yml">Windows builds</a> &nbsp; · &nbsp; <a href="https://github.com/Ropaxyz/EaseView/releases/latest">Latest release</a> &nbsp; · &nbsp; <a href="installer/DEPLOY.md">School deployment</a> &nbsp; · &nbsp; <a href="#keyboard-shortcuts">Shortcuts</a></strong>
</p>

EaseView adds a gentle tint over your screen. Pick a colour, adjust its strength and keep reading, typing or clicking through to the apps underneath. Each monitor can have its own tint.

## Download [EaseView 3.3.0](https://github.com/Ropaxyz/EaseView/releases/tag/v3.3.0)

Choose one download for Windows x64.

| Download | When to use it |
| --- | --- |
| [Standalone EXE](https://github.com/Ropaxyz/EaseView/releases/download/v3.3.0/EaseView.exe) | Run EaseView without installing it. For portable settings, put an empty `portable.ini` beside the EXE in a writable folder. |
| [Setup EXE](https://github.com/Ropaxyz/EaseView/releases/download/v3.3.0/EaseView_3.3.0_x64-setup.exe) | Run as an administrator to install for everyone on a shared PC. |
| [MSI installer](https://github.com/Ropaxyz/EaseView/releases/download/v3.3.0/EaseView_3.3.0_x64_en-US.msi) | Deploy across a school with Group Policy. See the [IT guide](installer/DEPLOY.md) for defaults, silent installation and upgrades. |

These builds are unsigned. [Download SHA-256 checksums](https://github.com/Ropaxyz/EaseView/releases/download/v3.3.0/SHA256SUMS.txt) to verify the files.

## Find a comfortable tint

<p align="center">
  <img src="screenshots/app-ui.png" width="44%" alt="Light theme with eight colour presets, strength and density sliders">
  &nbsp;&nbsp;
  <img src="screenshots/app-dark.png" width="44%" alt="Dark theme with Mint selected and a one-minute pause countdown">
</p>

1. **Choose a colour.** Try Cream or Mint, or pick a custom shade. Selecting a colour turns the overlay on.
2. **Adjust the tint.** Strength controls how much of the colour you see. Density makes the shade softer or more vivid.
3. **Save your choice.** Go to **File → Profiles → Save current as profile**. You can switch between reading and evening settings without changing your shortcuts or schedule.

| When you want to… | Try this |
| --- | --- |
| Keep a second screen a different colour | Open **Screens**, select the display and clear **Use main colour and strength**. Choose a tint and strength, then select **Apply**. Density stays shared. |
| Take a screenshot or join a call | Choose **Pause** for 10 seconds to 5 minutes. Select **Resume now** to finish early. |
| Use a warmer tint after dark | Set a daily schedule or use sunset and sunrise. You can still toggle the overlay yourself. |
| Make the controls easier to see | Choose light, dark, system or high contrast and adjust the font size. |
| Move to another PC | Use **File → Export settings** and import the file on the other PC. Check the screen assignments afterwards. |

## Keyboard shortcuts

These work when the EaseView window has focus. To use shortcuts while EaseView is in the tray, enable global hotkeys in **Settings → Hotkey settings**. They’re off by default and may require administrator rights.

| Keys | Action |
| --- | --- |
| <kbd>Ctrl</kbd> + <kbd>Shift</kbd> + <kbd>O</kbd> | Toggle the overlay |
| <kbd>Ctrl</kbd> + <kbd>Shift</kbd> + <kbd>↑</kbd> / <kbd>↓</kbd> | Adjust strength |
| <kbd>Ctrl</kbd> + <kbd>Shift</kbd> + <kbd>→</kbd> / <kbd>←</kbd> | Adjust density |
| <kbd>Esc</kbd> | Hide the overlay or close the open dialog |
| <kbd>Tab</kbd> then <kbd>Enter</kbd> or <kbd>Space</kbd> | Move between controls and activate one |

<details>
<summary><strong>Settings, updates and troubleshooting</strong></summary>

EaseView stores files in `%USERPROFILE%` or beside the executable in portable mode.

| File | Purpose |
| --- | --- |
| `.easeview_settings.json` | Saved settings |
| `.easeview_profiles/` | Saved colour profiles |
| `.easeview.log` | Rotating diagnostic log |
| `.easeview.lock` | Fallback single-instance lock |

EaseView backs up corrupt settings with a timestamp before restoring defaults. Some exclusive fullscreen games can appear above the tint.

Machine installations leave updates to IT by default. Standalone copies check the original public release feed. See [deployment and updates](installer/DEPLOY.md) for policy options.

</details>

<details>
<summary><strong>Run from source and build on Windows</strong></summary>

Use Python 3.13 x64 in a virtual environment.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python screen_overlay.py
```

Use `--minimized` to start in the tray or `--version` to print the version.

```powershell
python -m unittest test_screen_overlay -v
python -m PyInstaller --clean --noconfirm EaseView.spec
```

Alternatively, run `build_windows.bat` to install dependencies, test and package the standalone EXE. For the MSI and setup EXE, follow the [installer build instructions](installer/DEPLOY.md#build).

Pillow and pystray provide the tray icon. The requirements also include pywin32 for Windows integration, keyboard for global hotkeys, requests for update checks and Astral for sunrise and sunset scheduling.

</details>

---

[MIT licence](LICENSE) · [Atkinson Hyperlegible font licence](fonts/OFL.txt) · [Ross Paxton](mailto:Ross.paxton@south-ayrshire.gov.uk)
