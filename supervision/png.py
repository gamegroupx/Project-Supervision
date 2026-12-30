"""Minimal stdlib PNG pixel decoder (8-bit, non-interlaced, color types 0/2/3/4/6).

Used by the `png_palette` atom. Not a general image library.
"""

import struct
import zlib

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_PIXELS = 2_000_000


def decode_png_rgb(data):
    """Return (width, height, colors) where colors is a list of (r, g, b) tuples."""
    if not isinstance(data, (bytes, bytearray)) or data[:8] != PNG_SIGNATURE:
        raise ValueError("PNG 签名不符（不是 PNG 文件）")
    pos = 8
    width = height = bit_depth = color_type = interlace = None
    palette = b""
    idat = bytearray()
    while pos + 8 <= len(data):
        length = int.from_bytes(data[pos : pos + 4], "big")
        ctype = data[pos + 4 : pos + 8]
        chunk = data[pos + 8 : pos + 8 + length]
        if len(chunk) < length:
            raise ValueError("PNG 数据块截断")
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(
                ">IIBBBBB", chunk[:13]
            )
        elif ctype == b"PLTE":
            palette = bytes(chunk)
        elif ctype == b"IDAT":
            idat += chunk
        elif ctype == b"IEND":
            break
        pos += 12 + length
    if width is None or height is None:
        raise ValueError("缺少 IHDR")
    if interlace != 0:
        raise ValueError("不支持隔行 PNG（interlace=1）")
    if bit_depth != 8:
        raise ValueError(f"不支持的位深：{bit_depth}（仅支持 8-bit）")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type)
    if channels is None:
        raise ValueError(f"不支持的色彩类型：{color_type}")
    if color_type == 3 and not palette:
        raise ValueError("索引色 PNG 缺少 PLTE")
    if width * height > MAX_PIXELS:
        raise ValueError(f"图像过大（{width}×{height} > {MAX_PIXELS} 像素），不参与色板检查")
    try:
        raw = zlib.decompress(bytes(idat))
    except zlib.error as e:
        raise ValueError(f"IDAT 解压失败：{e}")

    stride = width * channels
    if len(raw) < (stride + 1) * height:
        raise ValueError("像素数据长度不足")

    prev = bytearray(stride)
    pixels = bytearray()
    p = 0
    for _y in range(height):
        ftype = raw[p]
        p += 1
        line = bytearray(raw[p : p + stride])
        p += stride
        if ftype == 1:  # Sub
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 0xFF
        elif ftype == 2:  # Up
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ftype == 3:  # Average
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:  # Paeth
            for i in range(stride):
                a = line[i - channels] if i >= channels else 0
                b = prev[i]
                c = prev[i - channels] if i >= channels else 0
                pp = a + b - c
                pa, pb, pc = abs(pp - a), abs(pp - b), abs(pp - c)
                if pa <= pb and pa <= pc:
                    pr = a
                elif pb <= pc:
                    pr = b
                else:
                    pr = c
                line[i] = (line[i] + pr) & 0xFF
        elif ftype != 0:
            raise ValueError(f"未知过滤器类型：{ftype}")
        pixels += line
        prev = line

    colors = []
    if color_type == 2:
        for i in range(0, len(pixels), 3):
            colors.append((pixels[i], pixels[i + 1], pixels[i + 2]))
    elif color_type == 6:
        for i in range(0, len(pixels), 4):
            colors.append((pixels[i], pixels[i + 1], pixels[i + 2]))
    elif color_type == 0:
        colors.extend((v, v, v) for v in pixels)
    elif color_type == 4:
        for i in range(0, len(pixels), 2):
            v = pixels[i]
            colors.append((v, v, v))
    elif color_type == 3:
        for idx in pixels:
            off = idx * 3
            if off + 3 > len(palette):
                raise ValueError("调色板索引越界")
            colors.append((palette[off], palette[off + 1], palette[off + 2]))
    return width, height, colors


def to_hex(rgb):
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def parse_hex(value):
    s = value.strip().lower()
    if s.startswith("#"):
        s = s[1:]
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        raise ValueError(f"非法颜色值：{value!r}（需要 #rrggbb）")
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        raise ValueError(f"非法颜色值：{value!r}（需要 #rrggbb）") from None
