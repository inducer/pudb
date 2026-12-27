from .agr_256 import palette_dict as agr256
from .classic import palette_dict as classic
from .dark_vim import palette_dict as darkvim
from .gray_light_256 import palette_dict as graylight256
from .midnight import palette_dict as midnight
from .mono import palette_dict as mono
from .monokai import palette_dict as monokai
from .monokai_256 import palette_dict as monokai256
from .nord_dark_256 import palette_dict as norddark256
from .solarized import palette_dict as solarized
from .vim import palette_dict as vim


def _light_theme(palette: dict[str, tuple[str, str]]):
    # Not all terminals support bright backgrounds. Use a basic background
    # for 16 colors and an indexed one for high color. White from the color
    # cube stays white even when terminal color 15 is mapped to black.
    backgrounds = {
        "white": ("light gray", "h231"),
        "light cyan": ("light gray", "h14"),
        "light blue": ("dark blue", "h12"),
        "yellow": ("brown", "h11"),
    }
    result: dict[str, tuple[str | None, ...]] = {}
    for name, (fg, bg) in palette.items():
        if bg in backgrounds:
            basic, high = backgrounds[bg]
            result[name] = (fg, basic, None, None, high)
        else:
            result[name] = (fg, bg)
    return result


THEMES = {
    "classic": classic,
    "vim": _light_theme(vim),
    "dark vim": darkvim,
    "midnight": midnight,
    "monokai": monokai,
    "solarized": _light_theme(solarized),
    "mono": mono,
    "agr-256": agr256,
    "gray-light-256": graylight256,
    "monokai-256": monokai256,
    "nord-dark-256": norddark256,
}
