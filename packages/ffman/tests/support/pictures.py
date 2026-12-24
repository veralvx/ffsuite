"""Pictures made without a tool: the outcome report's too, which has no pytest."""


def turned(jpeg: bytes) -> bytes:
    """``jpeg`` with an EXIF of one entry, Orientation (0x0112): 6, its top at the right."""
    # Exif 2.32: a SHORT in a big-endian TIFF's first directory
    entry = b"\x01\x12\x00\x03\x00\x00\x00\x01\x00\x06\x00\x00"
    exif = b"Exif\x00\x00MM\x00*\x00\x00\x00\x08\x00\x01" + entry + bytes(4)
    return jpeg[:2] + b"\xff\xe1" + (len(exif) + 2).to_bytes(2, "big") + exif + jpeg[2:]
