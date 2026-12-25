"""A probed picture, for what asks no more of it than its size."""

from ffman.media.probe import Video


def video(width: int = 320, height: int = 180) -> Video:
    """A picture of which only the size is known."""
    return Video(
        "h264",
        width,
        height,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
    )
