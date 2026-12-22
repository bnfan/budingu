"""Handcrafted 16x16 pixel-art community emotes for Budingu (布丁谷).

Pure SVG rendered directly from 16x16 ASCII pixel matrices (zero external deps,
zero frontend build chain). 24 emotes arranged in a clean 6x4 grid:
- 12 signature caramel-pudding emotion emotes
- 6 community gesture & toast emotes
- 6 valley tree & indie-dev meme emotes
"""

from __future__ import annotations

from functools import lru_cache

EMOTE_VERSION = "v2"

# Shared caramel-pudding palette used across all 12 pudding emotion emotes
_PUDDING_PALETTE = {
    "K": "#2c1e16",  # deep cocoa outline / eyes
    "C": "#8c4a1c",  # rich caramel glaze
    "c": "#b86b2a",  # caramel highlight
    "d": "#693210",  # caramel shadow / drip
    "Y": "#fcd34d",  # warm pudding body
    "y": "#fef08a",  # pudding specular highlight
    "s": "#f59e0b",  # pudding warm shadow
    "P": "#fb7185",  # rosy blush / tongue
    "W": "#ffffff",  # crisp white shine / teeth / eye sclera
    "B": "#38bdf8",  # sweat / tear cyan
    "b": "#0284c7",  # deep tear blue
    "V": "#7c3aed",  # vivid star-eye purple
    "F": "#ffe4cc",  # distinct peach hand/palm/fist
    "f": "#f3b083",  # hand shade / finger crease
    "R": "#ef4444",  # red headband / accent
    "r": "#b91c1c",  # dark red headband shade
    "G": "#22c55e",  # valley green accent
    "g": "#15803d",  # deep green shade
    "M": "#1f2937",  # sunglasses lens
    "m": "#94a3b8",  # sunglasses gleam / teeth divider
}

