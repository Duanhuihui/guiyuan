"""《九印归元》世界观、四宗源流、境界阶梯、原创法宝与剧情设定数据模块（零外部依赖）。"""

from dataclasses import dataclass
from typing import Dict, Tuple

RGB = Tuple[int, int, int]

GAME_TITLE: str = "九印归元"
ERA_LABEL: str = "晚唐 · 天祐残局"


@dataclass(frozen=True)
class SchoolLore:
    key: str            # 短标识：道 / 法 / 佛 / 武
    name: str           # 宗门全称
    crest: str          # 篆章徽记单字
    color: RGB          # 新国风青金水墨点缀色
    classics: Tuple[str, ...]
    motto: str          # 宗门八字偈语


@dataclass(frozen=True)
class SealLore:
    seal: str           # 原子印单字
    lineage: str        # 主导脉络：道 / 法 / 佛 / 武 / 佛·道
    origin_name: str    # 传统手印古名
    source_text: str    # 文献出处短签
    posture: str        # 极简指法形态


@dataclass(frozen=True)
class SkillLore:
    name: str
    skill_id: str
    lineage: str        # 道 / 法 / 佛 / 武
    tier: str           # 凡阶 / 灵阶 / 仙阶
    realm_req: str      # 境界门槛（对应 REALMS.name）
    seals: Tuple[str, ...]
    segments: Tuple[int, ...]
    origin_tag: str     # 历史与手印源流短签
    chant: str          # 吟诀（切入或卷宗用单句诗诀）


@dataclass(frozen=True)
class RealmSpec:
    stage: int          # 1..9
    name: str           # 炼气 / 筑基 / 结丹 / 元婴 / 化神 / 炼虚 / 合体 / 大乘 / 渡劫
    title: str          # 极简称号短签
    qi_mult: float      # 灵力上限倍率
    unlock_skills: Tuple[str, ...]
    seal_bonus: str     # 结印与战斗增益短签


@dataclass(frozen=True)
class TreasureSpec:
    name: str           # 原创法宝名
    grade: str          # 低阶法器 / 中阶法宝 / 高阶灵宝 / 本命法宝
    lineage: str        # 道 / 法 / 佛 / 武
    origin_tag: str     # 史料器物取意短签
    effect_tag: str     # 结印或战斗联动标签


@dataclass(frozen=True)
class PrologueScene:
    chapter_tag: str
    title: str
    lines: Tuple[str, ...]


@dataclass(frozen=True)
class ProtagonistProfile:
    name: str
    courtesy_name: str
    origin: str
    weapon: str
    motto: str


@dataclass(frozen=True)
class BossProfile:
    name: str
    title: str
    epithet: str
    relic: str
    lineage: str
    realm: str
    intro_line: str


@dataclass(frozen=True)
class BossPhaseLine:
    phase: int
    label: str
    hp_threshold: float
    line: str


@dataclass(frozen=True)
class EpilogueData:
    stamp: str
    title: str
    verse: str


SCHOOLS: Dict[str, SchoolLore] = {
    "道": SchoolLore(
        key="道",
        name="道门 · 上清抱朴",
        crest="玄",
        color=(130, 230, 200),
        classics=("《抱朴子内篇》", "《上清大洞真经》", "《登真隐诀》", "《道法会元》"),
        motto="临兵阵列，徊风帝一",
    ),
    "法": SchoolLore(
        key="法",
        name="法家 · 司律铁券",
        crest="律",
        color=(255, 224, 140),
        classics=("《商君书》", "《韩非子》", "《唐律疏议·名例律》", "《金书铁券》"),
        motto="剖符作誓，循名责实",
    ),
    "佛": SchoolLore(
        key="佛",
        name="佛宗 · 唐密禅武",
        crest="禅",
        color=(120, 200, 255),
        classics=("《大日经疏》", "《金刚顶经》", "《金轮时处轨》"),
        motto="三密相应，不动如山",
    ),
    "武": SchoolLore(
        key="武",
        name="武学 · 剑器拳经",
        crest="武",
        color=(240, 100, 84),
        classics=("裴旻剑舞", "《观公孙大娘弟子舞剑器行》", "《纪效新书·拳经捷要篇》", "《剑经》"),
        motto="拳为艺源，剑断尘嚣",
    ),
}

ATOMIC_SEALS_ORDER: Tuple[str, ...] = ("剑", "掌", "拳", "环", "立", "勾", "奇", "覆", "合")

