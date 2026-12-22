"""24x24 handcrafted pixel tree SVG renderer for Budingu Valley Forest (谷林).

Zero external image dependencies: generates crisp 24x24 pixel-art SVGs
matching the site's seasonal maple logo resolution across
5 public tree species (枫树 / 松树 / 苹果树 / 仙人掌 / 棕榈树) and
3 mystic fantasy tree species (星辉树 / 荧光树 / 水晶树) across
6 lifecycle stages (播种 · 启动 -> 枯木 · 归档).
"""

from __future__ import annotations

# Shared earth, sand, seed, grass & withered palettes
SOIL_LIGHT = "#b5865e"
SOIL_MID = "#8c6140"
SOIL_DARK = "#5e3d26"
GRASS_LIGHT = "#84bd55"
GRASS_MID = "#5d963b"
GRASS_DARK = "#3d6b28"
AUTUMN_GRASS_LIGHT = "#c79e4e"
AUTUMN_GRASS_DARK = "#916d30"
SAND_LIGHT = "#f2d89b"
SAND_MID = "#d6b269"
SAND_DARK = "#a6803f"
MYSTIC_SOIL_LIGHT = "#766996"
MYSTIC_SOIL_MID = "#514570"
MYSTIC_SOIL_DARK = "#332a4d"
GLOW_MOSS_LIGHT = "#54c9b8"
GLOW_MOSS_MID = "#287a78"
GLOW_MOSS_DARK = "#174b52"
CRYSTAL_BASE_LIGHT = "#c9e7f5"
CRYSTAL_BASE_MID = "#8bb9d4"
CRYSTAL_BASE_DARK = "#517b99"

SEED_LIGHT = "#f0d48f"
SEED_MID = "#c9964a"
SEED_DARK = "#8a5e26"
PIP_LIGHT = "#8f5f3b"
PIP_MID = "#613b21"
PIP_DARK = "#3d2211"

WITHER_HI = "#b0a196"
WITHER_MID = "#827369"
WITHER_DARK = "#594c45"
WITHER_DEEP = "#3d332e"

TREE_SPECIES = [
    {
        "id": "maple",
        "label": "枫树",
        "shape": "maple",
        "ground": "autumn",
        "leaf_hi": "#fbd266",
        "leaf_light": "#f09a32",
        "leaf_mid": "#d95b26",
        "leaf_dark": "#b83b1d",
        "leaf_deep": "#822212",
        "trunk_light": "#8f5b38",
        "trunk_mid": "#6e4428",
        "trunk_dark": "#4d2e1b",
        "fruit_hi": "#fff6bd",
        "fruit_main": "#f7c745",
        "fruit_dark": "#c9851c",
        "fallen_a": "#f09a32",
        "fallen_b": "#c94820",
    },
    {
        "id": "pine",
        "label": "松树",
        "shape": "pine",
        "ground": "grass",
        "leaf_hi": "#67c78a",
        "leaf_light": "#44a369",
        "leaf_mid": "#2b7a4b",
        "leaf_dark": "#1b5434",
        "leaf_deep": "#113822",
        "trunk_light": "#8a5a3a",
        "trunk_mid": "#694127",
        "trunk_dark": "#472918",
        "fruit_hi": "#f7d47c",
        "fruit_main": "#cf8634",
        "fruit_dark": "#8c5019",
        "fallen_a": "#447356",
        "fallen_b": "#2d523c",
    },
    {
        "id": "apple",
        "label": "苹果树",
        "shape": "apple",
        "ground": "grass",
        "leaf_hi": "#9be065",
        "leaf_light": "#6ec248",
        "leaf_mid": "#499634",
        "leaf_dark": "#2e6b23",
        "leaf_deep": "#1d4717",
        "trunk_light": "#91613e",
        "trunk_mid": "#6e4529",
        "trunk_dark": "#4a2c19",
        "fruit_hi": "#ff9e9e",
        "fruit_main": "#e62e2e",
        "fruit_dark": "#9e1616",
        "blossom_hi": "#ffffff",
        "blossom_mid": "#f7b5c6",
        "fallen_a": "#c75b4c",
        "fallen_b": "#739954",
    },
    {
        "id": "cactus",
        "label": "仙人掌",
        "shape": "cactus",
        "ground": "sand",
        "leaf_hi": "#8cd973",
        "leaf_light": "#62b550",
        "leaf_mid": "#3d8f3b",
        "leaf_dark": "#25662c",
        "leaf_deep": "#17451e",
        "spine": "#f5efc4",
        "trunk_light": "#8cd973",
        "trunk_mid": "#3d8f3b",
        "trunk_dark": "#25662c",
        "fruit_hi": "#ffc4d6",
        "fruit_main": "#ed4270",
        "fruit_dark": "#a81e46",
        "fallen_a": "#cf788b",
        "fallen_b": "#7c946e",
    },
    {
        "id": "palm",
        "label": "棕榈树",
        "shape": "palm",
        "ground": "sand",
        "leaf_hi": "#94de62",
        "leaf_light": "#63b848",
        "leaf_mid": "#3d8c37",
        "leaf_dark": "#256125",
        "leaf_deep": "#174219",
        "trunk_light": "#d1a162",
        "trunk_mid": "#a6743d",
        "trunk_dark": "#704a22",
        "fruit_hi": "#c99557",
        "fruit_main": "#855228",
        "fruit_dark": "#522f13",
        "fallen_a": "#bfa158",
        "fallen_b": "#8f7539",
    },
    # --- Mystic / Fantasy Trees (保密模式神秘树) ---
    {
        "id": "starlight",
        "label": "星辉树",
        "shape": "starlight",
        "ground": "mystic",
        "is_mystic": True,
        "leaf_hi": "#c4b5fd",
        "leaf_light": "#8b5cf6",
        "leaf_mid": "#5b3fd6",
        "leaf_dark": "#3b2396",
        "leaf_deep": "#23125c",
        "trunk_light": "#7f6ca8",
        "trunk_mid": "#56457d",
        "trunk_dark": "#352954",
        "fruit_hi": "#ffffff",
        "fruit_main": "#fde68a",
        "fruit_dark": "#f59e0b",
        "fallen_a": "#a78bfa",
        "fallen_b": "#fde68a",
    },
    {
        "id": "glow",
        "label": "荧光树",
        "shape": "glow",
        "ground": "glow",
        "is_mystic": True,
        "leaf_hi": "#a5f3fc",
        "leaf_light": "#22d3ee",
        "leaf_mid": "#0891b2",
        "leaf_dark": "#155e75",
        "leaf_deep": "#0c3a4a",
        "trunk_light": "#4d7c8a",
        "trunk_mid": "#2f5361",
        "trunk_dark": "#1c3540",
        "fruit_hi": "#ecfeff",
        "fruit_main": "#5eead4",
        "fruit_dark": "#0d9488",
        "fallen_a": "#67e8f9",
        "fallen_b": "#2dd4bf",
    },
    {
        "id": "crystal",
        "label": "水晶树",
        "shape": "crystal",
        "ground": "crystal",
        "is_mystic": True,
        "leaf_hi": "#e0f2fe",
        "leaf_light": "#7dd3fc",
        "leaf_mid": "#38bdf8",
        "leaf_dark": "#0284c7",
        "leaf_deep": "#075985",
        "trunk_light": "#94a3b8",
        "trunk_mid": "#64748b",
        "trunk_dark": "#334155",
        "fruit_hi": "#fae8ff",
        "fruit_main": "#e879f9",
        "fruit_dark": "#9333ea",
        "fallen_a": "#38bdf8",
        "fallen_b": "#d946ef",
    },
]

TREE_SPECIES_MAP = {item["id"]: item for item in TREE_SPECIES}
TREE_SPECIES_CHOICES = [(item["id"], item["label"]) for item in TREE_SPECIES]
PUBLIC_TREE_SPECIES = [item for item in TREE_SPECIES if not item.get("is_mystic")]
MYSTIC_TREE_SPECIES = [item for item in TREE_SPECIES if item.get("is_mystic")]
MYSTIC_SPECIES_IDS = frozenset(item["id"] for item in MYSTIC_TREE_SPECIES)


def is_mystic_species(species: str) -> bool:
    return species in MYSTIC_SPECIES_IDS

TREE_STAGE_SEED = "seed"
TREE_STAGE_SPROUT = "sprout"
TREE_STAGE_SAPLING = "sapling"
TREE_STAGE_GROWN = "grown"
TREE_STAGE_FRUIT = "fruit"
TREE_STAGE_WITHERED = "withered"

TREE_STAGES = [
    {"id": TREE_STAGE_SEED, "label": "播种 · 启动", "short": "播种", "desc": "刚埋下种子，启动构想"},
    {"id": TREE_STAGE_SPROUT, "label": "抽芽 · 开发中", "short": "抽芽", "desc": "正在写代码与打磨原型"},
    {"id": TREE_STAGE_SAPLING, "label": "树苗 · 内测中", "short": "树苗", "desc": "已有可用版本，小范围试用与打磨"},
    {"id": TREE_STAGE_GROWN, "label": "成树 · 上线", "short": "成树", "desc": "已公开发布上线"},
    {"id": TREE_STAGE_FRUIT, "label": "结果 · 有收获", "short": "结果", "desc": "已有真实用户、口碑或收入收获"},
    {"id": TREE_STAGE_WITHERED, "label": "枯木 · 归档", "short": "枯木", "desc": "已停更归档，留下复盘与经验"},
]

TREE_STAGE_MAP = {item["id"]: item for item in TREE_STAGES}
TREE_STAGE_CHOICES = [(item["id"], item["label"]) for item in TREE_STAGES]
LIVE_TREE_STAGE_CHOICES = [
    (item["id"], item["label"]) for item in TREE_STAGES if item["id"] != TREE_STAGE_WITHERED
]

