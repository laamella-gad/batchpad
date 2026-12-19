# Aseprite output

`batchpad convert x.spd x.aseprite` (or `.ase`, or `--to aseprite`) writes an
[Aseprite](https://www.aseprite.org/) file (#91, #92), so C64 graphics can be
edited, and exported to PC formats, in a PC tool. Written from Aseprite's
[file format spec](https://github.com/aseprite/aseprite/blob/main/docs/ase-file-specs.md),
in `pasthon/Aseprite.pst`. There is no reader: Aseprite files don't go back
to C64 formats. `pasthon/tests/AseTest.pst` reads the files back with its own small
reader. Checked in Aseprite 1.3.18 (#94): the files in `tests/files/aseprite/`
load with their frames, layers, tags and durations; the map's sheet is pixel
for pixel `batchpad png x.ctm map`, the sprites' sheet the `png` preview (plus
the overlay sprite); the palette is indexed with black opaque and entry 16
transparent; editing a tileset tile changes every map cell that uses it.

## Common to all

- Indexed colour (8 bits a pixel). The palette is the 16 C64 colours (VICE's,
  or a `.pal` named by `--palette`), or the 128 TED colours for a CharPad C16
  `.ctt`, plus one more entry that is the transparent index. So C64 black stays
  an opaque colour.
- Multicolour pixels are drawn two pixels wide, as the C64 shows them.
- Pixel data is zlib with stored (uncompressed) blocks; Aseprite compresses it
  when it saves the file again.
- What the file can't hold is left out with a warning (an error with `--strict`).

## Sprite projects

- Canvas 24 x 21, grid 24 x 21, one frame per sprite.
- Layer `sprites`: the sprite, its background (bits 00) transparent.
- Layer `overlay` (only when a sprite uses it): the sprite the overlay flag
  points at, over it.
- Sprite animations become tags `animation N`: first to last frame, reversed
  when last is lower, ping-pong when set. One frame animations are skipped:
  SpritePad keeps its unused animation slots as first 0, last 0. A frame lasts timer × 20 ms (frames no
  animation uses: 100 ms). When animations sharing a frame have other timers, the
  first animation's wins, with a warning.
- Left out: sprite expansion (sprites are drawn at their own size), and the
  tiles, with a note to use `--to aseprite-tiles`.

With `--to aseprite-tiles` a frame is a SpritePad tile instead (canvas and grid
the tile size, overlay the tile its overlay flag points at), tile animations
become tags `tile animation N`, and the sprite animations are left out.

## CharPad projects

- Canvas the map in pixels, grid 8 x 8, one frame.
- A tileset of 8 x 8 tiles: tile 0 empty (transparent), tile N + 1 char N in its
  own colours (the project's for per tile colouring). Without a tile system it
  has every char number up to the highest the map uses (in ECM a number past the
  set is a shape on another background).
- One tilemap layer `map`. A map with tiles is expanded to chars. A cell whose
  char shows in other colours than its tileset tile (per tile colouring, Petmate
  colours per cell, ECM backgrounds) gets an extra tile; the same look twice is
  one tile.
- Left out: tiles (the map is expanded to chars), the trigger map, char materials.
- No map: an error. `--to aseprite-tiles` and Tiled maps (a PC format already)
  are refused.

## PC formats from Aseprite

Aseprite's command line makes sheets and pictures from these files, e.g.:

```sh
aseprite -b ships.aseprite --sheet ships.png --data ships.json
aseprite -b level.aseprite --save-as level.png
```
