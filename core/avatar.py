"""Stardew-Valley-inspired 16x16 layered pixel avatar engine.

Single source of truth shared between server-side SVG rendering and the
zero-build client-side live previewer. Every avatar is stored as a tiny
whitelisted dict (no image uploads, no Pillow, zero XSS risk).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

OUTLINE = "#2b211e"

BG_OPTIONS = [
    {"id": "cream", "label": "暖米", "color": "#f3ead8"},
    {"id": "sage", "label": "嫩芽绿", "color": "#dcead6"},
    {"id": "sky", "label": "晴空蓝", "color": "#d8e8f5"},
    {"id": "maple", "label": "淡枫红", "color": "#f5dfd8"},
    {"id": "lavender", "label": "暮色紫", "color": "#e4def5"},
    {"id": "butter", "label": "布丁黄", "color": "#f7ecc8"},
    {"id": "slate", "label": "灰蓝", "color": "#dde3ea"},
    {"id": "night", "label": "深夜", "color": "#283044"},
]

SKIN_OPTIONS = [
    {
        "id": "porcelain",
        "label": "白皙",
        "swatch": "#fce4d6",
        "skin": "#fce4d6",
        "skin_dark": "#e5beaa",
        "skin_blush": "#f4aba0",
        "kind": "human",
    },
    {
        "id": "peach",
        "label": "自然暖白",
        "swatch": "#f5cfa8",
        "skin": "#f5cfa8",
        "skin_dark": "#d9a97d",
        "skin_blush": "#ec9c8a",
        "kind": "human",
    },
    {
        "id": "warm",
        "label": "阳光浅麦",
        "swatch": "#e5b583",
        "skin": "#e5b583",
        "skin_dark": "#c48d59",
        "skin_blush": "#de8976",
        "kind": "human",
    },
    {
        "id": "honey",
        "label": "小麦色",
        "swatch": "#cc935c",
        "skin": "#cc935c",
        "skin_dark": "#a66d3b",
        "skin_blush": "#c9745d",
        "kind": "human",
    },
    {
        "id": "caramel",
        "label": "焦糖色",
        "swatch": "#a46a42",
        "skin": "#a46a42",
        "skin_dark": "#7f4b29",
        "skin_blush": "#b35f4a",
        "kind": "human",
    },
    {
        "id": "espresso",
        "label": "深褐",
        "swatch": "#6f442c",
        "skin": "#6f442c",
        "skin_dark": "#4e2d1b",
        "skin_blush": "#8c4a3a",
        "kind": "human",
    },
    {
        "id": "cat",
        "label": "像素橘猫",
        "swatch": "#f2b866",
        "skin": "#f6c97d",
        "skin_dark": "#d69445",
        "skin_blush": "#f29d9b",
        "kind": "cat",
    },
    {
        "id": "robot",
        "label": "小机器人",
        "swatch": "#b8cad9",
        "skin": "#c9d7e3",
        "skin_dark": "#93a8bc",
        "skin_blush": "#8ad1d1",
        "kind": "robot",
    },
]

HAIR_COLOR_OPTIONS = [
    {"id": "ink", "label": "乌黑", "hair": "#2f2c33", "hair_light": "#4d4854", "hair_dark": "#1b181f"},
    {"id": "espresso", "label": "深咖", "hair": "#593b2b", "hair_light": "#78533f", "hair_dark": "#3c2418"},
    {"id": "chestnut", "label": "栗棕", "hair": "#8c5132", "hair_light": "#ae6c48", "hair_dark": "#63351d"},
    {"id": "honey", "label": "亚麻金", "hair": "#d9a959", "hair_light": "#f0c878", "hair_dark": "#ad7d34"},
    {"id": "maple", "label": "枫叶红", "hair": "#b84533", "hair_light": "#d9664e", "hair_dark": "#852a1d"},
    {"id": "sakura", "label": "樱花粉", "hair": "#e395a8", "hair_light": "#f7b7c6", "hair_dark": "#bd6b80"},
    {"id": "ocean", "label": "海盐蓝", "hair": "#49799e", "hair_light": "#6b9dc2", "hair_dark": "#2d5270"},
    {"id": "silver", "label": "银白", "hair": "#cfd5de", "hair_light": "#eef2f7", "hair_dark": "#9aa3b2"},
]

SHIRT_OPTIONS = [
    {"id": "maple", "label": "枫叶红", "shirt": "#c44d38", "shirt_dark": "#943221", "shirt_collar": "#f3d8cf"},
    {"id": "forest", "label": "森林绿", "shirt": "#447a57", "shirt_dark": "#2c573c", "shirt_collar": "#d5ebd8"},
    {"id": "navy", "label": "深海蓝", "shirt": "#3c5f8a", "shirt_dark": "#264061", "shirt_collar": "#d4e3f5"},
    {"id": "amber", "label": "布丁黄", "shirt": "#d49b3b", "shirt_dark": "#a67321", "shirt_collar": "#faebc8"},
    {"id": "charcoal", "label": "极客黑", "shirt": "#3c414d", "shirt_dark": "#252933", "shirt_collar": "#c9d0db"},
    {"id": "cream", "label": "米白毛衣", "shirt": "#e8dfd1", "shirt_dark": "#c7baa6", "shirt_collar": "#ffffff"},
]

# Pixel rect format: [x, y, w, h, color_or_token]
HAIR_OPTIONS = [
    {
        "id": "short",
        "label": "清爽短发",
        "back": [],
        "front": [
            [4, 1, 8, 1, "outline"],
            [3, 2, 1, 3, "outline"],
            [12, 2, 1, 3, "outline"],
            [4, 2, 8, 2, "hair"],
            [5, 2, 5, 1, "hair_light"],
            [4, 4, 2, 1, "hair"],
            [7, 4, 3, 1, "hair"],
            [11, 4, 1, 1, "hair_dark"],
            [3, 5, 1, 1, "hair_dark"],
            [12, 5, 1, 1, "hair_dark"],
        ],
    },
    {
        "id": "parted",
        "label": "温柔中分",
        "back": [
            [3, 5, 1, 3, "hair_dark"],
            [12, 5, 1, 3, "hair_dark"],
        ],
        "front": [
            [4, 1, 8, 1, "outline"],
            [3, 2, 1, 4, "outline"],
            [12, 2, 1, 4, "outline"],
            [4, 2, 8, 2, "hair"],
            [5, 2, 2, 1, "hair_light"],
            [9, 2, 2, 1, "hair_light"],
            [4, 4, 3, 1, "hair"],
            [9, 4, 3, 1, "hair"],
            [4, 5, 1, 1, "hair_dark"],
            [11, 5, 1, 1, "hair_dark"],
        ],
    },
    {
        "id": "spiky",
        "label": "刺猬短发",
        "back": [],
        "front": [
            [4, 0, 1, 1, "outline"],
            [7, 0, 2, 1, "outline"],
            [11, 0, 1, 1, "outline"],
            [3, 1, 10, 1, "outline"],
            [4, 1, 2, 1, "hair_light"],
            [7, 1, 2, 1, "hair_light"],
            [10, 1, 2, 1, "hair_light"],
            [3, 2, 10, 2, "hair"],
            [2, 2, 1, 2, "outline"],
            [13, 2, 1, 2, "outline"],
            [4, 4, 2, 1, "hair_dark"],
            [7, 4, 2, 1, "hair"],
            [10, 4, 2, 1, "hair_dark"],
        ],
    },
    {
        "id": "curly",
        "label": "蓬松卷毛",
        "back": [
            [2, 4, 2, 4, "hair_dark"],
            [12, 4, 2, 4, "hair_dark"],
            [2, 3, 1, 5, "outline"],
            [13, 3, 1, 5, "outline"],
        ],
        "front": [
            [4, 0, 8, 1, "outline"],
            [3, 1, 10, 1, "outline"],
            [3, 1, 10, 3, "hair"],
            [4, 1, 2, 1, "hair_light"],
            [8, 1, 3, 1, "hair_light"],
            [3, 4, 3, 1, "hair"],
            [7, 4, 2, 1, "hair_dark"],
            [10, 4, 3, 1, "hair"],
            [2, 2, 1, 2, "outline"],
            [13, 2, 1, 2, "outline"],
        ],
    },
    {
        "id": "bob",
        "label": "齐耳波波",
        "back": [
            [2, 4, 1, 7, "outline"],
            [13, 4, 1, 7, "outline"],
            [3, 4, 1, 7, "hair"],
            [12, 4, 1, 7, "hair"],
            [3, 10, 1, 1, "hair_dark"],
            [12, 10, 1, 1, "hair_dark"],
        ],
        "front": [
            [4, 1, 8, 1, "outline"],
            [3, 2, 1, 3, "outline"],
            [12, 2, 1, 3, "outline"],
            [4, 2, 8, 2, "hair"],
            [5, 2, 6, 1, "hair_light"],
            [4, 4, 8, 1, "hair"],
            [4, 4, 1, 1, "hair_dark"],
            [11, 4, 1, 1, "hair_dark"],
        ],
    },
    {
        "id": "long",
        "label": "长直发",
        "back": [
            [2, 4, 1, 11, "outline"],
            [13, 4, 1, 11, "outline"],
            [3, 4, 1, 11, "hair"],
            [12, 4, 1, 11, "hair"],
            [3, 11, 1, 4, "hair_dark"],
            [12, 11, 1, 4, "hair_dark"],
        ],
        "front": [
            [4, 1, 8, 1, "outline"],
            [3, 2, 1, 3, "outline"],
            [12, 2, 1, 3, "outline"],
            [4, 2, 8, 2, "hair"],
            [5, 2, 6, 1, "hair_light"],
            [4, 4, 3, 1, "hair"],
            [8, 4, 4, 1, "hair"],
        ],
    },
    {
        "id": "ponytail",
        "label": "双马尾",
        "back": [
            [1, 5, 1, 6, "outline"],
            [14, 5, 1, 6, "outline"],
            [2, 5, 1, 6, "hair"],
            [13, 5, 1, 6, "hair"],
            [2, 10, 1, 1, "hair_dark"],
            [13, 10, 1, 1, "hair_dark"],
            [3, 5, 1, 1, "#d95b43"],
            [12, 5, 1, 1, "#d95b43"],
        ],
        "front": [
            [4, 1, 8, 1, "outline"],
            [3, 2, 1, 3, "outline"],
            [12, 2, 1, 3, "outline"],
            [4, 2, 8, 2, "hair"],
            [5, 2, 5, 1, "hair_light"],
            [4, 4, 8, 1, "hair"],
            [7, 4, 2, 1, "skin"],
        ],
    },
    {
        "id": "bun",
        "label": "丸子头",
        "back": [
            [6, 0, 4, 1, "outline"],
            [5, 1, 1, 1, "outline"],
            [10, 1, 1, 1, "outline"],
            [6, 1, 4, 1, "hair"],
            [7, 1, 2, 1, "hair_light"],
        ],
        "front": [
            [4, 2, 8, 2, "hair"],
            [3, 2, 1, 3, "outline"],
            [12, 2, 1, 3, "outline"],
            [4, 2, 1, 1, "outline"],
            [11, 2, 1, 1, "outline"],
            [5, 3, 6, 1, "hair_light"],
            [4, 4, 3, 1, "hair"],
            [9, 4, 3, 1, "hair"],
        ],
    },
    {
        "id": "hoodie",
        "label": "程序员兜帽",
        "back": [
            [3, 1, 10, 1, "outline"],
            [2, 2, 1, 10, "outline"],
            [13, 2, 1, 10, "outline"],
            [3, 2, 10, 10, "shirt"],
            [3, 3, 1, 9, "shirt_dark"],
            [12, 3, 1, 9, "shirt_dark"],
        ],
        "front": [
            [4, 2, 8, 2, "shirt"],
            [5, 2, 6, 1, "shirt_collar"],
            [4, 4, 2, 1, "hair"],
            [8, 4, 3, 1, "hair"],
            [6, 12, 1, 2, "shirt_collar"],
            [9, 12, 1, 2, "shirt_collar"],
        ],
    },
    {
        "id": "bald",
        "label": "清爽无发",
        "back": [],
        "front": [
            [5, 4, 2, 1, "#ffffff"],
        ],
    },
]

EYE_OPTIONS = [
    {
        "id": "dot",
        "label": "经典像素眼",
        "rects": [
            [5, 6, 2, 2, "#231c1a"],
            [5, 6, 1, 1, "#ffffff"],
            [9, 6, 2, 2, "#231c1a"],
            [9, 6, 1, 1, "#ffffff"],
        ],
    },
    {
        "id": "happy",
        "label": "弯弯笑眼",
        "rects": [
            [5, 7, 1, 1, "#231c1a"],
            [6, 6, 1, 1, "#231c1a"],
            [9, 6, 1, 1, "#231c1a"],
            [10, 7, 1, 1, "#231c1a"],
        ],
    },
    {
        "id": "glasses",
        "label": "黑框眼镜",
        "rects": [
            [4, 5, 3, 1, "#262220"],
            [9, 5, 3, 1, "#262220"],
            [4, 8, 3, 1, "#262220"],
            [9, 8, 3, 1, "#262220"],
            [3, 6, 1, 2, "#262220"],
            [7, 6, 2, 1, "#262220"],
            [12, 6, 1, 2, "#262220"],
            [4, 6, 3, 2, "#e8f2f8"],
            [9, 6, 3, 2, "#e8f2f8"],
            [5, 6, 1, 2, "#231c1a"],
            [10, 6, 1, 2, "#231c1a"],
        ],
    },
    {
        "id": "round_glasses",
        "label": "金丝圆框",
        "rects": [
            [4, 5, 3, 1, "#c48d37"],
            [9, 5, 3, 1, "#c48d37"],
            [4, 8, 3, 1, "#c48d37"],
            [9, 8, 3, 1, "#c48d37"],
            [3, 6, 1, 2, "#c48d37"],
            [7, 6, 2, 1, "#c48d37"],
            [12, 6, 1, 2, "#c48d37"],
            [4, 6, 3, 2, "#f5f8fa"],
            [9, 6, 3, 2, "#f5f8fa"],
            [5, 6, 1, 2, "#231c1a"],
            [10, 6, 1, 2, "#231c1a"],
        ],
    },
    {
        "id": "sunglasses",
        "label": "酷炫墨镜",
        "rects": [
            [3, 6, 10, 1, "#1c1f26"],
            [4, 6, 3, 2, "#1c1f26"],
            [9, 6, 3, 2, "#1c1f26"],
            [4, 6, 1, 1, "#9fb4cc"],
            [9, 6, 1, 1, "#9fb4cc"],
        ],
    },
    {
        "id": "wink",
        "label": "俏皮眨眼",
        "rects": [
            [5, 6, 2, 2, "#231c1a"],
            [5, 6, 1, 1, "#ffffff"],
            [9, 7, 2, 1, "#231c1a"],
        ],
    },
    {
        "id": "sleepy",
        "label": "熬夜半眯",
        "rects": [
            [5, 6, 2, 1, "skin_dark"],
            [9, 6, 2, 1, "skin_dark"],
            [5, 7, 2, 1, "#231c1a"],
            [9, 7, 2, 1, "#231c1a"],
        ],
    },
    {
        "id": "sparkle",
        "label": "星星眼",
        "rects": [
            [5, 6, 2, 2, "#2a3554"],
            [5, 6, 1, 1, "#ffe380"],
            [6, 7, 1, 1, "#ffffff"],
            [9, 6, 2, 2, "#2a3554"],
            [9, 6, 1, 1, "#ffe380"],
            [10, 7, 1, 1, "#ffffff"],
        ],
    },
]

MOUTH_OPTIONS = [
    {
        "id": "smile",
        "label": "温和微笑",
        "rects": [
            [6, 9, 1, 1, "#9e5c4b"],
            [7, 9, 2, 1, "#6b3328"],
            [9, 9, 1, 1, "#9e5c4b"],
        ],
    },
    {
        "id": "grin",
        "label": "开心露齿",
        "rects": [
            [6, 9, 4, 1, "#ffffff"],
            [6, 10, 4, 1, "#8c4637"],
        ],
    },
    {
        "id": "calm",
        "label": "淡定一字",
        "rects": [
            [7, 9, 2, 1, "#6b3328"],
        ],
    },
    {
        "id": "cat",
        "label": "可爱猫嘴",
        "rects": [
            [7, 8, 2, 1, "#d97a7a"],
            [6, 9, 1, 1, "#6b3328"],
            [9, 9, 1, 1, "#6b3328"],
            [7, 9, 2, 1, "skin_dark"],
        ],
    },
    {
        "id": "mustache",
        "label": "复古小胡子",
        "rects": [
            [6, 8, 4, 1, "hair_dark"],
            [5, 9, 2, 1, "hair_dark"],
            [9, 9, 2, 1, "hair_dark"],
            [7, 9, 2, 1, "#6b3328"],
        ],
    },
    {
        "id": "beard",
        "label": "络腮胡",
        "rects": [
            [4, 9, 8, 2, "hair"],
            [5, 11, 6, 1, "hair_dark"],
            [7, 9, 2, 1, "skin"],
        ],
    },
]

ACCESSORY_OPTIONS = [
    {"id": "none", "label": "无配饰", "rects": []},
    {
        "id": "sprout",
        "label": "头顶嫩芽",
        "rects": [
            [7, 1, 1, 2, "#3c7a45"],
            [5, 0, 2, 1, "#5fa85e"],
            [8, 0, 2, 1, "#5fa85e"],
            [6, 0, 1, 1, "#90d982"],
        ],
    },
    {
        "id": "maple_clip",
        "label": "枫叶发卡",
        "rects": [
            [10, 3, 2, 2, "#c94730"],
            [11, 2, 1, 1, "#e86e48"],
            [12, 3, 1, 1, "#e86e48"],
            [11, 4, 1, 1, "#f2b857"],
        ],
    },
    {
        "id": "straw_hat",
        "label": "星露谷草帽",
        "rects": [
            [4, 0, 8, 1, "outline"],
            [3, 1, 1, 2, "outline"],
            [12, 1, 1, 2, "outline"],
            [4, 1, 8, 1, "#edd082"],
            [5, 1, 5, 1, "#fae5a2"],
            [4, 2, 8, 1, "#c44530"],
            [1, 3, 14, 1, "#d9b45b"],
            [2, 3, 12, 1, "#edd082"],
            [1, 3, 1, 1, "outline"],
            [14, 3, 1, 1, "outline"],
        ],
    },
    {
        "id": "cap",
        "label": "鸭舌帽",
        "rects": [
            [4, 1, 8, 1, "outline"],
            [3, 2, 1, 1, "outline"],
            [12, 2, 1, 1, "outline"],
            [4, 2, 8, 1, "#3b5e85"],
            [5, 2, 4, 1, "#5780ad"],
            [4, 3, 10, 1, "#27415e"],
        ],
    },
    {
        "id": "headphones",
        "label": "头戴耳机",
        "rects": [
            [4, 1, 8, 1, "#3c414d"],
            [3, 2, 1, 3, "#3c414d"],
            [12, 2, 1, 3, "#3c414d"],
            [2, 5, 2, 4, "#252933"],
            [12, 5, 2, 4, "#252933"],
            [2, 6, 1, 2, "#c44d38"],
            [13, 6, 1, 2, "#c44d38"],
        ],
    },
    {
        "id": "bowtie",
        "label": "小领结",
        "rects": [
            [6, 12, 1, 2, "#c44530"],
            [9, 12, 1, 2, "#c44530"],
            [7, 12, 2, 1, "#942b1a"],
            [7, 13, 2, 1, "#e86e48"],
        ],
    },
]

# Base body & head layers (shared across Python & JS)
SHIRT_RECTS = [
    [3, 12, 1, 1, "outline"],
    [12, 12, 1, 1, "outline"],
    [4, 12, 8, 1, "shirt"],
    [2, 13, 1, 3, "outline"],
    [13, 13, 1, 3, "outline"],
    [3, 13, 10, 3, "shirt"],
    [3, 13, 1, 3, "shirt_dark"],
    [12, 13, 1, 3, "shirt_dark"],
    [6, 12, 4, 1, "shirt_collar"],
    [7, 13, 2, 1, "shirt_collar"],
    [7, 12, 2, 1, "skin_dark"],
]

HEAD_RECTS_BY_KIND = {
    "human": [
        [4, 3, 8, 1, "outline"],
        [3, 4, 1, 6, "outline"],
        [12, 4, 1, 6, "outline"],
        [4, 10, 1, 1, "outline"],
        [11, 10, 1, 1, "outline"],
        [5, 11, 6, 1, "outline"],
        [4, 4, 8, 6, "skin"],
        [5, 10, 6, 1, "skin"],
        [3, 7, 1, 1, "skin_dark"],
        [12, 7, 1, 1, "skin_dark"],
        [7, 11, 2, 1, "skin_dark"],
        [4, 8, 1, 1, "skin_blush"],
        [11, 8, 1, 1, "skin_blush"],
    ],
    "cat": [
        [3, 2, 1, 8, "outline"],
        [12, 2, 1, 8, "outline"],
        [4, 1, 1, 1, "outline"],
        [11, 1, 1, 1, "outline"],
        [5, 2, 1, 1, "outline"],
        [10, 2, 1, 1, "outline"],
        [6, 3, 4, 1, "outline"],
        [4, 10, 1, 1, "outline"],
        [11, 10, 1, 1, "outline"],
        [5, 11, 6, 1, "outline"],
        [4, 2, 1, 1, "#f29d9b"],
        [11, 2, 1, 1, "#f29d9b"],
        [4, 3, 2, 1, "skin"],
        [10, 3, 2, 1, "skin"],
        [4, 4, 8, 6, "skin"],
        [5, 10, 6, 1, "skin"],
        [7, 4, 2, 1, "skin_dark"],
        [6, 5, 1, 1, "skin_dark"],
        [9, 5, 1, 1, "skin_dark"],
        [7, 11, 2, 1, "skin_dark"],
        [4, 8, 1, 1, "skin_blush"],
        [11, 8, 1, 1, "skin_blush"],
    ],
    "robot": [
        [7, 1, 2, 1, "#e06246"],
        [7, 2, 2, 1, "#5c6c7d"],
        [4, 3, 8, 1, "outline"],
        [3, 4, 1, 6, "outline"],
        [12, 4, 1, 6, "outline"],
        [4, 10, 1, 1, "outline"],
        [11, 10, 1, 1, "outline"],
        [5, 11, 6, 1, "outline"],
        [4, 4, 8, 6, "skin"],
        [5, 10, 6, 1, "skin"],
        [4, 4, 8, 1, "#eef4fa"],
        [2, 7, 1, 1, "#5c6c7d"],
        [13, 7, 1, 1, "#5c6c7d"],
        [3, 7, 1, 1, "skin_dark"],
        [12, 7, 1, 1, "skin_dark"],
        [7, 11, 2, 1, "#5c6c7d"],
        [4, 8, 1, 1, "skin_blush"],
        [11, 8, 1, 1, "skin_blush"],
    ],
}

_BG_MAP = {o["id"]: o for o in BG_OPTIONS}
_SKIN_MAP = {o["id"]: o for o in SKIN_OPTIONS}
_HAIR_MAP = {o["id"]: o for o in HAIR_OPTIONS}
_HAIR_COLOR_MAP = {o["id"]: o for o in HAIR_COLOR_OPTIONS}
_EYE_MAP = {o["id"]: o for o in EYE_OPTIONS}
_MOUTH_MAP = {o["id"]: o for o in MOUTH_OPTIONS}
_SHIRT_MAP = {o["id"]: o for o in SHIRT_OPTIONS}
_ACCESSORY_MAP = {o["id"]: o for o in ACCESSORY_OPTIONS}

DEFAULT_AVATAR_CONFIG = {
    "bg": "cream",
    "skin": "peach",
    "hair": "short",
    "hair_color": "espresso",
    "eyes": "dot",
    "mouth": "smile",
    "shirt": "maple",
    "accessory": "sprout",
}


def default_avatar_for_seed(seed: str) -> dict[str, str]:
    """Generate a deterministic, pleasant default avatar for a username seed."""
    digest = hashlib.sha256((seed or "budingu").encode("utf-8")).digest()
    # Favor human skins for deterministic defaults while keeping variety
    human_skins = [s["id"] for s in SKIN_OPTIONS if s["kind"] == "human"]
    non_bald_hairs = [h["id"] for h in HAIR_OPTIONS if h["id"] != "bald"]
    return {
        "bg": BG_OPTIONS[digest[0] % len(BG_OPTIONS)]["id"],
        "skin": human_skins[digest[1] % len(human_skins)],
        "hair": non_bald_hairs[digest[2] % len(non_bald_hairs)],
        "hair_color": HAIR_COLOR_OPTIONS[digest[3] % len(HAIR_COLOR_OPTIONS)]["id"],
        "eyes": EYE_OPTIONS[digest[4] % len(EYE_OPTIONS)]["id"],
        "mouth": MOUTH_OPTIONS[digest[5] % len(MOUTH_OPTIONS)]["id"],
        "shirt": SHIRT_OPTIONS[digest[6] % len(SHIRT_OPTIONS)]["id"],
        "accessory": ACCESSORY_OPTIONS[digest[7] % len(ACCESSORY_OPTIONS)]["id"],
    }


def normalize_avatar_config(raw: Any, *, seed: str = "") -> dict[str, str]:
    """Validate and normalize an avatar config dict/JSON string against strict whitelists."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else {}
        except (ValueError, TypeError):
            raw = {}
    if not isinstance(raw, dict) or not raw:
        return default_avatar_for_seed(seed) if seed else dict(DEFAULT_AVATAR_CONFIG)

    fallback = default_avatar_for_seed(seed) if seed else DEFAULT_AVATAR_CONFIG
    return {
        "bg": raw.get("bg") if raw.get("bg") in _BG_MAP else fallback["bg"],
        "skin": raw.get("skin") if raw.get("skin") in _SKIN_MAP else fallback["skin"],
        "hair": raw.get("hair") if raw.get("hair") in _HAIR_MAP else fallback["hair"],
        "hair_color": (
            raw.get("hair_color") if raw.get("hair_color") in _HAIR_COLOR_MAP else fallback["hair_color"]
        ),
        "eyes": raw.get("eyes") if raw.get("eyes") in _EYE_MAP else fallback["eyes"],
        "mouth": raw.get("mouth") if raw.get("mouth") in _MOUTH_MAP else fallback["mouth"],
        "shirt": raw.get("shirt") if raw.get("shirt") in _SHIRT_MAP else fallback["shirt"],
        "accessory": (
            raw.get("accessory") if raw.get("accessory") in _ACCESSORY_MAP else fallback["accessory"]
        ),
    }