GRID_SIZE = 24
TREE_ICON_VERSION = "v6"


def _px(grid: dict[tuple[int, int], str], x: int, y: int, color: str) -> None:
    if 0 <= x < GRID_SIZE and 0 <= y < GRID_SIZE:
        grid[(x, y)] = color


def _rect(grid: dict[tuple[int, int], str], x0: int, y0: int, w: int, h: int, color: str) -> None:
    for y in range(y0, y0 + h):
        for x in range(x0, x0 + w):
            _px(grid, x, y, color)


def _draw_soil_mound(grid: dict[tuple[int, int], str], sp: dict[str, str], wide: bool = False) -> None:
    gtype = sp.get("ground")
    if gtype == "sand":
        light, mid, dark = SAND_LIGHT, SAND_MID, SAND_DARK
    elif gtype == "mystic":
        light, mid, dark = MYSTIC_SOIL_LIGHT, MYSTIC_SOIL_MID, MYSTIC_SOIL_DARK
    elif gtype == "glow":
        light, mid, dark = GLOW_MOSS_LIGHT, GLOW_MOSS_MID, GLOW_MOSS_DARK
    elif gtype == "crystal":
        light, mid, dark = CRYSTAL_BASE_LIGHT, CRYSTAL_BASE_MID, CRYSTAL_BASE_DARK
    else:
        light, mid, dark = SOIL_LIGHT, SOIL_MID, SOIL_DARK
    if wide:
        _rect(grid, 5, 21, 14, 1, dark)
        _rect(grid, 6, 20, 12, 1, mid)
        _rect(grid, 7, 19, 10, 1, light)
        _px(grid, 9, 20, dark)
        _px(grid, 14, 20, dark)
    else:
        _rect(grid, 6, 21, 12, 1, dark)
        _rect(grid, 7, 20, 10, 1, mid)
        _rect(grid, 8, 19, 8, 1, light)
        _px(grid, 10, 20, dark)
        _px(grid, 14, 20, dark)


def _draw_mature_ground(grid: dict[tuple[int, int], str], sp: dict[str, str]) -> None:
    gtype = sp.get("ground")
    if gtype == "sand":
        _rect(grid, 4, 21, 16, 1, SAND_MID)
        _rect(grid, 6, 22, 12, 1, SAND_DARK)
        _rect(grid, 6, 20, 12, 1, SAND_LIGHT)
    elif gtype == "autumn":
        _rect(grid, 5, 21, 14, 1, AUTUMN_GRASS_LIGHT)
        _rect(grid, 7, 22, 10, 1, AUTUMN_GRASS_DARK)
    elif gtype == "mystic":
        _rect(grid, 5, 21, 14, 1, MYSTIC_SOIL_MID)
        _rect(grid, 7, 22, 10, 1, MYSTIC_SOIL_DARK)
        _px(grid, 6, 20, sp["fallen_a"])
        _px(grid, 17, 20, sp["fallen_b"])
    elif gtype == "glow":
        _rect(grid, 5, 21, 14, 1, GLOW_MOSS_MID)
        _rect(grid, 7, 22, 10, 1, GLOW_MOSS_DARK)
        _px(grid, 6, 20, GLOW_MOSS_LIGHT)
        _px(grid, 17, 20, GLOW_MOSS_LIGHT)
    elif gtype == "crystal":
        _rect(grid, 5, 21, 14, 1, CRYSTAL_BASE_MID)
        _rect(grid, 7, 22, 10, 1, CRYSTAL_BASE_DARK)
        _px(grid, 6, 20, CRYSTAL_BASE_LIGHT)
        _px(grid, 17, 20, CRYSTAL_BASE_LIGHT)
    else:
        _rect(grid, 5, 21, 14, 1, GRASS_MID)
        _rect(grid, 7, 22, 10, 1, GRASS_DARK)
        _px(grid, 6, 20, GRASS_LIGHT)
        _px(grid, 17, 20, GRASS_LIGHT)


def _draw_seed(grid: dict[tuple[int, int], str], sp: dict[str, str]) -> None:
    _draw_soil_mound(grid, sp, wide=True)
    shape = sp["shape"]

    if shape == "starlight":
        # Glowing violet star-orb seed resting on twilight mound + golden star glint
        _rect(grid, 10, 15, 4, 4, sp["leaf_mid"])
        _rect(grid, 11, 14, 2, 1, sp["leaf_hi"])
        _px(grid, 10, 15, sp["leaf_hi"])
        _px(grid, 11, 16, sp["fruit_main"])
        _rect(grid, 11, 18, 3, 1, sp["leaf_deep"])
        _px(grid, 13, 16, sp["leaf_dark"])
        _px(grid, 12, 12, sp["fruit_hi"])
        _px(grid, 15, 14, sp["fruit_main"])
        return

    if shape == "glow":
        # Bioluminescent cyan-teal glowing spore seed on mossy bed
        _rect(grid, 10, 15, 4, 4, sp["leaf_mid"])
        _rect(grid, 11, 14, 2, 1, sp["leaf_hi"])
        _rect(grid, 10, 15, 2, 2, sp["leaf_light"])
        _px(grid, 11, 15, sp["fruit_hi"])
        _rect(grid, 11, 18, 3, 1, sp["leaf_deep"])
        _px(grid, 8, 14, sp["leaf_hi"])
        _px(grid, 15, 13, sp["fruit_main"])
        return

    if shape == "crystal":
        # Faceted baby quartz shard sprouting from frosty crystal bed
        _px(grid, 11, 13, sp["leaf_hi"])
        _px(grid, 12, 13, sp["leaf_light"])
        _rect(grid, 10, 14, 2, 5, sp["leaf_hi"])
        _rect(grid, 12, 14, 2, 5, sp["leaf_dark"])
        _px(grid, 11, 15, sp["leaf_light"])
        _px(grid, 13, 17, sp["leaf_deep"])
        # Mini side shard
        _px(grid, 9, 16, sp["leaf_light"])
        _px(grid, 9, 17, sp["leaf_mid"])
        _px(grid, 14, 16, sp["leaf_mid"])
        _px(grid, 14, 17, sp["leaf_deep"])
        _px(grid, 12, 11, sp["fruit_hi"])
        return

    if shape == "cactus":
        # Tiny ribbed desert cactus seed bud nestled in warm sand
        _rect(grid, 10, 16, 4, 3, sp["leaf_mid"])
        _rect(grid, 11, 15, 2, 1, sp["leaf_hi"])
        _px(grid, 10, 16, sp["leaf_hi"])
        _px(grid, 11, 16, sp["leaf_light"])
        _px(grid, 13, 17, sp["leaf_dark"])
        _px(grid, 13, 18, sp["leaf_deep"])
        _px(grid, 9, 17, sp["spine"])
        _px(grid, 14, 16, sp["spine"])
        _px(grid, 11, 14, sp["spine"])
        return

    if shape == "palm":
        # Half-buried plump brown coconut in warm beach sand + green shoot tip
        _rect(grid, 9, 15, 6, 5, sp["fruit_main"])
        _rect(grid, 10, 14, 4, 1, sp["fruit_hi"])
        _rect(grid, 9, 15, 2, 2, sp["fruit_hi"])
        _rect(grid, 13, 17, 2, 3, sp["fruit_dark"])
        _rect(grid, 10, 19, 4, 1, sp["fruit_dark"])
        # Tiny tropical shoot poking out
        _px(grid, 12, 13, sp["leaf_mid"])
        _px(grid, 13, 12, sp["leaf_hi"])
        _px(grid, 14, 12, sp["leaf_light"])
        return

    if shape == "apple":
        # Cute glossy dark-brown apple pip nestled in soil + bright green first leaf speck
        _rect(grid, 10, 16, 4, 3, PIP_MID)
        _rect(grid, 11, 15, 2, 1, PIP_LIGHT)
        _px(grid, 10, 16, PIP_LIGHT)
        _px(grid, 11, 16, PIP_LIGHT)
        _rect(grid, 11, 18, 3, 1, PIP_DARK)
        _px(grid, 12, 14, sp["leaf_mid"])
        _px(grid, 13, 13, sp["leaf_hi"])
        _px(grid, 14, 13, sp["leaf_light"])
        return

    if shape == "maple":
        # Winged golden-orange maple samara seed resting on soil
        _rect(grid, 9, 16, 4, 3, SEED_MID)
        _px(grid, 9, 16, SEED_LIGHT)
        _px(grid, 10, 16, SEED_LIGHT)
        _rect(grid, 10, 18, 3, 1, SEED_DARK)
        # Maple seed wing curving up-right in autumn gold/orange
        _px(grid, 12, 15, sp["leaf_light"])
        _px(grid, 13, 14, sp["leaf_hi"])
        _px(grid, 14, 13, sp["leaf_hi"])
        _px(grid, 15, 13, sp["leaf_light"])
        _px(grid, 14, 14, sp["leaf_mid"])
        _px(grid, 13, 15, sp["leaf_mid"])
        return

    # Pine / Orange plump golden seed with species-tinted emerging bud
    _rect(grid, 9, 16, 6, 3, SEED_MID)
    _rect(grid, 10, 15, 4, 1, SEED_LIGHT)
    _rect(grid, 10, 16, 2, 1, SEED_LIGHT)
    _rect(grid, 10, 18, 5, 1, SEED_DARK)
    _px(grid, 12, 14, sp["leaf_mid"])
    _px(grid, 13, 13, sp["leaf_hi"])
    _px(grid, 14, 13, sp["leaf_light"])


