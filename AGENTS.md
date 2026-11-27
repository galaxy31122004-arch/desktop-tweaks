# AGENTS.md - desktop-tweaks

Manager instructions for any AI agent working in this workspace. This workspace has its own layout; do NOT apply personal skills (structured-workspace etc.). Global rules in `D:\Personal-Skills\GLOBAL_RULES.md` (storage on D:, caches on D:, no persistent env changes) still apply.

## Scope
Personal Windows desktop tooling for this laptop. Read `README.md` first for layout and autostart map.

## Rules
- Tools live in `D:\Tools\desktop-tweaks\media-controller\` and `D:\Tools\desktop-tweaks\lid-gpu-saver\` (C#, rebuild with its `build.ps1`; autostart = scheduled task `LidGpuSaver`); if you move them, update the Startup shortcuts, the .vbs launchers and the task, then restart.
- `LidGpuSaver` is the main power flow: it alone decides display mode, Windows power mode and lid mode, and publishes `lid-gpu-saver\status.json`. Other tools read that file and ask for a mode change through `lid-gpu-saver\mode.request`; they never write the work-mode flags. The old `refresh-rate` tool is retired in `archive\refresh-rate\`.
- Anything that adds/changes autostart, services, power settings or runs downloaded code: only with the user's explicit request; never work around a permission denial.
- Read downloaded source fully before running it; keep licences of any third-party code you add. The media bar is the user's own rewrite since 0.25.8 (no upstream code left). The upstream GPL licence file was removed on the user's request (2026-11-15).
- After editing a tool: restart its background process and verify it runs; report honestly what was and was not tested.
- Retired experiments go to `archive\`; findings and bugs go to `docs\known-issues.md`.
- Reply to the user in Vietnamese. Use they/them for people with unknown pronouns.

## Versioning (mandatory)
- Each tool has its own semver `X.Y.Z` in a `VERSION` file in its folder, and an entry in `CHANGELOG.md` here.
- Bump on every change: patch = bug fix, minor = new feature/setting, major = breaking change or behaviour/layout rewrite.
- Before overwriting a tool's main file, copy the old one to `versions\<tool>\vX.Y.Z\` in this workspace (never delete old versions automatically).
- Write the CHANGELOG entry (date, tool, version, what changed) in the same step as the change.