def avatar_config_hash(config: dict[str, str]) -> str:
    """Short stable cache-busting hash for normalized avatar config."""
    payload = json.dumps(config, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:10]


def render_avatar_svg(raw_config: Any, *, seed: str = "") -> str:
    """Render a crisp 16x16 Stardew-style pixel SVG string."""
    cfg = normalize_avatar_config(raw_config, seed=seed)
    bg = _BG_MAP[cfg["bg"]]
    skin = _SKIN_MAP[cfg["skin"]]
    hair = _HAIR_MAP[cfg["hair"]]
    hair_color = _HAIR_COLOR_MAP[cfg["hair_color"]]
    eyes = _EYE_MAP[cfg["eyes"]]
    mouth = _MOUTH_MAP[cfg["mouth"]]
    shirt = _SHIRT_MAP[cfg["shirt"]]
    accessory = _ACCESSORY_MAP[cfg["accessory"]]

    palette = {
        "outline": OUTLINE,
        "skin": skin["skin"],
        "skin_dark": skin["skin_dark"],
        "skin_blush": skin["skin_blush"],
        "hair": hair_color["hair"],
        "hair_light": hair_color["hair_light"],
        "hair_dark": hair_color["hair_dark"],
        "shirt": shirt["shirt"],
        "shirt_dark": shirt["shirt_dark"],
        "shirt_collar": shirt["shirt_collar"],
    }

    rects: list[list[Any]] = [[0, 0, 16, 16, bg["color"]]]
    rects.extend(hair["back"])
    rects.extend(SHIRT_RECTS)
    rects.extend(HEAD_RECTS_BY_KIND[skin["kind"]])
    rects.extend(eyes["rects"])
    rects.extend(mouth["rects"])
    rects.extend(hair["front"])
    rects.extend(accessory["rects"])

    svg_rects = []
    for x, y, w, h, token in rects:
        fill = palette.get(token, token)
        svg_rects.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"/>')

    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" shape-rendering="crispEdges">'
        + "".join(svg_rects)
        + "</svg>"
    )


def get_avatar_editor_spec() -> dict[str, Any]:
    """Export complete layer metadata & pixel rects for the client-side live previewer."""
    return {
        "outline": OUTLINE,
        "bg": BG_OPTIONS,
        "skin": SKIN_OPTIONS,
        "hair": HAIR_OPTIONS,
        "hair_color": HAIR_COLOR_OPTIONS,
        "eyes": EYE_OPTIONS,
        "mouth": MOUTH_OPTIONS,
        "shirt": SHIRT_OPTIONS,
        "accessory": ACCESSORY_OPTIONS,
        "shirt_rects": SHIRT_RECTS,
        "head_rects": HEAD_RECTS_BY_KIND,
    }
