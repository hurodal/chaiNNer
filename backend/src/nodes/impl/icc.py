from __future__ import annotations

import io
import struct
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from logger import logger

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_TIFF_TAG_ICC = 34675


@dataclass(frozen=True)
class IccProfileData:
    """
    A raw ICC color profile as found in an image file.
    An empty `data` means that the image had no embedded profile.
    """

    data: bytes = b""

    @property
    def size(self) -> int:
        return len(self.data)

    @property
    def color_space(self) -> str:
        """The 4 character data color space signature (e.g. 'RGB ' or 'GRAY')."""
        if len(self.data) < 20:
            return ""
        return self.data[16:20].decode("ascii", errors="replace")

    @property
    def is_srgb(self) -> bool:
        """Whether this is an sRGB profile (judged by its description)."""
        if self.size == 0:
            return False
        return "srgb" in _profile_description(self.data).lower()


@lru_cache(maxsize=16)
def _profile_description(data: bytes) -> str:
    try:
        from PIL import ImageCms

        profile = ImageCms.ImageCmsProfile(io.BytesIO(data))
        return ImageCms.getProfileDescription(profile) or ""
    except Exception as e:
        logger.debug("Could not read the ICC profile description: %s", e)
        return ""


def srgb_profile() -> IccProfileData:
    """A standard sRGB ICC profile, named "sRGB IEC61966-2.1"."""
    # imported here because icc_convert imports this module
    from .icc_convert import builtin_profile

    return builtin_profile("srgb")


def read_icc_profile(path: Path | str) -> IccProfileData:
    """
    Reads the embedded ICC profile of an image file using Pillow.
    Returns an empty profile if the file has none or if it cannot be read.
    """
    try:
        from PIL import Image

        with Image.open(path) as im:
            icc = im.info.get("icc_profile")
        if icc:
            return IccProfileData(bytes(icc))
    except Exception as e:
        logger.debug("Could not read ICC profile from %s: %s", path, e)
    return IccProfileData()


# ---------------------------------------------------------------------------
# Embedding into already encoded files.
#
# OpenCV cannot write ICC profiles, so we insert the profile into the encoded
# bytes. This does not re-encode the image, so there is no quality loss and
# every existing save option keeps working.
# ---------------------------------------------------------------------------


def embed_icc_jpeg(data: bytes, icc: bytes) -> bytes:
    if data[:2] != b"\xff\xd8":
        raise ValueError("Not a JPEG file")

    # insert after the JFIF APP0 segment, if there is one
    pos = 2
    if data[2:4] == b"\xff\xe0":
        (seg_len,) = struct.unpack(">H", data[4:6])
        pos = 4 + seg_len

    max_chunk = 65519  # 65535 - 16
    chunks = [icc[i : i + max_chunk] for i in range(0, len(icc), max_chunk)]
    if len(chunks) > 255:
        raise ValueError("ICC profile is too large for JPEG")

    segments = b"".join(
        b"\xff\xe2"
        # length field (2) + "ICC_PROFILE\0" (12) + sequence/total (2) + data
        + struct.pack(">H", len(chunk) + 16)
        + b"ICC_PROFILE\x00"
        + bytes([i + 1, len(chunks)])
        + chunk
        for i, chunk in enumerate(chunks)
    )
    return data[:pos] + segments + data[pos:]


def embed_icc_png(data: bytes, icc: bytes) -> bytes:
    if data[:8] != _PNG_SIGNATURE:
        raise ValueError("Not a PNG file")

    # the iCCP chunk has to come before PLTE and IDAT, so put it after IHDR
    (ihdr_len,) = struct.unpack(">I", data[8:12])
    end_of_ihdr = 8 + 12 + ihdr_len

    payload = b"ICC Profile\x00\x00" + zlib.compress(icc)
    chunk = (
        struct.pack(">I", len(payload))
        + b"iCCP"
        + payload
        + struct.pack(">I", zlib.crc32(b"iCCP" + payload) & 0xFFFFFFFF)
    )
    return data[:end_of_ihdr] + chunk + data[end_of_ihdr:]


