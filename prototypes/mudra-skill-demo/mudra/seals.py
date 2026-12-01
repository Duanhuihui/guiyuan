"""原子印词表与键盘映射。前 8 印为单手印，第 9 印「合」为双手定印。"""

SINGLE_HAND_SEALS = ("剑", "掌", "拳", "环", "立", "勾", "奇", "覆")
DUAL_HAND_SEALS = ("合",)
SEALS = SINGLE_HAND_SEALS + DUAL_HAND_SEALS

KEY_NAMES = {
    "剑": "J",
    "掌": "K",
    "拳": "L",
    "环": "U",
    "立": "I",
    "勾": "O",
    "奇": "N",
    "覆": "M",
    "合": "H",
}

KEY_TO_SEAL = {v.lower(): k for k, v in KEY_NAMES.items()}
