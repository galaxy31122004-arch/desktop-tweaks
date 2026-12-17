# Clawd in LibreSprite

`clawd.ase` is Clawd's animation. The glass bar reads this file directly (no export step) and re-reads it about a second after you save. Delete or rename the file to go back to the code-drawn Clawd (`clawd.py`).

Editor: LibreSprite 1.3 (GPL-2.0, portable) in `D:\Tools\LibreSprite\libresprite.exe`. Claude can drive it through the `libresprite` MCP server (see below).

## Rules
- Colour mode RGBA (Sprite > Color Mode > RGB). Normal blend mode. Hidden layers are skipped, so several layers (body, hammer, effects) are fine.
- Canvas 40 x 28. Proportions are the official Clawd (12 x 8 units) at 2 pixels per unit: body 16 x 12 at (8, 10), arms 4 x 4 at y 14-17, legs 2 x 4 ending at row 25, eyes 2 x 2 at (10, 12) and (20, 12). The left arm (x 4) is anchored to the card; keep drawings within y >= 2 (the row clips above that).
- Each mood is a **tag** (frame tag), named exactly as below. Frame durations come from the timeline. Tag direction forward / reverse / ping-pong is honoured.
- A tag `X_loop` plays after `X` has played once (e.g. `happy` = jump + confetti, then `happy_loop` = flag waving). Without `X_loop`, `X` loops.
- A mood with no tag uses the code-drawn Clawd, so you can redraw them one at a time. Missing `thinking` / `typing` / `searching` / `cooking` fall back to `working`.
- The bar draws one pixel as about 2.5 x 2.5 logical pixels (no smoothing). Codex sessions get the same frames with the orange body (`#D97757`) swapped for blue, so keep the body in that exact orange.

## Tags
| Tag | When |
|---|---|
| `idle` | Ready / waiting, idle after Done |
| `thinking`, `thinking_loop` | prompt sent, no tool yet (hand on chin, thought bubble) |
| `typing` | editing / writing files (laptop) |
| `searching` | reading or searching files / the web (deerstalker + magnifier) |
| `cooking` | title says Noodling or Brewing and no edit / search is running (chef, pan) |
| `working` | running commands and anything else (hammer) |
| `attention` | Needs you (permission / question): shrug + "?" |
| `happy`, `happy_loop` | Done! (about 8 s) |
| `jam` | waiting while music plays (headphones) |
| `sleepy` | idle for 5 min |
| `worried` | context 80 % or more |
| `love`, `dance`, `cool`, `wave`, `dizzy`, `party`, `jam`, `coffee`, `charged` | tap reactions (3 quick taps = dizzy, 5 = party) |

## Where the frames come from
`draw-v2.py` draws every tag pixel by pixel (crab, props, effects, durations) and rewrites `clawd.ase`. Running it with `write` replaces edits made in LibreSprite, so edit in one place.

    ..\venv\Scripts\python.exe draw-v2.py preview <folder>   # one GIF per tag + sheet.png
    ..\venv\Scripts\python.exe draw-v2.py write              # rewrite clawd.ase

## Letting Claude draw (MCP)
- Server: `libresprite-mcp` 0.1.4 (GPL-2.0, github.com/Snehil-Shah/libresprite-mcp), installed in `D:\Tools\LibreSprite\mcp-venv`, registered in Claude Code (user scope) as `libresprite`. It listens on `localhost:64823` only.
- LibreSprite side: `D:\Tools\LibreSprite\data\scripts\mcp.js`. Each time: open LibreSprite, Scripts menu > `mcp`, click **Connect** once Claude Code is running. Running another script disconnects it; run `mcp` again.
- The only tool is `run_script` (JavaScript inside LibreSprite). Some commands (e.g. Zoom with parameters) hang it; drawing pixels and opening files work.
