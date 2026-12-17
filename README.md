# desktop-tweaks

Workspace for personal Windows desktop tooling on this laptop (Lenovo 21DC004JUS). Own layout, not tied to any skill.

## Layout
| Path | What |
|---|---|
| `D:\Tools\desktop-tweaks\lid-gpu-saver\` | **Main power flow.** AC/battery profile (resolution, Hz, Windows power mode, lid mode) and lid handling: GPU-heavy apps frozen, work mode for Claude Code / builds / serial (see its README) |
| `D:\Tools\desktop-tweaks\media-controller\` | iOS-style glass media bar (`glass-media-bar.py`, venv, settings.json, log). Reads power and lid state from Lid GPU Saver |
| `docs\` | Notes, known issues |
| `archive\` | Retired tools and experiments (`refresh-rate`, old WinForms bar, SMTC diagnostic) |

## Autostart
- Task Scheduler: `LidGpuSaver` (at log on, highest privileges), installed with `lid-gpu-saver\install-task.ps1` (elevated).
- Startup folder: `GlassMediaBar.lnk` -> `D:\Tools\desktop-tweaks\media-controller\run-glass-bar.vbs` -> `glass-media-bar.py`

## Settings
- Power profiles: `profiles` in `lid-gpu-saver\config.json`, then restart the `LidGpuSaver` task.
- Media bar: `media-controller\settings.json`.

## License
MIT, see `LICENSE`. Clawd's animation is `media-controller\clawd-art\clawd.ase` (edit it in LibreSprite, see the README there). `media-controller\clawd.py` is ported from ClaudeBar (MIT, Daniel Ibraev), licence in `media-controller\third_party\claudebar\`. Old copies in `versions\media-controller\` up to 0.25.7 are not covered (early ones were GPL-3.0 derived).

## Agent
Managed by AGENTS.md (CLAUDE.md imports it).

## Versioning
Per-tool semver in each tool's VERSION file, history in CHANGELOG.md, old copies in ersions\. Rules in AGENTS.md.


