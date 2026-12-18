"""Street-lamp CSP lighting shared by generator lamps and placed library lamps."""

CONDITIONS = "[INCLUDE: common/conditions.ini]\n\n"


def config(materials, include=True, colour="1, 0.82, 0.6", *, spot=130, range_m=25, cluster_m=2,
           intensity=6, glass=20, specular=1):
    """Night illumination and emitting glass for material names; no per-lamp coordinates, so moving/deleting follows geometry. Pure."""
    if not materials:
        return ""
    names = ", ".join(materials)
    return (CONDITIONS if include else "") + f"""\
; Street lamps: one light per glass head. No shadow maps per lamp: affordable on long lit roads.
[LIGHT_SERIES_...]
DESCRIPTION = street lamps
MATERIALS = {names}
CLUSTER_THRESHOLD = {cluster_m}
OFFSET = 0, -0.1, 0
DIRECTION = 0, -1, 0
COLOR = {colour}, {intensity}
SPOT = {spot}
SPOT_SHARPNESS = 0.4
RANGE = {range_m}
RANGE_GRADIENT_OFFSET = 0.5
FADE_AT = 400
FADE_SMOOTH = 50
SPECULAR_MULT = {specular}
SHADOWS = 0
CONDITION = NIGHT_SMOOTH

[MATERIAL_ADJUSTMENT_...]
DESCRIPTION = street lamp glass
MATERIALS = {names}
KEY_0 = ksEmissive
VALUE_0 = {colour}, {glass}
VALUE_0_OFF = 0, 0, 0
CONDITION = NIGHT_SMOOTH
"""
