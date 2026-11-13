# desktop-tweaks

Workspace for personal Windows desktop tooling on this laptop (Lenovo 21DC004JUS). Own layout, not tied to any skill.

## Layout
| Path | What |
|---|---|
| `D:\Tools\desktop-tweaks\refresh-rate\` | Auto-switch resolution / refresh rate / power mode on AC vs battery |
| `D:\Tools\desktop-tweaks\media-controller\` | iOS-style glass media bar (`glass-media-bar.py`, venv, settings.json, log) |
| `docs\` | Notes, known issues |
| `archive\` | Retired experiments (old WinForms bar, SMTC diagnostic) |

Both tools live inside this workspace (moved 2026-11-11; Startup shortcuts updated).

## Autostart (Startup folder)
- `AutoRefreshRate.lnk` -> `wscript D:\Tools\desktop-tweaks\refresh-rate\run-hidden.vbs` -> `auto-refresh.ps1`
- `GlassMediaBar.lnk` -> `D:\Tools\desktop-tweaks\media-controller\run-glass-bar.vbs` -> `glass-media-bar.py`

Remove either by deleting its shortcut in `shell:startup`.

## Settings
- Refresh tool: edit the top of `refresh-rate\auto-refresh.ps1` (`$AC`, `$Battery`, power modes), restart the script.
- Media bar: `media-controller\settings.json`.

## Credits
Media bar derived from MiniMediaController-Windows by TheQber (GPL-3.0).

## Agent
Managed by AGENTS.md (CLAUDE.md imports it).

## Versioning
Per-tool semver in each tool's VERSION file, history in CHANGELOG.md, old copies in ersions\. Rules in AGENTS.md.