EMOTE_SPECS: list[dict] = [
    # ------------------------------------------------------------------
    # Row 1–2: 焦糖布丁情绪 (12)
    # ------------------------------------------------------------------
    {
        "id": "happy",
        "label": "开心布丁",
        "group": "布丁情绪",
        "palette": _PUDDING_PALETTE,
        "grid": [
            "................",
            ".....KKKKKK.....",
            "....KccCCddK....",
            "...KcCCCCCCdK...",
            "..KCCdCddCdCCK..",
            "..KdyYYYYYYydK..",
            "..KyyYYYYYYssK..",
            ".KyyKKYYYYKKssK.",
            ".KyKYYKYYKYYKsK.",
            ".KyPPYYYYYYPPsK.",
            ".KyYYKYYYYKYYsK.",
            ".KyYYYKKKKYYYsK.",
            ".KssYYYYYYYYssK.",
            ".KssssssssssssK.",
            "..KKKKKKKKKKKK..",
            "................",
        ],
    },
    {
        "id": "smile",
        "label": "微笑布丁",
        "group": "布丁情绪",
        "palette": _PUDDING_PALETTE,
        "grid": [
            "................",
            ".....KKKKKK.....",
            "....KccCCddK....",
            "...KcCCCCCCdK...",
            "..KCCdCddCdCCK..",
            "..KdyYYYYYYydK..",
            "..KyyWWYYWWssK..",
            ".KyyWWKYYWWKssK.",
            ".KyYWWKYYWWKYsK.",
            ".KyYYYYYYYYYYsK.",
            ".KyYYKYYYYKYYsK.",
            ".KyYYYKKKKYYYsK.",
            ".KssYYYYYYYYssK.",
            ".KssssssssssssK.",
            "..KKKKKKKKKKKK..",
            "................",
        ],
    },
    {
        "id": "grin",
        "label": "呲牙笑布丁",
        "group": "布丁情绪",
        "palette": _PUDDING_PALETTE,
        "grid": [
            "................",
            ".....KKKKKK.....",
            "....KccCCddK....",
            "...KcCCCCCCdK...",
            "..KCCdCddCdCCK..",
            "..KdyYYYYYYydK..",
            "..KyKKYYYYKKsK..",
            ".KyKYYKYYKYYKsK.",
            ".KyPPYYYYYYPPsK.",
            ".KyYYKKKKKKYYsK.",
            ".KyYKWWWWWWKYsK.",
            ".KyYKWmWWmWKYsK.",
            ".KssYKKKKKKYssK.",
            ".KssssssssssssK.",
            "..KKKKKKKKKKKK..",
            "................",
        ],
    },
    {
        "id": "lol",
        "label": "笑哭布丁",
        "group": "布丁情绪",
        "palette": _PUDDING_PALETTE,
        "grid": [
            "................",
            ".....KKKKKK.....",
            "....KccCCddK....",
            "...KcCCCCCCdK...",
            "..KCCdCddCdCCK..",
            "..KdyYYYYYYydK..",
            "..KyKKYYYYKKsK..",
            ".KBKYYKYYKYYKBK.",
            "KBBYYYYYYYYYYBBK",
            "KbbYKKKKKKKKYbbK",
            ".KyYKWWWWWWKYsK.",
            ".KyYKKPPPPKKYsK.",
            ".KssYYKKKKYYssK.",
            ".KssssssssssssK.",
            "..KKKKKKKKKKKK..",
            "................",
        ],
    },
    {
        "id": "facepalm",
        "label": "捂脸布丁",
        "group": "布丁情绪",
        "palette": _PUDDING_PALETTE,
        "grid": [
            "................",
            ".....KKKKKK.....",
            "....KccCCddK....",
            "...KcCCCCCCdK...",
            "..KCCdCddCdCCK..",
            "..KdyYYYYYYydK..",
            "..KyKKYYKKKKsK..",
            ".KBBYYKFFFfKYsK.",
            "KbbYYKFfFFfKYsK.",
            "KbbYKKFFfFFKYsK.",
            ".KyKWWKffFfKYsK.",
            ".KyKPPKKffKYYsK.",
            ".KssKKYYKKYYssK.",
            ".KssssssssssssK.",
            "..KKKKKKKKKKKK..",
            "................",
        ],
    },
    {
        "id": "wow",
        "label": "星星眼布丁",
        "group": "布丁情绪",
        "palette": _PUDDING_PALETTE,
        "grid": [
            "................",
            ".....KKKKKK.....",
            "....KccCCddK....",
            "...KcCCCCCCdK...",
            "..KCCdCddCdCCK..",
            "..KdyYYYYYYydK..",
            "..KyYVYYYYVYsK..",
            ".KyVVWVVVVWVVsK.",
            ".KyYVYYYYYYVYsK.",
            ".KyPPYYKKYYPPsK.",
            ".KyYYYKPPKYYYsK.",
            ".KyYYYYKKYYYYsK.",
            ".KssYYYYYYYYssK.",
            ".KssssssssssssK.",
            "..KKKKKKKKKKKK..",
            "................",
        ],
    },
    {
        "id": "fight",
        "label": "奋斗布丁",
        "group": "布丁情绪",
        "palette": _PUDDING_PALETTE,
        "grid": [
            "................",
            ".....KKKKKK.....",
            "....KccCCddK....",
            "...KcCCCCCCdKK..",
            "..KRRRRRRRRRRrK.",
            "..KrrRRRRRRrKrrK",
            "..KyKYKYYKYKsK..",
            ".KyyYKKYYKKYssK.",
            ".KyYYYYYYYYYYsK.",
            ".KyYYYKKKKYYKK..",
            ".KyYYKYYYYKFFFK.",
            ".KyYYYYYYYKFfFK.",
            ".KssYYYYYYKFFfK.",
            ".KssssssssKfffK.",
            "..KKKKKKKKKKKK..",
            "................",
        ],
    },
    {
        "id": "hug",
        "label": "抱抱布丁",
        "group": "布丁情绪",
        "palette": _PUDDING_PALETTE,
        "grid": [
            "................",
            ".....KKKKKK.....",
            "....KccCCddK....",
            "...KcCCCCCCdK...",
            "..KCCdCddCdCCK..",
            "..KdyYYYYYYydK..",
            "..KyKKYYYYKKsK..",
            "..KyKKYYYYKKsK..",
            ".KKyPPYYYYPPsKK.",
            "KFFKYYKYYKYYKFFK",
            "KFFfKYYKKYYKfFFK",
            ".KKKssYYYYssKKK.",
            "..KssYYYYYYssK..",
            "..KssssssssssK..",
            "...KKKKKKKKKK...",
            "................",
        ],
    },
    {
        "id": "think",
        "label": "思考布丁",
        "group": "布丁情绪",
        "palette": _PUDDING_PALETTE,
        "grid": [
            "................",
            ".....KKKKKK.....",
            "....KccCCddK....",
            "...KcCCCCCCdK...",
            "..KCCdCddCdCCK..",
            "..KdyYYYYYYydK..",
            "..KyKKYYYKKYsK..",
            ".KyyYYYYYYYYssK.",
            ".KyYYKKYYKKYYsK.",
            ".KyYYYYYYYYYYsK.",
            ".KyYYYYKKKKYYsK.",
            ".KyYYKKKKKYYYsK.",
            ".KssKFFFfKYYssK.",
            ".KssKFFfKKssssK.",
            "..KKKffKKKKKKK..",
            "................",
        ],
    },
    {
        "id": "sweat",
        "label": "流汗布丁",
        "group": "布丁情绪",
        "palette": _PUDDING_PALETTE,
        "grid": [
            "................",
            ".....KKKKKK.....",
            "....KccCCddK....",
            "...KcCCCCCCdK...",
            "..KCCdCddCdCBK..",
            "..KdyYYYYYYBBK..",
            "..KyyYYYYYBWBK..",
            ".KyYKKYYYYBBBsK.",
            ".KyYKKYYYYKBBsK.",
            ".KyYYYYYYYYYYsK.",
            ".KyYYYKKKKYYYsK.",
            ".KyYYKYYYYKYYsK.",
            ".KssYYYYYYYYssK.",
            ".KssssssssssssK.",
            "..KKKKKKKKKKKK..",
            "................",
        ],
    },
    {
        "id": "cry",
        "label": "哭哭布丁",
        "group": "布丁情绪",
        "palette": _PUDDING_PALETTE,
        "grid": [
            "................",
            ".....KKKKKK.....",
            "....KccCCddK....",
            "...KcCCCCCCdK...",
            "..KCCdCddCdCCK..",
            "..KdyYYYYYYydK..",
            "..KyyYYYYYYssK..",
            ".KyYKKKYYKKKYsK.",
            ".KyYBBKYYKBBYsK.",
            ".KyYBbYYYYbBYsK.",
            ".KyYBBYKKYBBYsK.",
            ".KyYBbKPPKbBYsK.",
            ".KssBBYYYYBBssK.",
            ".KssBBssssBBssK.",
            "..KKKKKKKKKKKK..",
            "................",
        ],
    },
    {
        "id": "cool",
        "label": "墨镜布丁",
        "group": "布丁情绪",
        "palette": _PUDDING_PALETTE,
        "grid": [
            "................",
            ".....KKKKKK.....",
            "....KccCCddK....",
            "...KcCCCCCCdK...",
            "..KCCdCddCdCCK..",
            "..KdyYYYYYYydK..",
            ".KKKKKKKKKKKKKK.",
            ".KMmMMKKKKMmMMK.",
            ".KMMMMKYYKMMMMK.",
            ".KyKKKKYYKKKKsK.",
            ".KyYYYYYYYYYYsK.",
            ".KyYYYYYKKKYYsK.",
            ".KssYYYYYYYYssK.",
            ".KssssssssssssK.",
            "..KKKKKKKKKKKK..",
            "................",
        ],
    },
    # ------------------------------------------------------------------
    # Row 3: 社区手势 & 举杯互动 (6)
    # ------------------------------------------------------------------
    {
        "id": "thumbsup",
        "label": "点赞",
        "group": "社区互动",
        "palette": {
            "K": "#2c1e16",
            "G": "#22c55e",  # valley green sleeve
            "g": "#15803d",
            "W": "#f8fafc",  # crisp cuff rim
            "F": "#fcd34d",  # warm golden-peach hand
            "H": "#fef08a",  # hand highlight
            "f": "#f59e0b",  # hand shade
        },
        "grid": [
            "................",
            ".......KKK......",
            "......KHHFK.....",
            "......KHFFK.....",
            ".....KHFFFK.....",
            ".....KFFFFKKKK..",
            ".KKKKWFFFFFFFFK.",
            ".KGGKWFFFFFffFK.",
            ".KGGKWFFFFFFFFK.",
            ".KGGKWFFFFFffFK.",
            ".KggKWFFFFFFFFK.",
            ".KggKWFFFFFffFK.",
            ".KggKWFFFFFFfK..",
            ".KKKKKfffffffK..",
            "......KKKKKKK...",
            "................",
        ],
    },
    {
        "id": "salute",
        "label": "抱拳",
        "group": "社区互动",
        "palette": {
            "K": "#2c1e16",
            "F": "#fcd34d",
            "H": "#fef08a",
            "f": "#f59e0b",
            "d": "#d97706",
        },
        "grid": [
            "................",
            "................",
            ".....KK.........",
            "....KHFK........",
            "....KHHFK.......",
            ".....KHHFK......",
            "......KHHFK.....",
            "..KKKKKKHHFK....",
            ".KHHFFFKHHFFK...",
            "KHHFFfFKHFFFFK..",
            "KHFffFFKHFFFFFK.",
            "KHFfFFFKKFFFFfK.",
            ".KfffffKfffffK..",
            "..KKKKK.KKKKK...",
            "................",
            "................",
        ],
    },
    {
        "id": "tea",
        "label": "递热茶",
        "group": "社区互动",
        "palette": {
            "K": "#2c1e16",
            "S": "#94a3b8",
            "G": "#4ade80",
            "g": "#16a34a",
            "W": "#faf5ef",
            "w": "#e7ddd0",
            "R": "#c44b25",
            "D": "#a89885",
        },
        "grid": [
            "................",
            ".....S...S......",
            "....S...S.......",
            ".....S...S......",
            "................",
            "..KKKKKKKKKK....",
            ".KWGGGGGGGGWK...",
            ".KWggggggggWKK..",
            ".KWWWWWWWWWWWK..",
            ".KWRRRRRRRRWKK..",
            ".KWWWWWWWWWwK...",
            "..KWWWWWWWwK....",
            "...KwwwwwwK.....",
            "..KDDDDDDDDK....",
            "...KKKKKKKK.....",
            "................",
        ],
    },
    {
        "id": "beer",
        "label": "干杯啤酒",
        "group": "社区互动",
        "palette": {
            "K": "#3b2314",
            "W": "#ffffff",
            "w": "#e2e8f0",
            "Y": "#fbbf24",  # golden beer
            "y": "#fde68a",  # foam bubbles / gleam
            "A": "#d97706",  # amber shade
            "G": "#cbd5e1",  # glass rim/handle
        },
        "grid": [
            "................",
            "...KKKKKKK......",
            "..KWWWWWWwKK....",
            ".KWWWWWWWWWWK...",
            ".KwWWwWWwWWwK...",
            "..KWWKYYKWWKKKK.",
            "..KYYyYYyYYKGKK.",
            "..KYYYYyYYAKG.K.",
            "..KYyYYYYYAKG.K.",
            "..KYYYYyYYAKG.K.",
            "..KYyYYYYYAKGKK.",
            "..KYYYYYYAAKKKK.",
            "..KGGYYYYGGK....",
            "..KGGGGGGGGK....",
            "...KKKKKKKK.....",
            "................",
        ],
    },
    {
        "id": "water",
        "label": "浇浇水",
        "group": "社区互动",
        "palette": {
            "K": "#1e3a5f",
            "B": "#38bdf8",
            "b": "#0284c7",
            "L": "#bae6fd",
            "W": "#ffffff",
            "S": "#7dd3fc",
        },
        "grid": [
            "................",
            ".......KK.......",
            "......KLLK......",
            ".....KLLBBK.....",
            "....KLWBBBBK....",
            "...KLWBBBBBbK...",
            "...KLBBBBBBbK...",
            "..KLBBBBBBBBbK..",
            "..KBBBBBBBBBbK..",
            "..KBBBBBBBBbbK..",
            "..KBBBBBBBbbbK..",
            "...KBBBBBbbbK...",
            "....KbbbbbbK....",
            ".....KKKKKK.....",
            "..S..........S..",
            "................",
        ],
    },
    {
        "id": "heart",
        "label": "像素红心",
        "group": "社区互动",
        "palette": {
            "K": "#7f1d1d",
            "R": "#ef4444",
            "r": "#dc2626",
            "W": "#fecaca",
        },
        "grid": [
            "................",
            "................",
            "...KKKK..KKKK...",
            "..KRRRRKKRRRRK..",
            ".KRWWRRRRRRRRRK.",
            ".KRWRRRRRRRRRrK.",
            ".KRRRRRRRRRRrrK.",
            ".KRRRRRRRRRRrrK.",
            "..KRRRRRRRRrrK..",
            "...KRRRRRRrrK...",
            "....KRRRRrrK....",
            ".....KRRrrK.....",
            "......KrrK......",
            ".......KK.......",
            "................",
            "................",
        ],
    },
    # ------------------------------------------------------------------
    # Row 4: 种树 & 独立开发梗 (6)
    # ------------------------------------------------------------------
    {
        "id": "sprout",
        "label": "抽芽了",
        "group": "种树开发",
        "palette": {
            "K": "#1f2e1c",
            "L": "#86efac",
            "G": "#22c55e",
            "g": "#15803d",
            "D": "#92400e",
            "d": "#78350f",
            "S": "#d97706",
        },
        "grid": [
            "................",
            "................",
            "..KKKK....KKKK..",
            ".KLLGGK..KGGLLK.",
            ".KLGGGGKKGGGGLK.",
            "..KGGggKKggGGK..",
            "...KKKKggKKKK...",
            ".......KgK......",
            ".......KgK......",
            ".......KgK......",
            ".....KKKgKKK....",
            "...KKSSDDSSdKK..",
            "..KDDDDDDDDdddK.",
            ".KdddddddddddddK",
            "..KKKKKKKKKKKKK.",
            "................",
        ],
    },
    {
        "id": "star",
        "label": "星辉",
        "group": "种树开发",
        "palette": {
            "K": "#4c1d95",
            "V": "#a78bfa",
            "v": "#7c3aed",
            "G": "#fde047",
            "g": "#f59e0b",
            "W": "#ffffff",
        },
        "grid": [
            "................",
            "..V....KK.......",
            "......KGGK......",
            "......KWGK...V..",
            ".....KWWGGK.....",
            ".KKKKWGGGGgKKKK.",
            ".KGGGGGGGGggggK.",
            "..KGGGGGGggggK..",
            "...KGGGGggggK...",
            "....KGGggggK....",
            "...KGGgKKgggK...",
            "..KGGgK..KgggK..",
            "..KggK....KggK..",
            "..KKK..V...KKK..",
            "................",
            "................",
        ],
    },
    {
        "id": "bug",
        "label": "小虫子",
        "group": "种树开发",
        "palette": {
            "K": "#334155",
            "L": "#64748b",
            "R": "#ef4444",
            "r": "#b91c1c",
            "W": "#fecaca",
            "G": "#4ade80",
        },
        "grid": [
            "................",
            "....L......L....",
            ".....L....L.....",
            ".....KKKKKK.....",
            "....KGGGGGGK....",
            "..LLKWWWWWWKLL..",
            ".L..KRKRRKRK..L.",
            "....KRRRRRRK....",
            "..LLKRRKKRRKLL..",
            ".L..KRKRRKRK..L.",
            "....KRRRRrrK....",
            "..LLKRKrrKrKLL..",
            ".L...KrrrrK...L.",
            "......KKKK......",
            "................",
            "................",
        ],
    },
    {
        "id": "patch",
        "label": "打补丁",
        "group": "种树开发",
        "palette": {
            "K": "#5c3a21",
            "B": "#f5cfa0",
            "b": "#e2ad72",
            "P": "#fef3c7",
            "D": "#b45309",
        },
        "grid": [
            "................",
            "................",
            ".........KKKK...",
            "........KBBBBK..",
            ".......KBDBBBbK.",
            "......KBBPPPPbK.",
            ".....KBBPPPPbbK.",
            "....KBBPPPPbbK..",
            "...KBBPPPPbbK...",
            "..KBBPPPPbbK....",
            ".KBBBDBBbbK.....",
            ".KBBBBbbbK......",
            "..KbbbbbK.......",
            "...KKKKK........",
            "................",
            "................",
        ],
    },
    {
        "id": "ship",
        "label": "发射上线",
        "group": "种树开发",
        "palette": {
            "K": "#1e293b",
            "W": "#f8fafc",
            "S": "#cbd5e1",
            "R": "#ef4444",
            "B": "#38bdf8",
            "O": "#f97316",
            "Y": "#fde047",
        },
        "grid": [
            "................",
            "..........KKKK..",
            ".........KRRRK..",
            "........KRRWRK..",
            ".......KWWWWWKK.",
            "......KWWBBWWWK.",
            ".....KWWBBWWWSK.",
            "....KWWWWWWWSK..",
            "...KRRWWWWWSSK..",
            "..KRRRWWWSSSK...",
            "..KKKWWSSKRRK...",
            "....KSSSKRRRK...",
            "...KYOK.KKKK....",
            "..KYYOK.........",
            "..KOOK..........",
            "................",
        ],
    },
    {
        "id": "party",
        "label": "撒花",
        "group": "种树开发",
        "palette": {
            "K": "#2c1e16",
            "Y": "#facc15",
            "O": "#f97316",
            "R": "#ef4444",
            "B": "#38bdf8",
            "G": "#22c55e",
            "P": "#a855f7",
        },
        "grid": [
            "................",
            ".........R...B..",
            "......G....Y....",
            "....P...B....R..",
            "......Y...G.....",
            "....KK..R...P...",
            "...KYYK...Y.....",
            "...KYOYK........",
            "..KYYOOYK..G....",
            "..KYOOYYYK......",
            ".KYYOYYOOYK.....",
            ".KYOOYOOYKK.....",
            ".KYYOYYKK.......",
            ".KYOYKK.........",
            ".KKKK...........",
            "................",
        ],
    },
]

