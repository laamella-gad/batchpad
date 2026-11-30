import std/[os, strutils, unittest]
import batchpad/[aseprite, ctm, ctt, image, inflate, petmate, preview, spd]

const files = currentSourcePath().parentDir / "files"

# A small reader of what we write, from aseprite's docs/ase-file-specs.md: it
# checks every size it meets, so a wrong length or count shows up here.

type
  Cel = object
    layer, kind, width, height: int
    data: string                  # inflated pixels, or tiles (4 bytes each)
  Frame = object
    duration: int
    cels: seq[Cel]
  Read = object
    width, height, colours, transparent, gridWidth, gridHeight: int
    palette: seq[array[4, int]]
    oldPalette: seq[array[3, int]]
    layers: seq[(string, int)]    # name, type
    tilesets: seq[(int, int, int, string)]  # tile width, height, count, inflated pixels
    tags: seq[(int, int, int, string)]      # from, to, direction, name
    frames: seq[Frame]

proc u8(d: string, at: int): int = ord(d[at])
proc u16(d: string, at: int): int = d.u8(at) or d.u8(at + 1) shl 8
proc u32(d: string, at: int): int = d.u16(at) or d.u16(at + 2) shl 16
proc str(d: string, at: int): string = d[at + 2 ..< at + 2 + d.u16(at)]

proc parse(d: string): Read =
  doAssert d.u32(0) == d.len
  doAssert d.u16(4) == 0xA5E0
  doAssert d.u16(12) == 8                 # indexed
  result.width = d.u16(8)
  result.height = d.u16(10)
  result.transparent = d.u8(28)
  result.colours = d.u16(32)
  doAssert d.u8(34) == 1 and d.u8(35) == 1
  result.gridWidth = d.u16(40)
  result.gridHeight = d.u16(42)
  var pos = 128
  for f in 0 ..< d.u16(6):
    let size = d.u32(pos)
    doAssert d.u16(pos + 4) == 0xF1FA
    let count = d.u32(pos + 12)
    doAssert d.u16(pos + 6) == min(count, 0xffff)
    var frame = Frame(duration: d.u16(pos + 8))
    var p = pos + 16
    for _ in 0 ..< count:
      let (csize, kind) = (d.u32(p), d.u16(p + 4))
      let c = d[p + 6 ..< p + csize]
      case kind
      of 0x0004:
        doAssert c.u16(0) == 1 and c.u8(2) == 0
        let n = if c.u8(3) == 0: 256 else: c.u8(3)
        doAssert c.len == 4 + 3 * n
        for i in 0 ..< n: result.oldPalette.add [c.u8(4 + 3 * i), c.u8(5 + 3 * i), c.u8(6 + 3 * i)]
      of 0x2019:
        doAssert c.u32(4) == 0 and c.u32(8) == c.u32(0) - 1
        doAssert c.len == 20 + 6 * c.u32(0)
        for i in 0 ..< c.u32(0):
          doAssert c.u16(20 + 6 * i) == 0
          result.palette.add [c.u8(22 + 6 * i), c.u8(23 + 6 * i), c.u8(24 + 6 * i), c.u8(25 + 6 * i)]
      of 0x2004:
        let name = c.str(16)
        let kind = c.u16(2)
        doAssert c.len == 18 + name.len + (if kind == 2: 4 else: 0)
        result.layers.add (name, kind)
      of 0x2023:
        doAssert c.u32(4) == 6
        let name = c.str(32)
        let at = 34 + name.len
        doAssert c.len == at + 4 + c.u32(at)
        let px = unzlib(c[at + 4 .. ^1])
        doAssert px.len == c.u16(12) * c.u16(14) * c.u32(8)
        result.tilesets.add (c.u16(12), c.u16(14), c.u32(8), px)
      of 0x2005:
        var cel = Cel(layer: c.u16(0), kind: c.u16(7), width: c.u16(16), height: c.u16(18))
        if cel.kind == 2:
          cel.data = unzlib(c[20 .. ^1])
          doAssert cel.data.len == cel.width * cel.height
        else:
          doAssert cel.kind == 3 and c.u16(20) == 32 and c.u32(22) == 0x1fffffff
          cel.data = unzlib(c[48 .. ^1])
          doAssert cel.data.len == 4 * cel.width * cel.height
        frame.cels.add cel
      of 0x2018:
        var q = 10
        for _ in 0 ..< c.u16(0):
          let name = c.str(q + 17)
          result.tags.add (c.u16(q), c.u16(q + 2), c.u8(q + 4), name)
          q += 19 + name.len
        doAssert q == c.len
      else: doAssert false, "chunk " & toHex(kind, 4)
      p += csize
    doAssert p == pos + size
    pos += size
    result.frames.add frame
  doAssert pos == d.len