def _draw_sprout(grid: dict[tuple[int, int], str], sp: dict[str, str]) -> None:
    _draw_soil_mound(grid, sp, wide=False)

    if sp["shape"] == "starlight":
        # Twin glowing indigo-violet sprout leaves + floating tiny star
        _rect(grid, 11, 14, 2, 6, sp["trunk_mid"])
        _px(grid, 11, 14, sp["trunk_light"])
        _rect(grid, 7, 12, 4, 2, sp["leaf_mid"])
        _rect(grid, 7, 11, 3, 1, sp["leaf_hi"])
        _rect(grid, 8, 14, 3, 1, sp["leaf_dark"])
        _rect(grid, 13, 12, 4, 2, sp["leaf_mid"])
        _rect(grid, 14, 11, 3, 1, sp["leaf_hi"])
        _rect(grid, 13, 14, 3, 1, sp["leaf_dark"])
        _px(grid, 11, 9, sp["fruit_main"])
        _px(grid, 12, 9, sp["fruit_hi"])
        _px(grid, 6, 10, sp["fruit_main"])
        return

    if sp["shape"] == "glow":
        # Luminous arching bioluminescent tendrils + hovering firefly dots
        _rect(grid, 11, 14, 2, 6, sp["trunk_mid"])
        _px(grid, 11, 14, sp["leaf_hi"])
        _rect(grid, 7, 12, 4, 2, sp["leaf_light"])
        _rect(grid, 7, 11, 3, 1, sp["leaf_hi"])
        _rect(grid, 8, 14, 3, 1, sp["leaf_dark"])
        _rect(grid, 13, 12, 4, 2, sp["leaf_light"])
        _rect(grid, 14, 11, 3, 1, sp["leaf_hi"])
        _rect(grid, 13, 14, 3, 1, sp["leaf_dark"])
        _px(grid, 9, 9, sp["fruit_hi"])
        _px(grid, 16, 10, sp["fruit_main"])
        _px(grid, 12, 10, sp["leaf_hi"])
        return

    if sp["shape"] == "crystal":
        # Twin faceted crystal prism shoots emerging at crisp angles
        _px(grid, 11, 10, sp["leaf_hi"])
        _rect(grid, 10, 11, 2, 8, sp["leaf_hi"])
        _rect(grid, 12, 11, 2, 8, sp["leaf_dark"])
        _rect(grid, 11, 12, 1, 7, sp["leaf_light"])
        _px(grid, 13, 16, sp["leaf_deep"])
        # Left angled crystal prism
        _px(grid, 7, 13, sp["leaf_hi"])
        _rect(grid, 7, 14, 2, 4, sp["leaf_light"])
        _px(grid, 8, 15, sp["leaf_mid"])
        _px(grid, 9, 16, sp["leaf_dark"])
        # Right angled crystal prism
        _px(grid, 15, 13, sp["leaf_light"])
        _rect(grid, 14, 14, 2, 4, sp["leaf_dark"])
        _px(grid, 14, 14, sp["leaf_mid"])
        _px(grid, 15, 17, sp["leaf_deep"])
        _px(grid, 11, 8, sp["fruit_hi"])
        return

    if sp["shape"] == "cactus":
        # Cute plump round ribbed baby barrel cactus sitting on desert sand
        _rect(grid, 10, 13, 4, 1, sp["leaf_hi"])
        _rect(grid, 9, 14, 6, 5, sp["leaf_mid"])
        _rect(grid, 10, 19, 4, 1, sp["leaf_dark"])
        # Vertical ribs
        _rect(grid, 9, 14, 1, 4, sp["leaf_hi"])
        _rect(grid, 10, 14, 1, 5, sp["leaf_light"])
        _rect(grid, 12, 14, 1, 5, sp["leaf_dark"])
        _rect(grid, 14, 14, 1, 4, sp["leaf_deep"])
        # Tiny pale spines
        _px(grid, 8, 15, sp["spine"])
        _px(grid, 8, 17, sp["spine"])
        _px(grid, 15, 15, sp["spine"])
        _px(grid, 15, 17, sp["spine"])
        _px(grid, 11, 12, sp["spine"])
        return

    if sp["shape"] == "palm":
        # V-shaped tropical palm shoot emerging from sandy mound
        _rect(grid, 11, 16, 2, 4, sp["trunk_mid"])
        _px(grid, 11, 16, sp["trunk_light"])
        _px(grid, 12, 18, sp["trunk_dark"])
        # Left arching blade
        for x, y, c in [
            (10, 15, "leaf_mid"), (9, 14, "leaf_light"), (8, 13, "leaf_hi"),
            (7, 13, "leaf_hi"), (6, 14, "leaf_light"), (5, 15, "leaf_mid"),
            (8, 14, "leaf_mid"), (9, 15, "leaf_dark"),
        ]:
            _px(grid, x, y, sp[c])
        # Right arching blade
        for x, y, c in [
            (13, 15, "leaf_dark"), (14, 14, "leaf_mid"), (15, 13, "leaf_light"),
            (16, 13, "leaf_hi"), (17, 14, "leaf_mid"), (18, 15, "leaf_dark"),
            (15, 14, "leaf_dark"),
        ]:
            _px(grid, x, y, sp[c])
        return

    # Tender stem
    _rect(grid, 11, 14, 2, 6, GRASS_DARK)
    _px(grid, 11, 14, GRASS_LIGHT)
    _px(grid, 11, 15, GRASS_LIGHT)
    _px(grid, 11, 16, GRASS_MID)

    # Left curling sprout leaf
    _rect(grid, 7, 12, 4, 2, sp["leaf_mid"])
    _rect(grid, 7, 11, 3, 1, sp["leaf_hi"])
    _px(grid, 6, 12, sp["leaf_light"])
    _px(grid, 8, 12, sp["leaf_light"])
    _rect(grid, 8, 14, 3, 1, sp["leaf_dark"])

    # Right curling sprout leaf
    _rect(grid, 13, 12, 4, 2, sp["leaf_mid"])
    _rect(grid, 14, 11, 3, 1, sp["leaf_hi"])
    _px(grid, 17, 12, sp["leaf_light"])
    _rect(grid, 13, 14, 3, 1, sp["leaf_dark"])