EMOTES: list[dict[str, str]] = [
    {
        "id": spec["id"],
        "label": spec["label"],
        "code": f":{spec['id']}:",
        "group": spec["group"],
    }
    for spec in EMOTE_SPECS
]

EMOTE_MAP: dict[str, dict] = {spec["id"]: spec for spec in EMOTE_SPECS}


def is_valid_emote(emote_id: str) -> bool:
    return emote_id in EMOTE_MAP


@lru_cache(maxsize=64)
def render_emote_svg(emote_id: str) -> str:
    """Render a crisp 16x16 pixel SVG for the given emote id."""
    spec = EMOTE_MAP[emote_id]
    palette = spec["palette"]
    grid = spec["grid"]
    rects: list[str] = []
    for y, row in enumerate(grid):
        x = 0
        n = len(row)
        while x < n:
            ch = row[x]
            color = palette.get(ch)
            if not color:
                x += 1
                continue
            end = x + 1
            while end < n and row[end] == ch:
                end += 1
            rects.append(f'<rect x="{x}" y="{y}" width="{end - x}" height="1" fill="{color}"/>')
            x = end
    body = "".join(rects)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" '
        f'shape-rendering="crispEdges" role="img" aria-label="{spec["label"]}">'
        f"{body}</svg>"
    )
