"""功法表。同源功法共享前缀，相邻两印互不相同。"""

from dataclasses import dataclass
from typing import Optional

TIER_FAN = "凡阶"
TIER_LING = "灵阶"
TIER_XIAN = "仙阶"
TIER_RANK = {TIER_FAN: 1, TIER_LING: 2, TIER_XIAN: 3}


@dataclass(frozen=True)
class ShieldSpec:
    hp: float
    duration: float
    poise: float = 0.0


@dataclass(frozen=True)
class DashSpec:
    distance: float
    pass_through: bool = True
    decoy_duration: float = 0.0
    taunt: bool = False


@dataclass(frozen=True)
class BindSpec:
    duration: float
    pull: float
    radius: float


@dataclass(frozen=True)
class DomainSpec:
    duration: float
    qi_regen: float
    next_cast_instant: bool = True
    instant_max_tier: str = TIER_LING
    radius: float = 280.0
    follow: bool = True


@dataclass(frozen=True)
class Skill:
    id: str
    name: str
    seals: tuple
    segments: tuple
    cooldown: float
    color: tuple
    tier: str = TIER_FAN
    qi_cost: float = 0.0
    damage: float = 0.0
    effect: str = ""
    partial_cast: bool = False
    partial_points: tuple = ()
    prefix_pause_cast: bool = False
    shield_break: float = 0.0
    shield: Optional[ShieldSpec] = None
    dash: Optional[DashSpec] = None
    bind: Optional[BindSpec] = None
    domain: Optional[DomainSpec] = None

    def __post_init__(self):
        assert sum(self.segments) == len(self.seals), self.id
        assert self.tier in TIER_RANK, self.id
        for a, b in zip(self.seals, self.seals[1:]):
            assert a != b, f"{self.id}: 相邻印重复"
        for p in self.partial_points:
            assert 0 < p < len(self.seals), self.id

    @property
    def checkpoints(self):
        out, acc = [], 0
        for n in self.segments[:-1]:
            acc += n
            out.append(acc)
        return tuple(out)

    @property
    def tier_rank(self):
        return TIER_RANK[self.tier]

    def can_partial_at(self, depth):
        if not self.partial_cast or depth >= len(self.seals):
            return False
        return not self.partial_points or depth in self.partial_points

    def partial_qi_cost(self, depth):
        return self.qi_cost * depth / len(self.seals)


QINGMING = Skill(
    id="qingming",
    name="青冥剑气",
    seals=tuple("剑立掌剑"),
    segments=(4,),
    cooldown=1.2,
    color=(120, 200, 255),
    tier=TIER_FAN,
    qi_cost=12.0,
    damage=55.0,
    effect="pierce_projectile",
    prefix_pause_cast=True,
)

SUODI = Skill(
    id="suodi",
    name="缩地化影",
    seals=tuple("奇立覆奇"),
    segments=(4,),
    cooldown=5.0,
    color=(170, 150, 255),
    tier=TIER_FAN,
    qi_cost=10.0,
    effect="dash",
    dash=DashSpec(distance=360.0, pass_through=True, decoy_duration=3.0, taunt=True),
)

XUANSHUI = Skill(
    id="xuanshui",
    name="玄水护身障",
    seals=tuple("掌环覆拳掌"),
    segments=(3, 2),
    cooldown=8.0,
    color=(90, 160, 255),
    tier=TIER_FAN,
    qi_cost=18.0,
    effect="shield",
    shield=ShieldSpec(hp=90.0, duration=6.0, poise=1.0),
)

FULONG = Skill(
    id="fulong",
    name="缚龙灵木阵",
    seals=tuple("覆勾掌环" + "立拳勾覆"),
    segments=(4, 4),
    cooldown=10.0,
    color=(110, 220, 130),
    tier=TIER_LING,
    qi_cost=30.0,
    damage=20.0,
    effect="bind",
    bind=BindSpec(duration=2.5, pull=520.0, radius=300.0),
)

LIHUO = Skill(
    id="lihuo",
    name="离火九转诀",
    seals=tuple("奇掌拳" + "环立奇" + "勾拳掌"),
    segments=(3, 3, 3),
    cooldown=12.0,
    color=(255, 120, 70),
    tier=TIER_LING,
    qi_cost=38.0,
    damage=40.0,
    effect="fire_waves",
    partial_cast=True,
    partial_points=(3, 6),
)

TAIYI = Skill(
    id="taiyi",
    name="太乙分光剑阵",
    seals=tuple("剑立掌剑" + "环奇立" + "拳掌剑"),
    segments=(4, 3, 3),
    cooldown=14.0,
    color=(255, 225, 140),
    tier=TIER_XIAN,
    qi_cost=60.0,
    damage=34.0,
    effect="sword_rain",
    partial_cast=True,
    shield_break=40.0,
)

JIUTIAN = Skill(
    id="jiutian",
    name="九天引雷正法",
    seals=tuple("奇勾立拳" + "掌奇覆环" + "剑合"),
    segments=(4, 4, 2),
    cooldown=18.0,
    color=(200, 170, 255),
    tier=TIER_XIAN,
    qi_cost=70.0,
    damage=120.0,
    effect="lightning_strike",
    shield_break=150.0,
)

WANXIANG = Skill(
    id="wanxiang",
    name="万象归元印",
    seals=tuple("环掌覆" + "立勾环拳" + "掌立环"),
    segments=(3, 4, 3),
    cooldown=22.0,
    color=(240, 240, 220),
    tier=TIER_XIAN,
    qi_cost=65.0,
    effect="domain",
    domain=DomainSpec(duration=8.0, qi_regen=10.0, next_cast_instant=True),
)

SKILLS = (QINGMING, SUODI, XUANSHUI, FULONG, LIHUO, TAIYI, JIUTIAN, WANXIANG)

SKILL_BY_ID = {s.id: s for s in SKILLS}