SEAL_LORE: Dict[str, SealLore] = {
    "剑": SealLore(
        seal="剑",
        lineage="道",
        origin_name="上清剑诀",
        source_text="《道法会元》",
        posture="食中二指并拢直立，余指屈拢",
    ),
    "掌": SealLore(
        seal="掌",
        lineage="佛",
        origin_name="施无畏印",
        source_text="《密宗印契》",
        posture="五指自然舒张，掌心正对前方",
    ),
    "拳": SealLore(
        seal="拳",
        lineage="佛",
        origin_name="金刚拳印",
        source_text="《大日经疏》《金刚顶经》",
        posture="五指紧握成金刚拳，拇指扣压",
    ),
    "环": SealLore(
        seal="环",
        lineage="佛",
        origin_name="莲华日轮印",
        source_text="《大日经疏·莲华拳》",
        posture="拇指食指相捏成环，余三指舒展",
    ),
    "立": SealLore(
        seal="立",
        lineage="武",
        origin_name="立刃三山势",
        source_text="《纪效新书》《三山诀》",
        posture="四指并拢侧立如刃，立身定坛",
    ),
    "勾": SealLore(
        seal="勾",
        lineage="武",
        origin_name="鹰爪灵官勾",
        source_text="《拳经捷要》《灵官诀》",
        posture="食指屈弯成勾，余指收握蓄劲",
    ),
    "奇": SealLore(
        seal="奇",
        lineage="道",
        origin_name="雷局奇指",
        source_text="《太上助国救民总真秘要》",
        posture="拇食小指张开，中无名指内扣",
    ),
    "覆": SealLore(
        seal="覆",
        lineage="法",
        origin_name="按律触地印",
        source_text="汉唐剖符制 / 降魔触地印",
        posture="掌心向下压覆，如御玺镇坛",
    ),
    "合": SealLore(
        seal="合",
        lineage="佛·道",
        origin_name="归元坚实合掌",
        source_text="《大日经·十二合掌》",
        posture="双手当胸合十，十印终末定鼎",
    ),
}

REALMS: Tuple[RealmSpec, ...] = (
    RealmSpec(1, "炼气", "引气识诀", 1.0, ("青冥剑气", "缩地化影"), "开启凡阶四印快结"),
    RealmSpec(2, "筑基", "道胎初固", 1.25, ("玄水护身障",), "结印获得护体抗轻打断"),
    RealmSpec(3, "结丹", "凝丹御阵", 1.55, ("缚龙灵木阵", "离火九转诀"), "小节存档容错窗延长"),
    RealmSpec(4, "元婴", "十印破丹", 1.9, ("太乙分光剑阵", "九天引雷正法"), "解锁仙阶十印并可破煞"),
    RealmSpec(5, "化神", "神御禅域", 2.3, ("万象归元印",), "印势增伤提升，域随身转"),
    RealmSpec(6, "炼虚", "化实归虚", 2.75, (), "单印确认提速，回灵加快"),
    RealmSpec(7, "合体", "印剑合一", 3.2, (), "降级早爆保留更高威力"),
    RealmSpec(8, "大乘", "四宗圆融", 3.7, (), "仙阶破煞倍率大幅增强"),
    RealmSpec(9, "渡劫", "逆律问天", 4.25, (), "全属性圆满，十印不滞"),
)

TREASURES: Tuple[TreasureSpec, ...] = (
    TreasureSpec(
        name="青萍铁令",
        grade="低阶法器",
        lineage="法",
        origin_tag="汉唐驿传铁符令形制",
        effect_tag="平A回灵",
    ),
    TreasureSpec(
        name="澄心琉璃盂",
        grade="中阶法宝",
        lineage="佛",
        origin_tag="唐密青龙寺净水钵盂",
        effect_tag="结印护体霸体",
    ),
    TreasureSpec(
        name="太虚定星盘",
        grade="高阶灵宝",
        lineage="道",
        origin_tag="《上清大洞真经》二十四星图",
        effect_tag="过点延窗增伤",
    ),
    TreasureSpec(
        name="无名青冥剑",
        grade="本命法宝",
        lineage="武",
        origin_tag="唐剑器古意 · 随境温养",
        effect_tag="十印共鸣破煞",
    ),
)

