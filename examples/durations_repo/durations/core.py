"""Convert between seconds and short strings like '1h30m'."""
import re

UNITS = [("d", 86400), ("h", 3600), ("m", 60), ("s", 1)]


def format_duration(seconds):
    """5400 -> '1h30m'. Units that are zero are left out."""
    if seconds == 0:
        return "0s"
    parts = []
    for name, size in UNITS:
        if seconds > size:
            count, seconds = divmod(seconds, size)
            parts.append(f"{count}{name}")
    return "".join(parts)


def parse_duration(text):
    """'1h30m' -> 5400."""
    sizes = dict(UNITS)
    return sum(int(count) * sizes[name] for count, name in re.findall(r"(\d+)([dhms])", text))