def embed_icc_tiff(data: bytes, icc: bytes) -> bytes:
    if data[:2] == b"II":
        e = "<"
    elif data[:2] == b"MM":
        e = ">"
    else:
        raise ValueError("Not a TIFF file")
    (magic,) = struct.unpack(e + "H", data[2:4])
    if magic != 42:
        raise ValueError("BigTIFF files are not supported")

    (ifd_offset,) = struct.unpack(e + "I", data[4:8])
    (count,) = struct.unpack(e + "H", data[ifd_offset : ifd_offset + 2])
    entries_start = ifd_offset + 2
    entries_end = entries_start + 12 * count
    entries = [data[i : i + 12] for i in range(entries_start, entries_end, 12)]
    next_ifd = data[entries_end : entries_end + 4]

    # drop an existing ICC entry, if any
    entries = [x for x in entries if struct.unpack(e + "H", x[:2])[0] != _TIFF_TAG_ICC]

    out = bytearray(data)
    if len(out) % 2:
        out.append(0)
    icc_offset = len(out)
    out += icc
    if len(out) % 2:
        out.append(0)

    entries.append(struct.pack(e + "HHII", _TIFF_TAG_ICC, 7, len(icc), icc_offset))
    # TIFF requires the entries to be sorted by tag
    entries.sort(key=lambda x: struct.unpack(e + "H", x[:2])[0])

    new_ifd_offset = len(out)
    out += struct.pack(e + "H", len(entries)) + b"".join(entries) + next_ifd
    out[4:8] = struct.pack(e + "I", new_ifd_offset)
    return bytes(out)


def embed_icc_webp(
    data: bytes, icc: bytes, width: int, height: int, has_alpha: bool
) -> bytes:
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise ValueError("Not a WebP file")

    chunks: list[tuple[bytes, bytes]] = []
    pos = 12
    while pos + 8 <= len(data):
        fourcc = data[pos : pos + 4]
        (size,) = struct.unpack("<I", data[pos + 4 : pos + 8])
        chunks.append((fourcc, data[pos + 8 : pos + 8 + size]))
        pos += 8 + size + (size & 1)

    chunks = [c for c in chunks if c[0] != b"ICCP"]
    if not chunks:
        raise ValueError("Empty WebP file")

    if chunks[0][0] == b"VP8X":
        # already an extended file, just set the ICC flag
        vp8x = bytes([chunks[0][1][0] | 0x20]) + chunks[0][1][1:]
        rest = chunks[1:]
    else:
        flags = 0x20 | (0x10 if has_alpha else 0)
        vp8x = (
            bytes([flags, 0, 0, 0])
            + (width - 1).to_bytes(3, "little")
            + (height - 1).to_bytes(3, "little")
        )
        rest = chunks

    body = b"WEBP"
    for fourcc, payload in [(b"VP8X", vp8x), (b"ICCP", icc), *rest]:
        body += fourcc + struct.pack("<I", len(payload)) + payload
        if len(payload) & 1:
            body += b"\x00"
    return b"RIFF" + struct.pack("<I", len(body)) + body


# ---------------------------------------------------------------------------
# Reading the tags of an ICC profile (used by the color conversion, which lives
# in icc_convert.py)
# ---------------------------------------------------------------------------

_Curve = Callable[[np.ndarray], np.ndarray]


def _read_tags(data: bytes) -> dict[bytes, bytes]:
    (count,) = struct.unpack(">I", data[128:132])
    tags: dict[bytes, bytes] = {}
    for i in range(count):
        sig, offset, size = struct.unpack(">4sII", data[132 + 12 * i : 144 + 12 * i])
        tags[sig] = data[offset : offset + size]
    return tags


