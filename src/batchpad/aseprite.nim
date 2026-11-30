## Aseprite files (`.aseprite`, `.ase`) made from sprite and CharPad projects, so
## C64 graphics can be edited and exported in a PC tool (#91, #92). Written from
## aseprite's docs/ase-file-specs.md; what we write is described in docs/aseprite.md.

import std/tables
import ctm, image, preview, spd

type
  AseError* = object of ValueError

  Layer = object
    name: string
    tilemap: bool              ## a tilemap layer on tileset 0

  Cel = object
    layer: int
    width, height: int         ## in pixels, or in tiles for a tilemap cel
    pixels: seq[uint8]         ## colour numbers, or nothing for a tilemap cel
    tiles: seq[uint32]         ## tileset entries of a tilemap cel

  Tag = object
    first, last: int
    direction: uint8           ## 0 forward, 1 reverse, 2 ping-pong, 3 ping-pong reverse
    name: string

  Tileset = object
    tileWidth, tileHeight: int
    pixels: seq[uint8]         ## the tiles stacked top to bottom, entry 0 (empty) first

  Ase = object
    width, height: int
    gridWidth, gridHeight: int
    palette: seq[Rgb]          ## the colour numbers; one more entry, transparent, follows
    layers: seq[Layer]
    tilesets: seq[Tileset]
    frames: seq[seq[Cel]]
    durations: seq[int]        ## per frame, in milliseconds
    tags: seq[Tag]

const
  magic = 0xA5E0
  frameMagic = 0xF1FA
  defaultDuration = 100        ## ms, for frames no animation plays
  # tilemap tile bits, as Aseprite writes them
  tileIdMask = 0x1fffffff'u32
  tileXFlip = 0x20000000'u32
  tileYFlip = 0x40000000'u32
  tileDFlip = 0x80000000'u32

proc fail(msg: string) {.noreturn.} = raise newException(AseError, msg)

# Bytes

proc u8(s: var string, v: SomeInteger) = s.add char(v and 0xff)
proc u16(s: var string, v: SomeInteger) =
  s.u8(v); s.u8(v shr 8)
proc u32(s: var string, v: SomeInteger) =
  s.u16(v and 0xffff); s.u16((v shr 16) and 0xffff)
proc zeros(s: var string, n: int) =
  for _ in 0 ..< n: s.add '\0'
proc str(s: var string, v: string) =
  s.u16(v.len); s.add v

proc chunk(kind: int, data: string): string =
  result.u32(data.len + 6)
  result.u16(kind)
  result.add data

func transparent(a: Ase): int = a.palette.len

proc paletteChunks(a: Ase): seq[string] =
  ## The new palette chunk, and the old one for older readers (Aseprite writes
  ## it too when the palette has no alpha and at most 256 colours).
  var old = ""
  old.u16(1)                   # packets
  old.u8(0)                    # skip
  old.u8(a.palette.len + 1)    # 256 is 0
  var new = ""
  new.u32(a.palette.len + 1)
  new.u32(0)
  new.u32(a.palette.len)
  new.zeros(8)
  for c in a.palette:
    for v in c: old.u8(v)
    new.u16(0)
    for v in c: new.u8(v)
    new.u8(255)
  # the transparent entry: black, fully transparent in the new chunk
  old.zeros(3)
  new.u16(0)
  new.zeros(4)
  @[chunk(0x0004, old), chunk(0x2019, new)]

proc tilesetChunk(t: Tileset, n: int): string =
  var d = ""
  d.u32(n)                     # tileset id
  d.u32(2 or 4)                # tiles in this file; tile 0 is the empty tile
  d.u32(t.pixels.len div (t.tileWidth * t.tileHeight))
  d.u16(t.tileWidth)
  d.u16(t.tileHeight)
  d.u16(1)                     # base index, as Aseprite shows tile numbers
  d.zeros(14)
  d.str("tileset " & $n)
  let z = zlibStored(cast[string](t.pixels))
  d.u32(z.len)
  d.add z
  chunk(0x2023, d)

proc layerChunk(l: Layer): string =
  var d = ""
  d.u16(1 or 2)                # visible, editable
  d.u16(if l.tilemap: 2 else: 0)
  d.u16(0)                     # child level
  d.u16(0); d.u16(0)           # ignored
  d.u16(0)                     # blend mode normal
  d.u8(255)                    # opacity
  d.zeros(3)
  d.str(l.name)
  if l.tilemap: d.u32(0)       # tileset 0
  chunk(0x2004, d)

proc celChunk(c: Cel): string =
  var d = ""
  d.u16(c.layer)
  d.u16(0); d.u16(0)           # x, y
  d.u8(255)                    # opacity
  if c.tiles.len > 0:
    d.u16(3)                   # compressed tilemap
    d.u16(0)                   # z-index
    d.zeros(5)
    d.u16(c.width); d.u16(c.height)
    d.u16(32)                  # bits per tile
    d.u32(tileIdMask); d.u32(tileXFlip); d.u32(tileYFlip); d.u32(tileDFlip)
    d.zeros(10)
    var raw = ""
    for t in c.tiles: raw.u32(t)
    d.add zlibStored(raw)
  else:
    d.u16(2)                   # compressed image
    d.u16(0)
    d.zeros(5)
    d.u16(c.width); d.u16(c.height)
    d.add zlibStored(cast[string](c.pixels))
  chunk(0x2005, d)