proc pixels(c: Cel): seq[uint8] = cast[seq[uint8]](c.data)
proc tiles(c: Cel): seq[int] =
  for i in 0 ..< c.width * c.height: result.add c.data.u32(4 * i)

proc spritePicture(p: SpriteProject, n: int): seq[uint8] =
  var img = newImage(24, 21, 16)
  img.drawSprite(0, 0, p, p.sprites[n], transparent = true)
  img.pixels

proc render(r: Read): Image =
  ## The map of a CharPad file as colour numbers.
  let (tw, th, _, px) = r.tilesets[0]
  let c = r.frames[0].cels[0]
  result = newImage(r.width, r.height)
  for y in 0 ..< r.height:
    for x in 0 ..< r.width:
      let t = c.tiles[(y div th) * c.width + x div tw]
      result.pixels[y * r.width + x] = uint8(px[(t * th + y mod th) * tw + x mod tw])

suite "Aseprite":
  test "sprites: palette, layers, frames":
    let p = readSpd(files / "spd5" / "sprites.spd")
    var leftOut: seq[string]
    let r = parse(p.toAse(leftOut))
    check leftOut == @["sprite expansion (sprites are drawn at their own size)"]
    check r.width == 24 and r.height == 21 and r.gridWidth == 24 and r.gridHeight == 21
    check r.colours == 17 and r.transparent == 16
    check r.palette.len == 17 and r.oldPalette.len == 17
    for i in 0 .. 15:
      check r.palette[i] == [int(vice[i][0]), int(vice[i][1]), int(vice[i][2]), 255]
      check r.oldPalette[i] == [int(vice[i][0]), int(vice[i][1]), int(vice[i][2])]
    check r.palette[16][3] == 0
    check r.layers == @[("sprites", 0), ("overlay", 0)]
    check r.frames.len == 6 and r.tags.len == 0
    for n, f in r.frames:
      check f.duration == 100
      check f.cels[0].layer == 0 and f.cels[0].pixels == p.spritePicture(n)
    # sprite 2 has overlay: sprite 3 lies over it
    check r.frames[2].cels.len == 2
    check r.frames[2].cels[1].layer == 1 and r.frames[2].cels[1].pixels == p.spritePicture(3)
    check r.frames[0].cels.len == 1

  test "sprite animations become tags":
    let p = readSpd(files / "spd5" / "sprite_anims.spd")
    var leftOut: seq[string]
    let r = parse(p.toAse(leftOut))
    check r.layers == @[("sprites", 0)]
    check r.tags == @[(0, 5, 0, "animation 0"), (2, 4, 2, "animation 1")]
    for f in r.frames: check f.duration == 80        # timer 4 of 20 ms
    check leftOut.len == 1 and leftOut[0].startsWith("timers of animations sharing frames")
    var reversed = p
    # an unused slot (first 0, last 0) gives no tag and no duration
    reversed.spriteAnims = @[Animation(first: 0, last: 0, timer: 7),
                             Animation(first: 4, last: 1, timer: 2, attributes: 0x10)]
    leftOut = @[]
    let q = parse(reversed.toAse(leftOut, tick = 10))
    check q.tags == @[(1, 4, 3, "animation 1")]
    check q.frames[0].duration == 100 and q.frames[1].duration == 20 and leftOut.len == 0

  test "sprite tiles":
    let p = readSpd(files / "spd5" / "tiles_anims.spd")
    var leftOut: seq[string]
    let r = parse(p.toAse(leftOut, tiles = true))
    check r.width == 48 and r.height == 21 and r.frames.len == 3
    check r.tags == @[(0, 2, 0, "tile animation 0"), (1, 2, 2, "tile animation 1")]
    check r.frames[0].duration == 160
    check "sprite animations (the frames are tiles)" in leftOut
    var img = newImage(48, 21, 16)
    img.drawTile(0, 0, p, 1, transparent = true)
    check r.frames[1].cels[0].pixels == img.pixels
    check r.frames[1].cels.len == 2                  # tile 1 has overlay: tile 2
    var over = newImage(48, 21, 16)
    over.drawTile(0, 0, p, 2, transparent = true)
    check r.frames[1].cels[1].pixels == over.pixels
    leftOut = @[]
    discard p.toAse(leftOut)
    check "tiles (write them with --to aseprite-tiles)" in leftOut
    expect AseError: discard readSpd(files / "spd5" / "sprites.spd").toAse(leftOut, tiles = true)

  test "CharPad maps draw like the map preview":
    for f in ["ctm9" / "ecm_perproject_notiles.ctm", "ctm9" / "mctext_pertile.ctm",
              "ctm9" / "mcbitmap_pertile.ctm", "ctm9" / "hiresbitmap_perchar.ctm",
              "ctm9" / "mctext_perchar_big.ctm", "ctm9" / "hirestext_perchar_notiles.ctm"]:
      let p = readCtm(files / f)
      var leftOut: seq[string]
      let r = parse(p.toAse(leftOut))
      check r.layers == @[("map", 2)] and r.frames.len == 1 and r.gridWidth == 8
      check r.render.pixels == p.previewCtm("map").pixels
      check p.tileSystem == ("tiles (the map is expanded to chars)" in leftOut)

  test "tileset: tile 0 empty, then the chars in order":
    let p = readCtm(files / "ctm9" / "hirestext_perchar_notiles.ctm")
    var leftOut: seq[string]
    let r = parse(p.toAse(leftOut))
    let (tw, th, count, px) = r.tilesets[0]
    check tw == 8 and th == 8 and count == p.chars.len + 1
    check px[0 ..< 64] == repeat('\x10', 64)
    for ch in 0 ..< p.chars.len:
      var img = newImage(8, 8)
      img.drawChar(0, 0, p, ch, p.colourOf(ch, -1))
      check cast[seq[uint8]](px[(ch + 1) * 64 ..< (ch + 2) * 64]) == img.pixels
    for i, t in r.frames[0].cels[0].tiles: check t == int(p.map[i]) + 1

  test "a char in another colour gets its own tile":
    var p = readCtm(files / "ctm9" / "hirestext_perchar_notiles.ctm")
    p.cellColours = newSeq[uint8](p.map.len)
    for i, v in p.map: p.cellColours[i] = p.chars[v].colours[0]
    let other = (p.cellColours[0] + 1) and 15
    p.cellColours[0] = other                      # the first cell in another colour
    var leftOut: seq[string]
    let r = parse(p.toAse(leftOut))
    check r.render.pixels == p.previewCtm("map").pixels
    check r.tilesets[0][2] == p.chars.len + 2
    check r.frames[0].cels[0].tiles[0] == p.chars.len + 1
    # the same look twice is one tile
    p.cellColours[1] = other
    p.map[1] = p.map[0]
    check parse(p.toAse(leftOut)).tilesets[0][2] == p.chars.len + 2
    let q = parsePetmate(readFile(files / "petmate" / "screens.petmate"))
    check parse(q.toAse(leftOut)).render.pixels == q.previewCtm("map").pixels

  test "CharPad C16 uses the TED palette":
    let data = readFile(files / "ctt9" / "text-mc-tiles.ctt")
    let p = parseCtt(data.toOpenArrayByte(0, data.high))
    var leftOut: seq[string]
    let r = parse(p.toAse(leftOut, tedPalette()))
    check r.colours == 129 and r.transparent == 128
    check r.render.pixels == p.previewCtm("map").pixels

  test "refusals":
    var p = readCtm(files / "ctm9" / "mctext_pertile.ctm")
    p.mapWidth = 0
    var leftOut: seq[string]
    expect AseError: discard p.toAse(leftOut)
    var s = readSpd(files / "spd5" / "sprites.spd")
    s.sprites = @[]
    expect AseError: discard s.toAse(leftOut)

  test "the files in tests/files/aseprite are what we write":
    for (src, name, tiles) in [("spd5" / "sprites.spd", "sprites.aseprite", false),
                               ("spd5" / "tiles_anims.spd", "tiles.aseprite", true)]:
      var leftOut: seq[string]
      check readSpd(files / src).toAse(leftOut, tiles) == readFile(files / "aseprite" / name)
    var leftOut: seq[string]
    check readCtm(files / "ctm9" / "mctext_pertile.ctm").toAse(leftOut) ==
          readFile(files / "aseprite" / "map.aseprite")