SKILL_LORE: Dict[str, SkillLore] = {
    "青冥剑气": SkillLore(
        name="青冥剑气",
        skill_id="qingming",
        lineage="武",
        tier="凡阶",
        realm_req="炼气",
        seals=tuple("剑立掌剑"),
        segments=(4,),
        origin_tag="唐剑舞 · 剑诀引气",
        chant="青冥一啸出尘匣，半缕寒芒破夜来。",
    ),
    "缩地化影": SkillLore(
        name="缩地化影",
        skill_id="suodi",
        lineage="道",
        tier="凡阶",
        realm_req="炼气",
        seals=tuple("奇立覆奇"),
        segments=(4,),
        origin_tag="《抱朴子·登涉》六甲秘祝",
        chant="罡步七星身外化，残灯独留旧衣冠。",
    ),
    "玄水护身障": SkillLore(
        name="玄水护身障",
        skill_id="xuanshui",
        lineage="佛",
        tier="凡阶",
        realm_req="筑基",
        seals=tuple("掌环覆拳掌"),
        segments=(3, 2),
        origin_tag="唐密《大日经》施无畏护法",
        chant="净水照心尘不染，金刚一步护法身。",
    ),
    "缚龙灵木阵": SkillLore(
        name="缚龙灵木阵",
        skill_id="fulong",
        lineage="法",
        tier="灵阶",
        realm_req="结丹",
        seals=tuple("覆勾掌环立拳勾覆"),
        segments=(4, 4),
        origin_tag="《韩非子》审合刑名 · 画地为牢",
        chant="画地为牢名实定，铁券无私锁虬龙。",
    ),
    "离火九转诀": SkillLore(
        name="离火九转诀",
        skill_id="lihuo",
        lineage="道",
        tier="灵阶",
        realm_req="结丹",
        seals=tuple("奇掌拳环立奇勾拳掌"),
        segments=(3, 3, 3),
        origin_tag="《抱朴子·金丹》九转绛宫火候",
        chant="九转绛宫炉火沸，三叠赤炁焚八荒。",
    ),
    "太乙分光剑阵": SkillLore(
        name="太乙分光剑阵",
        skill_id="taiyi",
        lineage="武",
        tier="仙阶",
        realm_req="元婴",
        seals=tuple("剑立掌剑环奇立拳掌剑"),
        segments=(4, 3, 3),
        origin_tag="裴旻剑舞 · 上清剑诀三绝合一",
        chant="一剑分化三千影，十印成时万籁喑。",
    ),
    "九天引雷正法": SkillLore(
        name="九天引雷正法",
        skill_id="jiutian",
        lineage="法",
        tier="仙阶",
        realm_req="元婴",
        seals=tuple("奇勾立拳掌奇覆环剑合"),
        segments=(4, 4, 2),
        origin_tag="《汉律·如律令》天宪雷敕",
        chant="丹书既裂天宪降，急急如律震九霄。",
    ),
    "万象归元印": SkillLore(
        name="万象归元印",
        skill_id="wanxiang",
        lineage="佛",
        tier="仙阶",
        realm_req="化神",
        seals=tuple("环掌覆立勾环拳掌立环"),
        segments=(3, 4, 3),
        origin_tag="《金刚顶经》三密圆融定印",
        chant="万象生灭归圆觉，一印澄明照大千。",
    ),
}

PROTAGONIST = ProtagonistProfile(
    name="沈玄夜",
    courtesy_name="青冥",
    origin="洛阳太常剑器遗孤 · 茅山上清散修",
    weapon="无名青冥剑",
    motto="无兵符以调千军，唯十指残诀问山河。",
)

PROLOGUE_SCENES: Tuple[PrologueScene, ...] = (
    PrologueScene(
        chapter_tag="序折",
        title="洛阳灰",
        lines=(
            "天祐末年，两京化灰，丹书铁券失信于宗庙。",
            "四宗道脉星散江湖，唯十指印诀尚存余温。",
        ),
    ),
    PrologueScene(
        chapter_tag="第一折",
        title="剑冢试印",
        lines=(
            "荒山残碑前，旧剑重鸣。",
            "以剑立掌起手，循序十印，方见青冥本相。",
        ),
    ),
    PrologueScene(
        chapter_tag="终折",
        title="旧律坛",
        lines=(
            "前朝御史台断壁之上，半枚虎符冷光未散。",
            "「既无信义可守，便以铁律锁尽天下。」",
        ),
    ),
)

BOSS_PROFILE = BossProfile(
    name="萧刑",
    title="铁券判官",
    epithet="前朝御史台掌律中丞",
    relic="半枚玄铁虎符 · 残缺丹书铁券",
    lineage="法",
    realm="结丹巅峰 · 半步元婴",
    intro_line="券书山河带砺，终不过一纸空文。便以我手中铁律锁尽天下。",
)

BOSS_PHASE_LINES: Tuple[BossPhaseLine, ...] = (
    BossPhaseLine(
        phase=1,
        label="刑名审度",
        hp_threshold=1.0,
        line="循名责实，差之毫厘，即入死律。",
    ),
    BossPhaseLine(
        phase=2,
        label="铁券焚誓",
        hp_threshold=0.60,
        line="铁券既焚，何须恕死！皆赴吾律！",
    ),
    BossPhaseLine(
        phase=3,
        label="天宪归虚",
        hp_threshold=0.25,
        line="若天道无律，便由我作人间最后一重天宪——接印！",
    ),
)

VICTORY_EPILOGUE = EpilogueData(
    stamp="破律",
    title="虎符既断",
    verse="徒法不足以自行，十指青冥出剑门。",
)

DEFEAT_EPILOGUE = EpilogueData(
    stamp="印碎",
    title="长夜未明",
    verse="指诀未竟而铁律已成，待君重整衣冠再来。",
)