def _read_xyz(tag: bytes) -> np.ndarray:
    if tag[:4] != b"XYZ ":
        raise ValueError("Unsupported colorant tag")
    return np.array(struct.unpack(">3i", tag[8:20]), dtype=np.float64) / 65536.0


def _read_curve(tag: bytes) -> _Curve:
    kind = tag[:4]
    if kind == b"curv":
        (n,) = struct.unpack(">I", tag[8:12])
        if n == 0:
            return lambda x: x
        if n == 1:
            gamma = struct.unpack(">H", tag[12:14])[0] / 256.0
            return lambda x: np.power(x, gamma)
        table = np.frombuffer(tag[12 : 12 + 2 * n], dtype=">u2").astype(np.float32)
        table /= 65535.0
        xs = np.linspace(0.0, 1.0, n, dtype=np.float32)
        return lambda x: np.interp(x, xs, table).astype(np.float32)

    if kind == b"para":
        (func,) = struct.unpack(">H", tag[8:10])
        counts = {0: 1, 1: 3, 2: 4, 3: 5, 4: 7}
        if func not in counts:
            raise ValueError("Unsupported parametric curve")
        n = counts[func]
        p = [v / 65536.0 for v in struct.unpack(f">{n}i", tag[12 : 12 + 4 * n])]
        g = p[0]

        def pos(v: np.ndarray) -> np.ndarray:
            return np.power(np.maximum(v, 0), g)

        if func == 0:
            return lambda x: pos(x)
        a, b = p[1], p[2]
        if func == 1:
            return lambda x: np.where(x >= -b / a, pos(a * x + b), 0)
        c = p[3]
        if func == 2:
            return lambda x: np.where(x >= -b / a, pos(a * x + b) + c, c)
        d = p[4]
        if func == 3:
            return lambda x: np.where(x >= d, pos(a * x + b), c * x)
        e, f = p[5], p[6]
        return lambda x: np.where(x >= d, pos(a * x + b) + e, c * x + f)

    raise ValueError("Unsupported tone curve")


def convert_to_srgb(img: np.ndarray, icc: IccProfileData) -> np.ndarray:
    """
    Converts a float (BGR or BGRA, 0 to 1) image from the color space of the given
    ICC profile to sRGB. The alpha channel is kept as it is.
    """
    # imported here because icc_convert imports this module
    from .icc_convert import INTENT_RELATIVE_COLORIMETRIC, convert_between_profiles

    return convert_between_profiles(
        img, icc, srgb_profile(), INTENT_RELATIVE_COLORIMETRIC, False
    )


def supports_icc_check(icc: IccProfileData, channels: int) -> bool:
    """
    Checks that the profile's color space matches the image's channels.
    An RGB profile on a grayscale image (or the reverse) would display wrongly.
    """
    space = icc.color_space
    if channels == 1:
        return space == "GRAY"
    return space == "RGB "


def embed_icc_in_file(
    path: Path,
    extension: str,
    icc: IccProfileData,
    width: int,
    height: int,
    channels: int,
) -> bool:
    """
    Embeds the ICC profile into the already written image file.
    Returns whether the profile was embedded.
    """
    if icc.size == 0:
        logger.warning("The image has no ICC profile to embed. Skipping.")
        return False
    if not supports_icc_check(icc, channels):
        logger.warning(
            "The ICC profile color space (%s) does not match the image (%s channels)."
            " Not embedding it.",
            icc.color_space.strip(),
            channels,
        )
        return False

    ext = extension.lower().lstrip(".")
    data = Path(path).read_bytes()
    if ext in ("jpg", "jpeg"):
        data = embed_icc_jpeg(data, icc.data)
    elif ext == "png":
        data = embed_icc_png(data, icc.data)
    elif ext in ("tif", "tiff"):
        data = embed_icc_tiff(data, icc.data)
    elif ext == "webp":
        data = embed_icc_webp(data, icc.data, width, height, channels == 4)
    else:
        return False

    Path(path).write_bytes(data)
    return True