proc tagsChunk(tags: seq[Tag]): string =
  var d = ""
  d.u16(tags.len)
  d.zeros(8)
  for t in tags:
    d.u16(t.first); d.u16(t.last)
    d.u8(t.direction)
    d.u16(0)                   # repeat: as the player likes
    d.zeros(6)
    d.zeros(3)                 # old tag colour
    d.u8(0)
    d.str(t.name)
  chunk(0x2018, d)

proc format(a: Ase): string =
  if a.width notin 1..65535 or a.height notin 1..65535:
    fail("a picture of " & $a.width & " x " & $a.height & " pixels doesn't fit an Aseprite file")
  if a.frames.len notin 1..65535: fail("an Aseprite file holds 1 to 65535 frames, not " & $a.frames.len)
  if a.palette.len + 1 > 256: fail("an Aseprite palette of more than 256 colours")
  var body = ""
  for f, cels in a.frames:
    var chunks: seq[string]
    if f == 0:
      chunks.add a.paletteChunks
      for n, t in a.tilesets: chunks.add t.tilesetChunk(n)
      for l in a.layers: chunks.add l.layerChunk
      if a.tags.len > 0: chunks.add tagsChunk(a.tags)
    for c in cels: chunks.add c.celChunk
    var size = 16
    for c in chunks: size += c.len
    body.u32(size)
    body.u16(frameMagic)
    body.u16(min(chunks.len, 0xffff))
    body.u16(a.durations[f])
    body.zeros(2)
    body.u32(chunks.len)
    for c in chunks: body.add c
  var h = ""
  h.u32(128 + body.len)
  h.u16(magic)
  h.u16(a.frames.len)
  h.u16(a.width); h.u16(a.height)
  h.u16(8)                     # indexed
  h.u32(1)                     # layer opacity is valid
  h.u16(defaultDuration)       # old speed field
  h.u32(0); h.u32(0)
  h.u8(a.transparent)
  h.zeros(3)
  h.u16(a.palette.len + 1)
  h.u8(1); h.u8(1)             # square pixels
  h.u16(0); h.u16(0)           # grid position
  h.u16(a.gridWidth); h.u16(a.gridHeight)
  h.zeros(84)
  h & body

# Sprite projects

proc clear(img: var Image, a: Ase) =
  for p in img.pixels.mitems: p = uint8(a.transparent)

proc tagsOf(a: var Ase, anims: seq[Animation], count: int, what: string, tick: int,
            leftOut: var seq[string]) =
  ## Animations as tags, and their timers as the durations of their frames.
  ## One frame animations are skipped: SpritePad keeps its unused animation
  ## slots as first 0, last 0, and one frame doesn't animate anything.
  var timed = newSeq[bool](count)
  var clash = false
  for n, an in anims:
    let (first, last) = (int(an.first), int(an.last))
    if first == last: continue
    if max(first, last) >= count:
      leftOut.add what & " " & $n & " (it uses frame " & $max(first, last) & " of " & $count & ")"
      continue
    var dir = if last < first: 1'u8 else: 0'u8
    if an.pingPong: dir += 2
    a.tags.add Tag(first: min(first, last), last: max(first, last), direction: dir,
                   name: what & " " & $n)
    let ms = clamp(max(1, int(an.timer)) * tick, 1, 65535)
    for f in min(first, last) .. max(first, last):
      if not timed[f]:
        a.durations[f] = ms
        timed[f] = true
      elif a.durations[f] != ms:
        clash = true
  if clash:
    leftOut.add "timers of " & what & "s sharing frames (each frame has one duration in Aseprite; the first animation's counts)"

