# EaseView for Windows x64

## Install and upgrade

Assign the MSI to computers through Group Policy Software Installation using a stable UNC path, or run one elevated command. The setup EXE wraps the same MSI, so either route upgrades the same installation. Close EaseView before maintenance. Keep the original MSI available for repair.

~~~bat
msiexec.exe /i "EaseView_3.3.0_x64_en-US.msi" /qn /norestart
EaseView_3.3.0_x64-setup.exe /S
~~~

A return code of 0 means success. 3010 means restart required. The app installs in Program Files\EaseView with an all-users Start menu shortcut. Installation leaves launch at sign-in unchanged. To update, deploy a package with a higher three-part version. Older packages cannot replace newer ones. Per-user settings remain in the pupil's profile.

Machine installations use a machine.install marker and leave updates to IT. Standalone builds check the original public Ropaxyz/EaseView releases and offer a link when a newer release is available. Publishing in the private repository alone does not notify public users. No GitHub sign-in is needed on pupil PCs.

## Set school defaults

Use Group Policy Preferences → Windows Settings → Registry. Set individual values under HKLM\SOFTWARE\Policies\EaseView or HKCU\SOFTWARE\Policies\EaseView. Computer values take priority per setting. Use the 64-bit registry view.

| Name | Type | Value |
| --- | --- | --- |
| DefaultColour | REG_SZ | Hex tint such as #FFF8E1 |
| DefaultOpacity | REG_DWORD | 10–60 percent, decimal |
| DefaultDensity | REG_DWORD | 50–150 percent, decimal |
| DefaultEnabled | REG_DWORD | 1 to start with the overlay on, 0 for off. Uses cream if no valid colour is set. |
| ManagedUpdates | REG_DWORD | 1 for IT-managed updates, 0 for public checks, omit for the installation default |

Defaults apply to new profiles and on reset. Pupils can change them. ManagedUpdates is read at every launch. Screen overrides follow Windows display names and can require adjustment if docking changes numbering. Profiles change the main appearance and keep screen overrides. Export settings to include overrides.

## Build

Use x64 Python 3.13 with requirements.txt. Run python -m PyInstaller --clean --noconfirm EaseView.spec from the repository root, then run the following in PowerShell with WiX 3.14 and NSIS 3 installed.

~~~powershell
./installer/build.ps1 -WixDir "C:\Program Files (x86)\WiX Toolset v3.14\bin" -Nsis "C:\Program Files (x86)\NSIS\makensis.exe"
~~~

The dist folder includes SHA256SUMS.txt. The build is unsigned. For a release, update VERSION in screen_overlay.py and use a matching v-prefixed tag. The workflow uploads the packages to the repository where it runs. Test installation, upgrade and removal on a pilot PC before school rollout.

Atkinson Hyperlegible is bundled under the [SIL Open Font License](../fonts/OFL.txt).