def _draw_sapling(grid: dict[tuple[int, int], str], sp: dict[str, str]) -> None:
    _draw_soil_mound(grid, sp, wide=False)
    shape = sp["shape"]

    if shape == "starlight":
        # Young twilight-violet starlight sapling with gentle star sparkles
        _rect(grid, 11, 13, 2, 7, sp["trunk_mid"])
        _px(grid, 11, 13, sp["trunk_light"])
        _px(grid, 11, 15, sp["trunk_light"])
        _rect(grid, 12, 15, 1, 5, sp["trunk_dark"])
        for x0, w, y in [
            (10, 4, 6), (8, 8, 7), (7, 10, 8), (6, 12, 9),
            (7, 10, 10), (8, 8, 11), (9, 6, 12),
        ]:
            _rect(grid, x0, y, w, 1, sp["leaf_mid"])
        _rect(grid, 10, 6, 3, 1, sp["leaf_hi"])
        _rect(grid, 8, 7, 5, 1, sp["leaf_light"])
        _rect(grid, 7, 8, 4, 2, sp["leaf_light"])
        _rect(grid, 13, 9, 5, 2, sp["leaf_dark"])
        _rect(grid, 9, 12, 6, 1, sp["leaf_deep"])
        _px(grid, 9, 8, sp["fruit_hi"])
        _px(grid, 14, 9, sp["fruit_main"])
        _px(grid, 11, 10, sp["fruit_main"])
        _px(grid, 6, 6, sp["fruit_hi"])
        _px(grid, 17, 13, sp["fruit_main"])
        return

    if shape == "glow":
        # Young glowing lantern-weeping willow sapling with hanging cyan wisps
        _rect(grid, 11, 13, 2, 7, sp["trunk_mid"])
        _px(grid, 11, 13, sp["trunk_light"])
        _rect(grid, 12, 15, 1, 5, sp["trunk_dark"])
        for x0, w, y in [
            (9, 6, 6), (7, 10, 7), (6, 12, 8), (6, 12, 9),
            (7, 10, 10), (8, 8, 11),
        ]:
            _rect(grid, x0, y, w, 1, sp["leaf_mid"])
        _rect(grid, 9, 6, 4, 1, sp["leaf_hi"])
        _rect(grid, 7, 7, 5, 2, sp["leaf_light"])
        _rect(grid, 13, 8, 5, 2, sp["leaf_dark"])
        _px(grid, 6, 10, sp["leaf_light"])
        _px(grid, 6, 11, sp["fruit_hi"])
        _px(grid, 17, 10, sp["leaf_light"])
        _px(grid, 17, 11, sp["fruit_main"])
        _px(grid, 9, 12, sp["fruit_hi"])
        _px(grid, 14, 12, sp["fruit_main"])
        return

    if shape == "crystal":
        # Multi-faceted crystalline sapling spire with twin crystalline branches
        _rect(grid, 11, 14, 2, 6, sp["trunk_mid"])
        _px(grid, 11, 14, sp["trunk_light"])
        _rect(grid, 12, 15, 1, 5, sp["trunk_dark"])
        _px(grid, 11, 4, sp["leaf_hi"])
        _px(grid, 12, 4, sp["leaf_light"])
        _rect(grid, 10, 5, 2, 9, sp["leaf_hi"])
        _rect(grid, 12, 5, 2, 9, sp["leaf_dark"])
        _rect(grid, 11, 6, 1, 7, sp["leaf_light"])
        _px(grid, 7, 8, sp["leaf_hi"])
        _rect(grid, 7, 9, 2, 4, sp["leaf_light"])
        _rect(grid, 9, 9, 1, 4, sp["leaf_mid"])
        _px(grid, 8, 13, sp["leaf_dark"])
        _px(grid, 15, 8, sp["leaf_light"])
        _rect(grid, 14, 9, 2, 4, sp["leaf_dark"])
        _px(grid, 14, 9, sp["leaf_mid"])
        _px(grid, 15, 12, sp["leaf_deep"])
        _px(grid, 6, 7, sp["fruit_hi"])
        _px(grid, 17, 7, sp["fruit_main"])
        return

    if shape == "cactus":
        # Medium ribbed cactus column with a cute single baby side arm sprouting on the left
        _rect(grid, 11, 9, 2, 1, sp["leaf_hi"])
        _rect(grid, 10, 10, 4, 10, sp["leaf_mid"])
        _rect(grid, 10, 10, 1, 10, sp["leaf_hi"])
        _rect(grid, 11, 10, 1, 10, sp["leaf_light"])
        _rect(grid, 12, 10, 1, 10, sp["leaf_dark"])
        _rect(grid, 13, 10, 1, 10, sp["leaf_deep"])
        # Cute little left baby arm
        _rect(grid, 7, 13, 2, 3, sp["leaf_mid"])
        _px(grid, 7, 12, sp["leaf_hi"])
        _px(grid, 8, 12, sp["leaf_light"])
        _rect(grid, 7, 13, 1, 3, sp["leaf_hi"])
        _rect(grid, 8, 15, 2, 2, sp["leaf_dark"])
        _px(grid, 9, 14, sp["leaf_mid"])
        # Spines
        _px(grid, 6, 13, sp["spine"])
        _px(grid, 14, 11, sp["spine"])
        _px(grid, 14, 15, sp["spine"])
        _px(grid, 9, 11, sp["spine"])
        return

    if shape == "palm":
        # Baby curved ringed palm sapling with 4 arching fronds
        for tx, ty, ring in [(10, 19, True), (10, 18, False), (11, 17, True), (11, 16, False), (12, 15, True), (12, 14, False)]:
            _px(grid, tx, ty, sp["trunk_light"] if ring else sp["trunk_mid"])
            _px(grid, tx + 1, ty, sp["trunk_mid"] if ring else sp["trunk_dark"])
        _rect(grid, 11, 12, 3, 2, sp["leaf_dark"])
        # Left frond
        for x, y, c in [(10, 12, "leaf_mid"), (9, 11, "leaf_light"), (8, 11, "leaf_hi"), (7, 12, "leaf_mid"), (6, 13, "leaf_dark")]:
            _px(grid, x, y, sp[c])
        # Upper-left frond
        for x, y, c in [(11, 11, "leaf_light"), (10, 10, "leaf_hi"), (9, 9, "leaf_hi"), (8, 10, "leaf_mid")]:
            _px(grid, x, y, sp[c])
        # Upper-right frond
        for x, y, c in [(13, 11, "leaf_light"), (14, 10, "leaf_hi"), (15, 10, "leaf_light"), (16, 11, "leaf_mid")]:
            _px(grid, x, y, sp[c])
        # Right frond
        for x, y, c in [(14, 12, "leaf_mid"), (15, 12, "leaf_light"), (16, 13, "leaf_mid"), (17, 14, "leaf_dark")]:
            _px(grid, x, y, sp[c])
        return

    # Slender young trunk
    _rect(grid, 11, 13, 2, 7, sp["trunk_mid"])
    _px(grid, 11, 13, sp["trunk_light"])
    _px(grid, 11, 14, sp["trunk_light"])
    _px(grid, 11, 15, sp["trunk_light"])
    _px(grid, 12, 15, sp["trunk_dark"])
    _px(grid, 12, 16, sp["trunk_dark"])
    _px(grid, 12, 17, sp["trunk_dark"])
    _px(grid, 12, 18, sp["trunk_dark"])
    _px(grid, 12, 19, sp["trunk_dark"])

    if shape == "pine":
        # Two-tier crisp mini pine sapling
        rows = [
            (11, 2, 5), (10, 4, 6), (9, 6, 7), (8, 8, 8),
            (10, 4, 9), (8, 8, 10), (7, 10, 11), (6, 12, 12), (8, 8, 13),
        ]
        for x0, w, y in rows:
            _rect(grid, x0, y, w, 1, sp["leaf_mid"])
            _px(grid, x0, y, sp["leaf_hi"])
            if w >= 4:
                _px(grid, x0 + 1, y, sp["leaf_light"])
            _px(grid, x0 + w - 1, y, sp["leaf_dark"])
            if y in (8, 12, 13):
                _rect(grid, x0 + w // 2, y, w - w // 2, 1, sp["leaf_dark"])
        return

    if shape == "maple":
        # Autumn gradient maple sapling + drifting leaf
        rows = [
            (10, 4, 6), (8, 8, 7), (7, 10, 8), (6, 12, 9),
            (7, 10, 10), (8, 8, 11), (9, 6, 12),
        ]
        for x0, w, y in rows:
            _rect(grid, x0, y, w, 1, sp["leaf_mid"])
        _rect(grid, 10, 6, 3, 1, sp["leaf_hi"])
        _rect(grid, 8, 7, 5, 1, sp["leaf_hi"])
        _rect(grid, 7, 8, 5, 1, sp["leaf_light"])
        _rect(grid, 13, 9, 5, 2, sp["leaf_dark"])
        _rect(grid, 10, 11, 6, 1, sp["leaf_dark"])
        _rect(grid, 9, 12, 6, 1, sp["leaf_deep"])
        _px(grid, 16, 15, sp["leaf_light"])
        _px(grid, 7, 19, sp["fallen_b"])
        return

    # Apple / Orange young rounded orchard sapling + tiny side leaf
    rows = [
        (9, 6, 6), (8, 8, 7), (7, 10, 8), (7, 10, 9),
        (7, 10, 10), (8, 8, 11), (9, 6, 12),
    ]
    for x0, w, y in rows:
        _rect(grid, x0, y, w, 1, sp["leaf_mid"])
    _rect(grid, 9, 6, 4, 1, sp["leaf_hi"])
    _rect(grid, 8, 7, 5, 1, sp["leaf_hi"])
    _rect(grid, 7, 8, 4, 2, sp["leaf_light"])
    _rect(grid, 13, 9, 4, 2, sp["leaf_dark"])
    _rect(grid, 10, 11, 6, 1, sp["leaf_dark"])
    _rect(grid, 9, 12, 6, 1, sp["leaf_deep"])
    # Side sprig on trunk
    _px(grid, 13, 15, sp["leaf_mid"])
    _px(grid, 14, 14, sp["leaf_hi"])
    _px(grid, 15, 14, sp["leaf_light"])


def _draw_maple_canopy(grid: dict[tuple[int, int], str], sp: dict[str, str], is_fruit: bool = False) -> None:
    """Signature Budingu crimson-gold autumn maple tree (pixel-for-pixel match with maple-tree-autumn.svg)."""
    # Autumn grass base matching maple-tree-autumn.svg exactly
    _rect(grid, 6, 21, 12, 1, "#b08944")
    _rect(grid, 8, 22, 8, 1, "#8c682e")

    # Sturdy trunk & flared roots
    _rect(grid, 10, 13, 1, 7, sp["trunk_light"])
    _rect(grid, 11, 13, 2, 7, sp["trunk_mid"])
    _rect(grid, 13, 13, 1, 7, sp["trunk_dark"])
    _px(grid, 11, 16, sp["trunk_light"])
    _rect(grid, 9, 19, 1, 2, sp["trunk_mid"])
    _rect(grid, 10, 20, 4, 1, sp["trunk_dark"])
    _rect(grid, 14, 19, 1, 2, sp["trunk_dark"])

    # Rich 5-tone autumn gold -> amber -> fiery orange -> crimson -> deep burgundy canopy
    _rect(grid, 9, 1, 5, 1, "#f5b841")
    _rect(grid, 7, 2, 3, 1, sp["leaf_hi"])
    _rect(grid, 10, 2, 5, 1, sp["leaf_light"])
    _rect(grid, 15, 2, 2, 1, sp["leaf_mid"])

    _rect(grid, 5, 3, 4, 1, sp["leaf_hi"])
    _rect(grid, 9, 3, 5, 1, "#f5b841")
    _rect(grid, 14, 3, 4, 1, "#e06d28")
    _px(grid, 18, 3, sp["leaf_dark"])

    _rect(grid, 4, 4, 3, 1, "#f5b841")
    _rect(grid, 7, 4, 5, 1, sp["leaf_light"])
    _rect(grid, 12, 4, 4, 1, "#e06d28")
    _rect(grid, 16, 4, 4, 1, "#c94820")

    _rect(grid, 3, 5, 4, 1, sp["leaf_hi"])
    _rect(grid, 7, 5, 4, 1, sp["leaf_light"])
    _rect(grid, 11, 5, 5, 1, sp["leaf_mid"])
    _rect(grid, 16, 5, 4, 1, sp["leaf_dark"])
    _px(grid, 20, 5, sp["leaf_deep"])

    _rect(grid, 2, 6, 3, 2, sp["leaf_light"])
    _rect(grid, 5, 6, 4, 2, "#e87a24")
    _rect(grid, 9, 6, 5, 2, sp["leaf_mid"])
    _rect(grid, 14, 6, 4, 2, "#c94820")
    _rect(grid, 18, 6, 3, 2, "#a63219")
    _rect(grid, 6, 6, 2, 1, "#f5b841")
    _rect(grid, 11, 6, 2, 1, sp["leaf_light"])

    _rect(grid, 2, 8, 4, 2, "#e06d28")
    _rect(grid, 6, 8, 5, 2, sp["leaf_mid"])
    _rect(grid, 11, 8, 5, 2, "#c94820")
    _rect(grid, 16, 8, 4, 2, "#a63219")
    _rect(grid, 20, 8, 2, 2, sp["leaf_deep"])
    _rect(grid, 4, 8, 2, 1, sp["leaf_light"])
    _rect(grid, 13, 8, 2, 1, "#e06d28")

    _rect(grid, 3, 10, 4, 2, "#c94820")
    _rect(grid, 7, 10, 5, 2, sp["leaf_dark"])
    _rect(grid, 12, 10, 5, 2, "#a63219")
    _rect(grid, 17, 10, 4, 2, sp["leaf_deep"])
    _rect(grid, 8, 10, 2, 1, sp["leaf_mid"])

    _rect(grid, 4, 12, 4, 1, sp["leaf_dark"])
    _rect(grid, 8, 12, 4, 1, "#a63219")
    _rect(grid, 12, 12, 5, 1, sp["leaf_deep"])
    _rect(grid, 17, 12, 3, 1, "#732011")

    _rect(grid, 6, 13, 3, 1, sp["leaf_deep"])
    _rect(grid, 14, 13, 4, 1, "#732011")

    # Iconic falling & fallen autumn maple leaves!
    _px(grid, 5, 20, "#e87a24")
    _px(grid, 18, 20, sp["leaf_mid"])
    _px(grid, 17, 16, sp["leaf_light"])

    if is_fruit:
        # Peak autumn harvest: luminous golden-crimson crown flecks, fluttering maple leaves & sparkles
        for fx, fy in [(6, 4), (10, 3), (15, 5), (8, 7), (13, 8), (5, 8)]:
            _px(grid, fx, fy, sp["fruit_hi"])
            _px(grid, fx + 1, fy, sp["fruit_main"])
        # Extra fluttering autumn leaves drifting down both sides of trunk
        _px(grid, 4, 15, sp["leaf_hi"])
        _px(grid, 5, 16, sp["leaf_light"])
        _px(grid, 18, 14, sp["leaf_hi"])
        _px(grid, 19, 17, sp["leaf_mid"])
        _px(grid, 7, 20, sp["leaf_light"])
        # Warm golden sparkles above crown
        _px(grid, 3, 2, sp["fruit_hi"])
        _px(grid, 20, 2, sp["fruit_hi"])
        _px(grid, 21, 5, sp["fruit_main"])


def _draw_pine_canopy(grid: dict[tuple[int, int], str], sp: dict[str, str], is_fruit: bool = False) -> None:
    """Crisp 4-tier alpine evergreen pine tree."""
    _draw_mature_ground(grid, sp)

    # Trunk & roots
    _rect(grid, 10, 15, 1, 6, sp["trunk_light"])
    _rect(grid, 11, 15, 2, 6, sp["trunk_mid"])
    _rect(grid, 13, 15, 1, 6, sp["trunk_dark"])
    _px(grid, 9, 20, sp["trunk_mid"])
    _px(grid, 14, 20, sp["trunk_dark"])

    # 4 jagged conifer tiers
    tiers = [
        # Tier 1 (apex)
        (11, 2, 1), (10, 4, 2), (9, 6, 3), (8, 8, 4),
        # Tier 2
        (9, 6, 5), (7, 10, 6), (6, 12, 7), (5, 14, 8),
        # Tier 3
        (7, 10, 9), (5, 14, 10), (4, 16, 11), (3, 18, 12),
        # Tier 4 (broad base boughs)
        (6, 12, 13), (4, 16, 14), (3, 18, 15), (2, 20, 16), (4, 16, 17),
    ]
    for x0, w, y in tiers:
        _rect(grid, x0, y, w, 1, sp["leaf_mid"])
        # Sunlit left pine needles
        _px(grid, x0, y, sp["leaf_hi"])
        if w >= 4:
            _px(grid, x0 + 1, y, sp["leaf_light"])
        if w >= 8:
            _px(grid, x0 + 2, y, sp["leaf_light"])
        # Deep right & underside shadows
        _rect(grid, x0 + w - max(2, w // 4), y, max(2, w // 4), 1, sp["leaf_dark"])
        _px(grid, x0 + w - 1, y, sp["leaf_deep"])
        if y in (4, 8, 12, 16, 17):
            _rect(grid, x0 + w // 2, y, w - w // 2, 1, sp["leaf_deep"])
            _rect(grid, x0 + 2, y, w // 2 - 2, 1, sp["leaf_dark"])

    if is_fruit:
        # Warm 2x2 golden-brown pinecones nestled along boughs + glints
        for fx, fy in [(10, 4), (7, 8), (15, 8), (6, 12), (16, 12), (8, 15), (14, 15)]:
            _px(grid, fx, fy, sp["fruit_hi"])
            _px(grid, fx + 1, fy, sp["fruit_main"])
            _px(grid, fx, fy + 1, sp["fruit_main"])
            _px(grid, fx + 1, fy + 1, sp["fruit_dark"])
        _px(grid, 4, 3, sp["fruit_hi"])
        _px(grid, 19, 4, sp["fruit_hi"])


def _draw_apple_fruit(grid: dict[tuple[int, int], str], x: int, y: int, sp: dict[str, str], big: bool = False) -> None:
    """Draw a crisp rounded pixel red apple with tiny stem and specular highlight."""
    _px(grid, x + 1, y - 1, sp["trunk_dark"])  # tiny dark apple stem
    if big:
        # Rounded 3x3 plump red apple (bottom-left/right softened for organic apple shape)
        _px(grid, x, y, sp["fruit_hi"])
        _px(grid, x + 1, y, sp["fruit_main"])
        _px(grid, x + 2, y, sp["fruit_main"])
        _px(grid, x, y + 1, sp["fruit_main"])
        _px(grid, x + 1, y + 1, sp["fruit_main"])
        _px(grid, x + 2, y + 1, sp["fruit_dark"])
        _px(grid, x + 1, y + 2, sp["fruit_dark"])
    else:
        # Neat plump 2x2 glossy red apple with stem
        _px(grid, x, y, sp["fruit_hi"])
        _px(grid, x + 1, y, sp["fruit_main"])
        _px(grid, x, y + 1, sp["fruit_main"])
        _px(grid, x + 1, y + 1, sp["fruit_dark"])


def _draw_apple_canopy(grid: dict[tuple[int, int], str], sp: dict[str, str], is_fruit: bool = False) -> None:
    """Classic natural full-crowned orchard apple tree with organic leaf layers & red apples."""
    _draw_mature_ground(grid, sp)

    # Sturdy natural orchard trunk with subtle bark light & flared roots
    _rect(grid, 10, 13, 1, 7, sp["trunk_light"])
    _rect(grid, 11, 13, 2, 7, sp["trunk_mid"])
    _rect(grid, 13, 13, 1, 7, sp["trunk_dark"])
    _px(grid, 11, 16, sp["trunk_light"])
    _rect(grid, 9, 19, 1, 2, sp["trunk_mid"])
    _rect(grid, 10, 20, 4, 1, sp["trunk_dark"])
    _rect(grid, 14, 19, 1, 2, sp["trunk_dark"])

    # Natural, harmonious, full rounded orchard canopy (high arched top, organic leafy edges)
    rows = [
        (9, 6, 1),
        (7, 10, 2),
        (5, 14, 3),
        (4, 16, 4),
        (3, 18, 5),
        (2, 20, 6),
        (2, 20, 7),
        (2, 20, 8),
        (2, 20, 9),
        (3, 18, 10),
        (3, 18, 11),
        (4, 16, 12),
        (6, 4, 13), (14, 4, 13),
    ]
    for x0, w, y in rows:
        _rect(grid, x0, y, w, 1, sp["leaf_mid"])

    # Rich sunlit leafy clusters (upper-left to mid-crown, organic dithered texture)
    _rect(grid, 9, 1, 5, 1, sp["leaf_hi"])
    _rect(grid, 7, 2, 5, 1, sp["leaf_hi"])
    _rect(grid, 12, 2, 3, 1, sp["leaf_light"])
    _rect(grid, 5, 3, 6, 1, sp["leaf_hi"])
    _rect(grid, 11, 3, 5, 1, sp["leaf_light"])
    _rect(grid, 4, 4, 4, 1, sp["leaf_hi"])
    _rect(grid, 8, 4, 6, 1, sp["leaf_light"])
    _rect(grid, 3, 5, 5, 1, sp["leaf_hi"])
    _rect(grid, 8, 5, 5, 1, sp["leaf_light"])
    _rect(grid, 2, 6, 5, 2, sp["leaf_light"])
    _rect(grid, 7, 6, 4, 1, sp["leaf_hi"])
    _rect(grid, 12, 6, 3, 1, sp["leaf_light"])
    _rect(grid, 3, 8, 4, 2, sp["leaf_light"])
    _rect(grid, 9, 8, 3, 1, sp["leaf_light"])

    # Deep layered canopy shadows on right & underside
    _px(grid, 18, 3, sp["leaf_dark"])
    _rect(grid, 17, 4, 3, 1, sp["leaf_dark"])
    _rect(grid, 17, 5, 4, 1, sp["leaf_dark"])
    _rect(grid, 18, 6, 4, 2, sp["leaf_dark"])
    _px(grid, 21, 7, sp["leaf_deep"])
    _rect(grid, 17, 8, 5, 2, sp["leaf_dark"])
    _rect(grid, 20, 8, 2, 2, sp["leaf_deep"])
    _rect(grid, 15, 10, 6, 2, sp["leaf_dark"])
    _rect(grid, 18, 10, 3, 2, sp["leaf_deep"])
    _rect(grid, 4, 11, 10, 1, sp["leaf_dark"])
    _rect(grid, 4, 12, 16, 1, sp["leaf_deep"])
    _rect(grid, 6, 13, 4, 1, sp["leaf_deep"])
    _rect(grid, 14, 13, 4, 1, sp["leaf_deep"])

    if is_fruit:
        # 6 plump glossy red apples across the lush crown + 1 fallen red apple on the grass
        for ax, ay in [(5, 5), (11, 3), (16, 5), (4, 9), (10, 8), (15, 9)]:
            _draw_apple_fruit(grid, ax, ay, sp, big=True)
        # Cute fallen red apple resting on the grass beside the trunk
        _px(grid, 16, 19, sp["fruit_hi"])
        _px(grid, 17, 19, sp["fruit_main"])
        _px(grid, 16, 20, sp["fruit_main"])
        _px(grid, 17, 20, sp["fruit_dark"])
        # Cheerful harvest sparkles
        _px(grid, 3, 2, "#fff5b8")
        _px(grid, 20, 3, "#fff5b8")
    else:
        # Grown blooming apple tree: delicate pink-white apple blossoms only (no fruit yet)
        for bx, by in [(6, 5), (12, 4), (16, 6), (8, 9), (14, 9)]:
            _px(grid, bx, by, sp["blossom_hi"])
            _px(grid, bx + 1, by, sp["blossom_mid"])


def _draw_cactus_canopy(grid: dict[tuple[int, int], str], sp: dict[str, str], is_fruit: bool = False) -> None:
    """Classic iconic desert saguaro cactus with twin curved arms & blooming desert flowers."""
    _draw_mature_ground(grid, sp)
    # Desert pebbles on sand
    _px(grid, 5, 20, SAND_DARK)
    _px(grid, 18, 20, SAND_DARK)

    # Central tall ribbed column (x=10..13, y=5..20)
    _rect(grid, 11, 4, 2, 1, sp["leaf_hi"])
    _rect(grid, 10, 5, 1, 16, sp["leaf_hi"])
    _rect(grid, 11, 5, 1, 16, sp["leaf_light"])
    _rect(grid, 12, 5, 1, 16, sp["leaf_mid"])
    _rect(grid, 13, 5, 1, 16, sp["leaf_dark"])
    _px(grid, 13, 5, sp["leaf_mid"])
    _rect(grid, 13, 18, 1, 3, sp["leaf_deep"])

    # Left curved saguaro arm (slightly lower: y=9..15, x=5..9)
    _px(grid, 6, 8, sp["leaf_hi"])
    _rect(grid, 5, 9, 1, 5, sp["leaf_hi"])
    _rect(grid, 6, 9, 1, 5, sp["leaf_light"])
    _rect(grid, 7, 9, 1, 5, sp["leaf_dark"])
    _rect(grid, 6, 14, 4, 1, sp["leaf_mid"])
    _rect(grid, 7, 15, 3, 1, sp["leaf_deep"])
    _rect(grid, 8, 13, 2, 1, sp["leaf_light"])

    # Right curved saguaro arm (slightly higher: y=7..13, x=14..18)
    _px(grid, 17, 6, sp["leaf_hi"])
    _rect(grid, 16, 7, 1, 5, sp["leaf_light"])
    _rect(grid, 17, 7, 1, 5, sp["leaf_mid"])
    _rect(grid, 18, 7, 1, 5, sp["leaf_deep"])
    _rect(grid, 14, 11, 2, 1, sp["leaf_light"])
    _rect(grid, 14, 12, 4, 1, sp["leaf_mid"])
    _rect(grid, 14, 13, 3, 1, sp["leaf_deep"])

    # Crisp subtle pale spines along ribs
    for sx, sy in [
        (9, 6), (9, 10), (9, 17),
        (14, 8), (14, 16),
        (4, 10), (4, 13),
        (19, 8), (19, 11),
    ]:
        _px(grid, sx, sy, sp["spine"])

    if is_fruit:
        # Vivid blooming desert cactus flower on top of central crown!
        _px(grid, 11, 2, sp["fruit_hi"])
        _px(grid, 12, 2, sp["fruit_main"])
        _px(grid, 10, 3, sp["fruit_hi"])
        _px(grid, 11, 3, "#ffe46b")        # bright golden flower center
        _px(grid, 12, 3, "#ffe46b")
        _px(grid, 13, 3, sp["fruit_main"])
        _px(grid, 11, 4, sp["fruit_dark"])
        _px(grid, 12, 4, sp["fruit_dark"])

        # Cute crimson-pink blossoms / prickly pear buds perched on both arms
        _px(grid, 5, 7, sp["fruit_hi"])
        _px(grid, 6, 7, sp["fruit_main"])
        _px(grid, 7, 7, sp["fruit_dark"])
        _px(grid, 6, 6, sp["fruit_hi"])

        _px(grid, 16, 5, sp["fruit_hi"])
        _px(grid, 17, 5, sp["fruit_main"])
        _px(grid, 18, 5, sp["fruit_dark"])
        _px(grid, 17, 4, sp["fruit_hi"])

        # Desert sunshine sparkles
        _px(grid, 3, 4, "#fff5b8")
        _px(grid, 20, 3, "#fff5b8")


def _draw_palm_canopy(grid: dict[tuple[int, int], str], sp: dict[str, str], is_fruit: bool = False) -> None:
    """Iconic curved ringed beach palm tree with feathery fronds & clustered coconuts."""
    _draw_mature_ground(grid, sp)

    # Sweeping curved ringed trunk from (9, 20) up to (13, 8)
    trunk_path = [
        (8, 20), (8, 19), (9, 18), (9, 17), (10, 16), (10, 15),
        (11, 14), (11, 13), (12, 12), (12, 11), (13, 10), (13, 9), (13, 8),
    ]
    for idx, (tx, ty) in enumerate(trunk_path):
        is_ring = idx % 2 == 0
        _px(grid, tx, ty, sp["trunk_light"] if is_ring else sp["trunk_mid"])
        _px(grid, tx + 1, ty, sp["trunk_mid"] if is_ring else sp["trunk_dark"])
        _px(grid, tx + 2, ty, sp["trunk_dark"])
    _px(grid, 7, 20, sp["trunk_mid"])
    _px(grid, 11, 20, sp["trunk_dark"])

    # Central frond crown hub
    _rect(grid, 12, 6, 4, 3, sp["leaf_dark"])
    _rect(grid, 13, 6, 2, 1, sp["leaf_mid"])

    # 1) Long arching far-left frond
    for x, y, c in [
        (11, 6, "leaf_light"), (10, 5, "leaf_hi"), (9, 5, "leaf_hi"), (8, 5, "leaf_hi"),
        (7, 6, "leaf_light"), (6, 6, "leaf_light"), (5, 7, "leaf_mid"), (4, 8, "leaf_mid"),
        (3, 9, "leaf_dark"), (2, 10, "leaf_deep"),
        (10, 6, "leaf_mid"), (9, 6, "leaf_mid"), (8, 6, "leaf_mid"),
        (7, 7, "leaf_dark"), (6, 7, "leaf_dark"), (5, 8, "leaf_dark"), (4, 9, "leaf_deep"),
    ]:
        _px(grid, x, y, sp[c])

    # 2) Sweeping upper-left frond
    for x, y, c in [
        (12, 5, "leaf_light"), (11, 4, "leaf_hi"), (10, 3, "leaf_hi"), (9, 2, "leaf_hi"),
        (8, 2, "leaf_light"), (7, 2, "leaf_mid"), (6, 3, "leaf_dark"),
        (11, 5, "leaf_mid"), (10, 4, "leaf_light"), (9, 3, "leaf_mid"), (8, 3, "leaf_dark"),
    ]:
        _px(grid, x, y, sp[c])

    # 3) Sunlit top-right plume frond
    for x, y, c in [
        (14, 5, "leaf_hi"), (14, 4, "leaf_hi"), (15, 3, "leaf_hi"), (16, 2, "leaf_hi"),
        (17, 2, "leaf_light"), (18, 3, "leaf_mid"),
        (15, 4, "leaf_light"), (16, 3, "leaf_mid"), (17, 3, "leaf_dark"),
    ]:
        _px(grid, x, y, sp[c])

    # 4) Wide arching right frond
    for x, y, c in [
        (16, 6, "leaf_light"), (17, 5, "leaf_hi"), (18, 5, "leaf_hi"), (19, 6, "leaf_light"),
        (20, 7, "leaf_mid"), (21, 8, "leaf_dark"), (22, 9, "leaf_deep"),
        (16, 7, "leaf_mid"), (17, 6, "leaf_mid"), (18, 6, "leaf_mid"),
        (19, 7, "leaf_dark"), (20, 8, "leaf_dark"), (21, 9, "leaf_deep"),
    ]:
        _px(grid, x, y, sp[c])

    # 5) Lower drooping right frond
    for x, y, c in [
        (16, 8, "leaf_mid"), (17, 9, "leaf_mid"), (18, 10, "leaf_dark"),
        (19, 11, "leaf_dark"), (19, 12, "leaf_deep"),
        (16, 9, "leaf_dark"), (17, 10, "leaf_deep"),
    ]:
        _px(grid, x, y, sp[c])

    # 6) Lower drooping left frond
    for x, y, c in [
        (11, 8, "leaf_mid"), (10, 9, "leaf_mid"), (9, 10, "leaf_dark"),
        (8, 11, "leaf_dark"), (7, 12, "leaf_deep"),
        (10, 10, "leaf_deep"),
    ]:
        _px(grid, x, y, sp[c])

    if is_fruit:
        # Cluster of 3 plump coconuts tucked right beneath the crown!
        for cx, cy in [(11, 8), (14, 8), (12, 10)]:
            _rect(grid, cx, cy, 2, 2, sp["fruit_main"])
            _px(grid, cx, cy, sp["fruit_hi"])
            _px(grid, cx + 1, cy + 1, sp["fruit_dark"])
        # Tropical sun glints
        _px(grid, 4, 2, "#fff5b8")
        _px(grid, 21, 3, "#fff5b8")


def _draw_starlight_canopy(grid: dict[tuple[int, int], str], sp: dict[str, str], is_fruit: bool = False) -> None:
    """Fantasy twilight-indigo Starlight Tree (星辉树) with crescent crown & twinkling stars."""
    _draw_mature_ground(grid, sp)

    # Mystical silver-violet trunk with flared roots
    _rect(grid, 10, 13, 1, 8, sp["trunk_light"])
    _rect(grid, 11, 13, 2, 8, sp["trunk_mid"])
    _rect(grid, 13, 13, 1, 8, sp["trunk_dark"])
    _px(grid, 11, 16, sp["leaf_hi"])
    _rect(grid, 9, 19, 1, 2, sp["trunk_mid"])
    _rect(grid, 10, 20, 4, 1, sp["trunk_dark"])
    _rect(grid, 14, 19, 1, 2, sp["trunk_dark"])

    # Sweeping cosmic dome canopy
    rows = [
        (10, 4, 1),
        (7, 10, 2),
        (5, 14, 3),
        (3, 18, 4),
        (2, 20, 5),
        (2, 20, 6),
        (1, 22, 7),
        (2, 20, 8),
        (2, 20, 9),
        (3, 18, 10),
        (4, 16, 11),
        (5, 14, 12),
        (7, 4, 13), (13, 4, 13),
    ]
    for x0, w, y in rows:
        _rect(grid, x0, y, w, 1, sp["leaf_mid"])

    # Ethereal lavender-violet upper highlights
    _rect(grid, 10, 1, 3, 1, sp["leaf_hi"])
    _rect(grid, 7, 2, 6, 1, sp["leaf_hi"])
    _rect(grid, 5, 3, 6, 1, sp["leaf_hi"])
    _rect(grid, 11, 3, 5, 1, sp["leaf_light"])
    _rect(grid, 3, 4, 7, 2, sp["leaf_light"])
    _rect(grid, 4, 4, 4, 1, sp["leaf_hi"])
    _rect(grid, 2, 6, 5, 2, sp["leaf_light"])
    _rect(grid, 9, 5, 5, 2, sp["leaf_light"])

    # Deep midnight-indigo underside shadows
    _rect(grid, 18, 5, 4, 3, sp["leaf_dark"])
    _rect(grid, 17, 8, 5, 2, sp["leaf_dark"])
    _rect(grid, 19, 8, 3, 2, sp["leaf_deep"])
    _rect(grid, 15, 10, 6, 2, sp["leaf_dark"])
    _rect(grid, 4, 11, 10, 1, sp["leaf_dark"])
    _rect(grid, 5, 12, 14, 1, sp["leaf_deep"])
    _rect(grid, 7, 13, 4, 1, sp["leaf_deep"])
    _rect(grid, 13, 13, 4, 1, sp["leaf_deep"])

    # Twinkling constellation stars woven into the canopy
    for sx, sy, c in [
        (6, 5, "fruit_hi"), (14, 4, "fruit_main"), (10, 7, "fruit_hi"),
        (17, 7, "fruit_main"), (5, 9, "fruit_main"), (13, 10, "fruit_hi"),
    ]:
        _px(grid, sx, sy, sp[c])

    # Floating stardust motes around trunk
    _px(grid, 4, 15, sp["leaf_hi"])
    _px(grid, 19, 14, sp["fruit_main"])

    if is_fruit:
        # Radiant 4-point pixel stars & golden star-fruits hanging in the twilight crown!
        for cx, cy in [(7, 6), (15, 5), (11, 9)]:
            _px(grid, cx, cy, sp["fruit_hi"])
            _px(grid, cx - 1, cy, sp["fruit_main"])
            _px(grid, cx + 1, cy, sp["fruit_main"])
            _px(grid, cx, cy - 1, sp["fruit_main"])
            _px(grid, cx, cy + 1, sp["fruit_dark"])
        for mx, my, c in [
            (3, 2, "fruit_hi"), (20, 2, "fruit_hi"), (2, 12, "fruit_main"),
            (21, 11, "fruit_hi"), (6, 17, "fruit_main"), (18, 17, "fruit_hi"),
        ]:
            _px(grid, mx, my, sp[c])


def _draw_glow_canopy(grid: dict[tuple[int, int], str], sp: dict[str, str], is_fruit: bool = False) -> None:
    """Bioluminescent Fantasy Glow Tree (荧光树) with weeping cyan-teal canopy & glowing orbs."""
    _draw_mature_ground(grid, sp)

    # Dark teal-slate mystic trunk with bioluminescent vein
    _rect(grid, 10, 12, 1, 9, sp["trunk_light"])
    _rect(grid, 11, 12, 2, 9, sp["trunk_mid"])
    _rect(grid, 13, 12, 1, 9, sp["trunk_dark"])
    _px(grid, 11, 14, sp["leaf_light"])
    _px(grid, 11, 16, sp["leaf_hi"])
    _px(grid, 11, 18, sp["leaf_light"])
    _rect(grid, 9, 19, 1, 2, sp["trunk_mid"])
    _rect(grid, 10, 20, 4, 1, sp["trunk_dark"])
    _rect(grid, 14, 19, 1, 2, sp["trunk_dark"])

    # Umbrella-weeping fantasy canopy silhouette
    rows = [
        (8, 8, 2),
        (5, 14, 3),
        (3, 18, 4),
        (2, 20, 5),
        (1, 22, 6),
        (1, 22, 7),
        (1, 22, 8),
        (2, 20, 9),
        (3, 18, 10),
        (4, 16, 11),
    ]
    for x0, w, y in rows:
        _rect(grid, x0, y, w, 1, sp["leaf_mid"])

    # Bioluminescent cyan-aqua glow across top & core
    _rect(grid, 8, 2, 6, 1, sp["leaf_hi"])
    _rect(grid, 5, 3, 9, 1, sp["leaf_hi"])
    _rect(grid, 3, 4, 9, 2, sp["leaf_light"])
    _rect(grid, 5, 4, 5, 1, sp["leaf_hi"])
    _rect(grid, 2, 6, 7, 2, sp["leaf_light"])
    _rect(grid, 11, 5, 4, 2, sp["leaf_light"])

    # Deep lagoon shadows on right/underside
    _rect(grid, 17, 5, 5, 3, sp["leaf_dark"])
    _rect(grid, 20, 6, 3, 2, sp["leaf_deep"])
    _rect(grid, 15, 8, 7, 2, sp["leaf_dark"])
    _rect(grid, 4, 10, 16, 1, sp["leaf_dark"])
    _rect(grid, 4, 11, 16, 1, sp["leaf_deep"])

    # Hanging glowing willow tendrils draping down from the umbrella crown!
    strands = [
        (2, 10, 4), (5, 11, 5), (8, 12, 3),
        (15, 12, 3), (18, 11, 5), (21, 10, 4),
    ]
    for sx, sy0, slen in strands:
        for i in range(slen):
            if i == slen - 1:
                _px(grid, sx, sy0 + i, sp["fruit_hi"])
            elif i == slen - 2:
                _px(grid, sx, sy0 + i, sp["leaf_light"])
            else:
                _px(grid, sx, sy0 + i, sp["leaf_mid"])

    if is_fruit:
        # Bright glowing hanging lantern-fruit orbs + dancing fireflies!
        for lx, ly in [(5, 15), (8, 14), (15, 14), (18, 15), (2, 13), (21, 13)]:
            _px(grid, lx, ly, sp["fruit_hi"])
            _px(grid, lx, ly + 1, sp["fruit_main"])
        for fx, fy in [(4, 6), (11, 5), (16, 6), (7, 8), (13, 8)]:
            _px(grid, fx, fy, sp["fruit_hi"])
        for gx, gy in [(3, 2), (20, 2), (4, 18), (19, 18), (14, 17)]:
            _px(grid, gx, gy, sp["fruit_hi"])


def _draw_crystal_canopy(grid: dict[tuple[int, int], str], sp: dict[str, str], is_fruit: bool = False) -> None:
    """Crystalline Fantasy Tree (水晶树) with silver trunk & faceted ice-prism crown."""
    _draw_mature_ground(grid, sp)

    # Metallic silver-slate crystalline trunk with sharp flared facets
    _rect(grid, 10, 13, 1, 8, sp["trunk_light"])
    _rect(grid, 11, 13, 2, 8, sp["trunk_mid"])
    _rect(grid, 13, 13, 1, 8, sp["trunk_dark"])
    _px(grid, 10, 15, sp["leaf_hi"])
    _rect(grid, 9, 19, 1, 2, sp["trunk_light"])
    _rect(grid, 10, 20, 4, 1, sp["trunk_dark"])
    _rect(grid, 14, 19, 1, 2, sp["trunk_dark"])

    # 1) Tall central diamond crystal spire (x=9..14, y=1..13)
    spire_rows = [
        (11, 2, 1), (10, 4, 2), (9, 6, 3), (9, 6, 4), (8, 8, 5),
        (8, 8, 6), (8, 8, 7), (9, 6, 8), (9, 6, 9), (9, 6, 10),
        (10, 4, 11), (10, 4, 12), (10, 4, 13),
    ]
    for x0, w, y in spire_rows:
        half = w // 2
        _rect(grid, x0, y, half, 1, sp["leaf_hi"] if y <= 5 else sp["leaf_light"])
        _rect(grid, x0 + half, y, w - half, 1, sp["leaf_mid"] if y <= 5 else sp["leaf_dark"])
        _px(grid, x0 + w - 1, y, sp["leaf_deep"] if y >= 7 else sp["leaf_dark"])
        if y <= 7:
            _px(grid, x0, y, sp["leaf_hi"])

    # 2) Left angled crystal cluster (x=2..8, y=5..12)
    left_rows = [
        (5, 2, 5), (4, 4, 6), (3, 5, 7), (2, 6, 8),
        (3, 6, 9), (4, 5, 10), (5, 5, 11), (7, 3, 12),
    ]
    for x0, w, y in left_rows:
        half = max(1, w // 2)
        _rect(grid, x0, y, half, 1, sp["leaf_hi"] if y <= 8 else sp["leaf_light"])
        _rect(grid, x0 + half, y, w - half, 1, sp["leaf_mid"] if y <= 9 else sp["leaf_dark"])
        if y >= 10:
            _px(grid, x0 + w - 1, y, sp["leaf_deep"])

    # 3) Right angled crystal cluster (x=15..21, y=5..12)
    right_rows = [
        (17, 2, 5), (16, 4, 6), (16, 5, 7), (16, 6, 8),
        (15, 6, 9), (15, 5, 10), (14, 5, 11), (14, 3, 12),
    ]
    for x0, w, y in right_rows:
        half = max(1, w // 2)
        _rect(grid, x0, y, half, 1, sp["leaf_light"])
        _rect(grid, x0 + half, y, w - half, 1, sp["leaf_dark"])
        _px(grid, x0 + w - 1, y, sp["leaf_deep"])

    # Crisp specular facet glints
    _px(grid, 11, 2, sp["leaf_hi"])
    _px(grid, 10, 5, sp["leaf_hi"])
    _px(grid, 5, 6, sp["leaf_hi"])
    _px(grid, 17, 6, sp["leaf_hi"])

    if is_fruit:
        # Iridescent amethyst-prism gems blooming at crystal tips & nodes!
        for gx, gy in [(11, 4), (4, 8), (18, 8), (8, 10), (15, 10)]:
            _px(grid, gx, gy, sp["fruit_hi"])
            _px(grid, gx + 1, gy, sp["fruit_main"])
            _px(grid, gx, gy + 1, sp["fruit_main"])
            _px(grid, gx + 1, gy + 1, sp["fruit_dark"])
        for sx, sy, c in [
            (3, 3, "leaf_hi"), (20, 3, "fruit_main"),
            (2, 13, "fruit_hi"), (21, 13, "leaf_hi"),
            (7, 19, "fruit_main"), (16, 19, "leaf_hi"),
        ]:
            _px(grid, sx, sy, sp[c])


def _draw_withered(grid: dict[tuple[int, int], str], sp: dict[str, str]) -> None:
    _draw_soil_mound(grid, sp, wide=True)

    if sp["shape"] == "crystal":
        # Cracked dormant grey quartz spire with two fallen crystal shards
        _px(grid, 11, 7, WITHER_HI)
        _rect(grid, 10, 8, 2, 12, WITHER_HI)
        _rect(grid, 12, 8, 2, 12, WITHER_DARK)
        _rect(grid, 11, 9, 1, 11, WITHER_MID)
        _px(grid, 13, 16, WITHER_DEEP)
        _rect(grid, 7, 13, 3, 2, WITHER_MID)
        _px(grid, 7, 13, WITHER_HI)
        _rect(grid, 14, 12, 3, 2, WITHER_DARK)
        _px(grid, 16, 14, WITHER_DEEP)
        _px(grid, 6, 20, sp["fallen_a"])
        _px(grid, 17, 20, sp["fallen_b"])
        return

    if sp["shape"] == "cactus":
        # Weathered dry desert cactus skeleton with drooping broken arm
        _rect(grid, 10, 8, 1, 12, WITHER_HI)
        _rect(grid, 11, 8, 1, 12, WITHER_MID)
        _rect(grid, 12, 8, 1, 12, WITHER_DARK)
        _rect(grid, 13, 9, 1, 11, WITHER_DEEP)
        _px(grid, 11, 7, WITHER_HI)
        # Broken withered left stump arm
        _rect(grid, 7, 13, 3, 2, WITHER_MID)
        _px(grid, 7, 13, WITHER_HI)
        _rect(grid, 7, 15, 3, 1, WITHER_DEEP)
        # Drooping withered right arm
        _rect(grid, 14, 11, 2, 2, WITHER_MID)
        _rect(grid, 16, 12, 2, 3, WITHER_DARK)
        _px(grid, 17, 15, WITHER_DEEP)
        # Dry fallen cactus blossom petal on sand
        _px(grid, 6, 20, sp["fallen_a"])
        _px(grid, 16, 20, sp["fallen_b"])
        return

    if sp["shape"] == "palm":
        # Weathered leaning ringed palm trunk with dry drooping fronds
        trunk_path = [
            (8, 20), (8, 19), (9, 18), (9, 17), (10, 16), (10, 15),
            (11, 14), (11, 13), (12, 12), (12, 11), (13, 10),
        ]
        for idx, (tx, ty) in enumerate(trunk_path):
            _px(grid, tx, ty, WITHER_HI if idx % 2 == 0 else WITHER_MID)
            _px(grid, tx + 1, ty, WITHER_DARK)
            _px(grid, tx + 2, ty, WITHER_DEEP)
        for x, y, c in [
            (12, 9, WITHER_HI), (11, 9, WITHER_MID), (10, 10, WITHER_MID),
            (9, 11, WITHER_DARK), (8, 12, WITHER_DEEP),
            (14, 9, WITHER_MID), (15, 10, WITHER_MID), (16, 11, WITHER_DARK),
            (17, 12, WITHER_DARK), (17, 13, WITHER_DEEP),
        ]:
            _px(grid, x, y, c)
        _px(grid, 6, 20, sp["fallen_a"])
        _px(grid, 16, 20, sp["fallen_b"])
        return

    # Dignified weathered stump & bare forked branches
    _rect(grid, 10, 12, 1, 8, WITHER_HI)
    _rect(grid, 11, 12, 2, 8, WITHER_MID)
    _rect(grid, 13, 12, 1, 8, WITHER_DARK)
    _rect(grid, 9, 19, 1, 2, WITHER_MID)
    _rect(grid, 10, 20, 4, 1, WITHER_DEEP)
    _rect(grid, 14, 19, 1, 2, WITHER_DEEP)

    # Left gnarled bare branch
    for x, y, c in [
        (9, 12, WITHER_HI), (8, 11, WITHER_HI), (7, 10, WITHER_MID),
        (6, 9, WITHER_MID), (5, 8, WITHER_DARK), (4, 8, WITHER_DEEP),
        (9, 13, WITHER_DARK), (8, 12, WITHER_DARK), (7, 11, WITHER_DEEP),
        (7, 9, WITHER_MID), (7, 8, WITHER_DARK),
    ]:
        _px(grid, x, y, c)

    # Right gnarled bare branch
    for x, y, c in [
        (14, 13, WITHER_MID), (15, 12, WITHER_HI), (16, 11, WITHER_MID),
        (17, 10, WITHER_DARK), (18, 9, WITHER_DEEP),
        (14, 14, WITHER_DEEP), (15, 13, WITHER_DARK), (16, 12, WITHER_DEEP),
        (16, 10, WITHER_MID), (16, 9, WITHER_DARK),
    ]:
        _px(grid, x, y, c)

    # Upper broken crown spur
    _rect(grid, 11, 9, 1, 3, WITHER_HI)
    _rect(grid, 12, 8, 1, 4, WITHER_DARK)
    _px(grid, 12, 7, WITHER_DEEP)

    # Fallen species leaves honoring what tree it once was
    _px(grid, 6, 20, sp["fallen_a"])
    _px(grid, 7, 19, sp["fallen_b"])
    _px(grid, 17, 20, sp["fallen_a"])


def render_tree_svg(species: str, stage: str) -> str:
    """Render a 24x24 handcrafted pixel-art SVG for the given tree species and stage."""
    sp = TREE_SPECIES_MAP.get(species, TREE_SPECIES_MAP["maple"])
    if stage not in TREE_STAGE_MAP:
        stage = TREE_STAGE_SEED

    grid: dict[tuple[int, int], str] = {}
    if stage == TREE_STAGE_SEED:
        _draw_seed(grid, sp)
    elif stage == TREE_STAGE_SPROUT:
        _draw_sprout(grid, sp)
    elif stage == TREE_STAGE_SAPLING:
        _draw_sapling(grid, sp)
    elif stage in (TREE_STAGE_GROWN, TREE_STAGE_FRUIT):
        is_fruit = stage == TREE_STAGE_FRUIT
        shape = sp["shape"]
        if shape == "maple":
            _draw_maple_canopy(grid, sp, is_fruit=is_fruit)
        elif shape == "pine":
            _draw_pine_canopy(grid, sp, is_fruit=is_fruit)
        elif shape == "apple":
            _draw_apple_canopy(grid, sp, is_fruit=is_fruit)
        elif shape == "cactus":
            _draw_cactus_canopy(grid, sp, is_fruit=is_fruit)
        elif shape == "palm":
            _draw_palm_canopy(grid, sp, is_fruit=is_fruit)
        elif shape == "starlight":
            _draw_starlight_canopy(grid, sp, is_fruit=is_fruit)
        elif shape == "glow":
            _draw_glow_canopy(grid, sp, is_fruit=is_fruit)
        else:
            _draw_crystal_canopy(grid, sp, is_fruit=is_fruit)
    else:
        _draw_withered(grid, sp)

    rects = []
    for y in range(GRID_SIZE):
        x = 0
        while x < GRID_SIZE:
            color = grid.get((x, y))
            if color is None:
                x += 1
                continue
            run_end = x + 1
            while run_end < GRID_SIZE and grid.get((run_end, y)) == color:
                run_end += 1
            w = run_end - x
            rects.append(f'<rect x="{x}" y="{y}" width="{w}" height="1" fill="{color}"/>')
            x = run_end

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {GRID_SIZE} {GRID_SIZE}" '
        'shape-rendering="crispEdges" role="img">'
        + "".join(rects)
        + "</svg>"
    )