proc toAse*(p: SpriteProject, leftOut: var seq[string], tiles = false,
            palette: openArray[Rgb] = vice, tick = 20): string =
  ## One frame per sprite (with `tiles`, per tile) on a layer `sprites`, the
  ## background colour transparent, multicolour pixels two wide; a sprite or
  ## tile with overlay has what lies over it on a layer `overlay`. Animations
  ## become tags, their timers (`tick` ms each) frame durations.
  var a = Ase(palette: @palette)
  if tiles and not p.tileSystem: fail("the project has no tiles")
  let count = if tiles: p.tiles.len else: p.sprites.len
  if count == 0: fail(if tiles: "the project has no tiles" else: "the project has no sprites")
  (a.width, a.height) = if tiles: (p.tileWidth * 24, p.tileHeight * 21) else: (24, 21)
  (a.gridWidth, a.gridHeight) = (24, 21)
  a.layers = @[Layer(name: "sprites"), Layer(name: "overlay")]
  a.durations = newSeq[int](count)
  for d in a.durations.mitems: d = defaultDuration
  var usesOverlay = false
  for n in 0 ..< count:
    var img = newImage(a.width, a.height)
    img.clear(a)
    var over = img
    var cels: seq[Cel]
    if tiles:
      img.drawTile(0, 0, p, n, transparent = true)
      let o = n + int(p.tileOverlay)
      if p.tiles[n].overlay and o in 0 ..< p.tiles.len:
        over.drawTile(0, 0, p, o, transparent = true)
        usesOverlay = true
        cels.add Cel(layer: 1, width: a.width, height: a.height, pixels: over.pixels)
    else:
      img.drawSprite(0, 0, p, p.sprites[n], transparent = true)
      let o = n + int(p.spriteOverlay)
      if p.sprites[n].overlay and o in 0 ..< p.sprites.len:
        over.drawSprite(0, 0, p, p.sprites[o], transparent = true)
        usesOverlay = true
        cels.add Cel(layer: 1, width: a.width, height: a.height, pixels: over.pixels)
    cels.insert(Cel(layer: 0, width: a.width, height: a.height, pixels: img.pixels), 0)
    a.frames.add cels
  if not usesOverlay: a.layers.setLen 1
  if tiles:
    a.tagsOf(p.tileAnims, count, "tile animation", tick, leftOut)
    if p.spriteAnims.len > 0: leftOut.add "sprite animations (the frames are tiles)"
  else:
    a.tagsOf(p.spriteAnims, count, "animation", tick, leftOut)
    if p.tileSystem and p.tiles.len > 0: leftOut.add "tiles (write them with --to aseprite-tiles)"
  var expanded = false
  for s in p.sprites:
    if s.expandX or s.expandY: expanded = true
  if expanded: leftOut.add "sprite expansion (sprites are drawn at their own size)"
  a.format

# CharPad projects

proc toAse*(p: ctm.Project, leftOut: var seq[string], palette: openArray[Rgb] = vice): string =
  ## A tilemap layer `map` over the whole map, on a tileset of 8 x 8 tiles:
  ## tile 0 empty, tile n + 1 char n in the colours the colouring method gives
  ## it alone; a char that shows otherwise somewhere (per tile colours, a cell
  ## colour, an ECM background) gets an extra tile for each look. The map is
  ## expanded to chars when the project has tiles.
  if p.mapWidth == 0 or p.mapHeight == 0: fail("the project has no map")
  var a = Ase(palette: @palette, gridWidth: 8, gridHeight: 8)
  let (tw, th) = if p.tileSystem: (p.tileWidth, p.tileHeight) else: (1, 1)
  let (w, h) = (p.mapWidth * tw, p.mapHeight * th)
  (a.width, a.height) = (w * 8, h * 8)
  var count = p.chars.len
  for v in p.map:
    if not p.tileSystem: count = max(count, int(v) + 1)
  var tileset = Tileset(tileWidth: 8, tileHeight: 8)
  var looks = initTable[seq[uint8], uint32]()
  proc look(ch: int, colours: Colours): seq[uint8] =
    var img = newImage(8, 8)
    img.drawChar(0, 0, p, ch, colours)
    img.pixels
  proc add(pixels: seq[uint8]): uint32 =
    result = uint32(tileset.pixels.len div 64)
    tileset.pixels.add pixels
  var empty = newImage(8, 8)
  empty.clear(a)
  discard add(empty.pixels)
  for ch in 0 ..< count:
    let pixels = look(ch, p.colourOf(ch, -1))
    let n = add(pixels)
    if pixels notin looks: looks[pixels] = n
  var tiles = newSeq[uint32](w * h)
  for my in 0 ..< p.mapHeight:
    for mx in 0 ..< p.mapWidth:
      let v = int(p.map[my * p.mapWidth + mx])
      for i in 0 ..< tw * th:
        let (x, y) = (mx * tw + i mod tw, my * th + i div tw)
        var ch = v
        var colours = p.colourOf(v, -1)
        if p.tileSystem:
          if v >= p.tiles.len: continue          # an empty cell
          ch = int(p.tiles[v].cells[i])
          colours = p.colourOf(ch, v)
        elif p.cellColours.len == p.map.len:
          colours[0] = p.cellColours[my * p.mapWidth + mx]
        let pixels = look(ch, colours)
        var n = uint32(ch + 1)
        if ch >= count or tileset.pixels[int(n) * 64 ..< int(n) * 64 + 64] != pixels:
          n = looks.getOrDefault(pixels, 0)
          if n == 0:
            n = add(pixels)
            looks[pixels] = n
        tiles[y * w + x] = n
  a.tilesets = @[tileset]
  a.layers = @[Layer(name: "map", tilemap: true)]
  a.frames = @[@[Cel(layer: 0, width: w, height: h, tiles: tiles)]]
  a.durations = @[defaultDuration]
  if p.tileSystem: leftOut.add "tiles (the map is expanded to chars)"
  if p.triggers.len > 0: leftOut.add "the trigger map"
  var materials = false
  for c in p.chars:
    if c.material != 0: materials = true
  if materials: leftOut.add "char materials"
  a.format
