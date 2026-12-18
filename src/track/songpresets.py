"""Visual assets used by each song-track preset, independently of its driving layout."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Preset:
    key: str
    label: str
    starfield: bool
    space_structures: bool
    garage: str | None
    marshal: str | None
    neon_city: bool


SPACE = Preset("space", "Space", starfield=True, space_structures=True,
               garage="pitlane", marshal="alien", neon_city=False)
PRESETS = {SPACE.key: SPACE}

# Installed tracks keep their own graphics when Play refreshes the CSP scripts.
_LEGACY_CITY = Preset("cyber_space", "Cyber Space", starfield=False, space_structures=False,
                      garage=None, marshal=None, neon_city=True)
PLAYBACK = {**PRESETS, _LEGACY_CITY.key: _LEGACY_CITY}


def resolve(key, *, installed=False):
    """Find graphics by key for a new build or an installed track. Pure."""
    presets = PLAYBACK if installed else PRESETS
    if not isinstance(key, str) or key not in presets:
        raise ValueError("Choose a supported music graphics preset")
    return presets[key]
