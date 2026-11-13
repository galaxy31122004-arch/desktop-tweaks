# AGENTS.md - desktop-tweaks

Manager instructions for any AI agent working in this workspace. This workspace has its own layout; do NOT apply personal skills (structured-workspace etc.). Global rules in `D:\Personal-Skills\GLOBAL_RULES.md` (storage on D:, caches on D:, no persistent env changes) still apply.

## Scope
Personal Windows desktop tooling for this laptop. Read `README.md` first for layout and autostart map.

## Rules
- Tools live in `D:\Tools\desktop-tweaks\refresh-rate\` and `D:\Tools\desktop-tweaks\media-controller\`; if you move them, update the Startup shortcuts and the .vbs launchers, then restart.
- Anything that adds/changes autostart, services, power settings or runs downloaded code: only with the user's explicit request; never work around a permission denial.
- Read downloaded source fully before running it; keep third-party licences (media bar is GPL-3.0 derived).
- After editing a tool: restart its background process and verify it runs; report honestly what was and was not tested.
- Retired experiments go to `archive\`; findings and bugs go to `docs\known-issues.md`.
- Reply to the user in Vietnamese. Use they/them for people with unknown pronouns.

## Versioning (mandatory)
- Each tool has its own semver `X.Y.Z` in a `VERSION` file in its folder, and an entry in `CHANGELOG.md` here.
- Bump on every change: patch = bug fix, minor = new feature/setting, major = breaking change or behaviour/layout rewrite.
- Before overwriting a tool's main file, copy the old one to `versions\<tool>\vX.Y.Z\` in this workspace (never delete old versions automatically).
- Write the CHANGELOG entry (date, tool, version, what changed) in the same step as the change.


