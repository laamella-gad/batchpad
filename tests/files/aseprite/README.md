# Aseprite test files

Written by batchpad's `convert` (#91, #92); `pasthon/tests/AseTest.pst` checks that the
writer still makes exactly these bytes, and reads them back with its own small
reader. Opened and checked in Aseprite 1.3.18 (#94).

| File | Made from | Holds |
| --- | --- | --- |
| `sprites.aseprite` | `spd5/sprites.spd` | 24 x 21, 6 frames (one per sprite), layers `sprites` and `overlay` (sprite 3 over sprite 2 in frame 2), no tags |
| `tiles.aseprite` | `spd5/tiles_anims.spd`, `--to aseprite-tiles` | 48 x 21, 3 frames (one per tile), overlay of tile 2 over tile 1, tags `tile animation 0` (frames 0-2) and `tile animation 1` (1-2, ping-pong), 160 ms frames |
| `map.aseprite` | `ctm9/mctext_pertile.ctm` | 96 x 48 tilemap layer `map` over an 8 x 8 tileset: empty tile 0, chars 0-5 as tiles 1-6, extra tiles for chars shown in other tiles' colours |
