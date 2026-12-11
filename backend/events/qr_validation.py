"""Validation helpers for QR colors that must remain easy to scan."""


def _relative_luminance(color):
    channels = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [
        channel / 12.92
        if channel <= 0.04045
        else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    ]
    return sum(weight * channel for weight, channel in zip((0.2126, 0.7152, 0.0722), linear))


def qr_color_contrast(foreground, background):
    if (
        len(foreground) != 7
        or len(background) != 7
        or foreground[0] != "#"
        or background[0] != "#"
    ):
        return 0
    try:
        foreground_luminance = _relative_luminance(foreground)
        background_luminance = _relative_luminance(background)
    except ValueError:
        return 0
    lighter = max(foreground_luminance, background_luminance)
    darker = min(foreground_luminance, background_luminance)
    return (lighter + 0.05) / (darker + 0.05)


def qr_colors_are_scannable(foreground, background):
    return qr_color_contrast(foreground, background) >= 4.5
