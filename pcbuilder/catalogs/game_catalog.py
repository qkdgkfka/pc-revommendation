"""The games of the site, and what each of them demands of a computer."""
from .game_catalog_additions import ADDITIONAL_FPS_PROFILES, ADDITIONAL_GAMES
from .game_catalog_extended import EXTENDED_FPS_PROFILES, EXTENDED_GAMES

GAME_OPTIONS = [
    {"id": "dota2", "label": "도타 2", "category": "fps", "group": "FPS / 경쟁형", "genre": "moba"},
    {"id": "f1_24", "label": "F1 24", "category": "game", "group": "일반 게임", "genre": "sim"},
    {"id": "the_last_of_us1", "label": "더 라스트 오브 어스 파트 I", "category": "aaa", "group": "AAA / GOTY", "genre": "aaa"},
    {"id": "spider_man2", "label": "마블 스파이더맨 2", "category": "openworld", "group": "오픈월드", "genre": "openworld"},
    {"id": "ratchet_clank", "label": "라쳇 앤 클랭크: 리프트 어파트", "category": "aaa", "group": "AAA / GOTY", "genre": "aaa"},
    {"id": "space_marine2", "label": "워해머 40,000: 스페이스 마린 2", "category": "aaa", "group": "AAA / GOTY", "genre": "aaa"},
    {"id": "expedition33", "label": "클레르 옵스퀴르: 33 원정대", "category": "aaa", "group": "AAA / GOTY", "genre": "rpg"},

    {"id": "valorant", "label": "발로란트", "group": "FPS / 경쟁형", "category": "fps", "genre": "fps"},
    {"id": "csgo2", "label": "CS2", "group": "FPS / 경쟁형", "category": "fps", "genre": "fps"},
    {"id": "csgo", "label": "CS:GO", "group": "FPS / 경쟁형", "category": "fps", "genre": "fps"},
    {"id": "overwatch2", "label": "오버워치 2", "group": "FPS / 경쟁형", "category": "fps", "genre": "fps"},
    {"id": "apex", "label": "에이펙스 레전드", "group": "FPS / 경쟁형", "category": "fps", "genre": "fps"},
    {"id": "rainbow6", "label": "레인보우 식스 시즈", "group": "FPS / 경쟁형", "category": "fps", "genre": "fps"},
    {"id": "pubg", "label": "배틀그라운드", "group": "FPS / 경쟁형", "category": "fps", "genre": "fps"},
    {"id": "cyberpunk2077", "label": "사이버펑크 2077", "group": "AAA / GOTY", "category": "aaa", "genre": "rpg"},
    {"id": "baldurs_gate3", "label": "발더스 게이트 3", "group": "AAA / GOTY", "category": "aaa", "genre": "rpg"},
    {"id": "god_of_war_ragnarok", "label": "갓 오브 워 라그나로크", "group": "AAA / GOTY", "category": "aaa", "genre": "aaa"},
    {"id": "black_myth_wukong", "label": "검은 신화: 오공", "group": "AAA / GOTY", "category": "aaa", "genre": "aaa"},
    {"id": "witcher3", "label": "더 위쳐 3", "group": "오픈월드", "category": "openworld", "genre": "rpg"},
    {"id": "elden_ring", "label": "엘든 링", "group": "오픈월드", "category": "openworld", "genre": "rpg"},
    {"id": "ghost_of_tsushima", "label": "고스트 오브 쓰시마", "group": "오픈월드", "category": "openworld", "genre": "openworld"},
    {"id": "red_dead_redemption2", "label": "레드 데드 리뎀션 2", "group": "오픈월드", "category": "openworld", "genre": "openworld"},
    {"id": "horizon_forbidden_west", "label": "호라이즌 포비든 웨스트", "group": "오픈월드", "category": "openworld", "genre": "openworld"},
    {"id": "hogwarts_legacy", "label": "호그와트 레거시", "group": "오픈월드", "category": "openworld", "genre": "openworld"},
    {"id": "starfield", "label": "스타필드", "group": "오픈월드", "category": "openworld", "genre": "openworld"},
    {"id": "genshin_impact", "label": "원신", "group": "서브컬쳐", "category": "subculture", "genre": "subculture",
     "english_title": "Genshin Impact", "aliases": ["Genshin Impact"]},
    {"id": "wuthering_waves", "label": "명조: 워더링 웨이브", "group": "서브컬쳐", "category": "subculture", "genre": "subculture",
     "english_title": "Wuthering Waves", "aliases": ["Wuthering Waves", "명조"]},
    {"id": "zenless_zone_zero", "label": "젠레스 존 제로", "group": "서브컬쳐", "category": "subculture", "genre": "subculture",
     "english_title": "Zenless Zone Zero", "aliases": ["Zenless Zone Zero", "젠존제", "ZZZ"]},
    {"id": "lostark", "label": "로스트아크", "group": "일반 게임", "category": "game", "genre": "mmo"},
    {"id": "wow", "label": "WoW", "group": "일반 게임", "category": "game", "genre": "mmo"},
    {"id": "ffxiv", "label": "파이널 판타지 XIV", "group": "일반 게임", "category": "game", "genre": "mmo"},
    {"id": "cities_skylines2", "label": "시티즈 스카이라인 2", "group": "일반 게임", "category": "game", "genre": "sim"},
    {"id": "msfs2024", "label": "MS 플라이트 시뮬레이터 2024", "group": "일반 게임", "category": "game", "genre": "sim"},
    {"id": "farming_sim", "label": "파밍 시뮬레이터", "category": "game", "group": "일반 게임", "genre": "sim"},
    {"id": "fortnite", "label": "포트나이트", "group": "FPS / 경쟁형", "category": "fps", "genre": "fps"},
    {"id": "marvel_rivals", "label": "마블 라이벌즈", "group": "FPS / 경쟁형", "category": "fps", "genre": "fps"},
    {"id": "cod_black_ops6", "label": "콜 오브 듀티: 블랙 옵스 6", "group": "FPS / 경쟁형", "category": "fps", "genre": "fps"},
    {"id": "dragons_dogma2", "label": "드래곤즈 도그마 2", "group": "오픈월드", "category": "openworld", "genre": "rpg"},
    {"id": "dying_light2", "label": "다잉 라이트 2", "group": "오픈월드", "category": "openworld", "genre": "openworld"},
    {"id": "resident_evil4", "label": "바이오하자드 RE:4", "group": "AAA / GOTY", "category": "aaa", "genre": "aaa"},
    {"id": "alan_wake2", "label": "앨런 웨이크 2", "group": "AAA / GOTY", "category": "aaa", "genre": "aaa"},
    *ADDITIONAL_GAMES,
    *EXTENDED_GAMES,
]

# How fast each game runs at a resolution relative to the index of a graphics card, how much the processor counts, the
# frame rate that a processor allows, and the 1% low relative to the average.
GAME_FPS_PROFILES = {
    "valorant": {"scale":{"1080":2.55,"1440":2.35,"2160":2.05}, "cpu_weight":0.58, "cpu_cap":{"1080":620,"1440":560,"2160":500}, "low1":0.86},
    "csgo2": {"scale":{"1080":2.05,"1440":1.85,"2160":1.55}, "cpu_weight":0.52, "cpu_cap":{"1080":520,"1440":470,"2160":410}, "low1":0.84},
    "cs2": {"scale":{"1080":2.05,"1440":1.85,"2160":1.55}, "cpu_weight":0.52, "cpu_cap":{"1080":520,"1440":470,"2160":410}, "low1":0.84},
    "csgo": {"scale":{"1080":2.50,"1440":2.25,"2160":1.90}, "cpu_weight":0.55, "cpu_cap":{"1080":650,"1440":590,"2160":520}, "low1":0.85},
    "overwatch2": {"scale":{"1080":1.45,"1440":1.35,"2160":1.16}, "cpu_weight":0.34, "cpu_cap":{"1080":410,"1440":360,"2160":300}, "low1":0.82},
    "apex": {"scale":{"1080":1.20,"1440":1.12,"2160":0.96}, "cpu_weight":0.30, "cpu_cap":{"1080":330,"1440":290,"2160":240}, "low1":0.80},
    "rainbow6": {"scale":{"1080":1.70,"1440":1.55,"2160":1.32}, "cpu_weight":0.38, "cpu_cap":{"1080":480,"1440":420,"2160":350}, "low1":0.83},
    "pubg": {"scale":{"1080":1.42,"1440":1.30,"2160":1.08}, "cpu_weight":0.46, "cpu_cap":{"1080":360,"1440":320,"2160":265}, "low1":0.76, "ram_hungry":True},
    "cyberpunk2077": {"scale":{"1080":0.62,"1440":0.60,"2160":0.58}, "cpu_weight":0.10, "cpu_cap":{"1080":210,"1440":185,"2160":155}, "low1":0.76, "ram_hungry":True},
    "witcher3": {"scale":{"1080":0.92,"1440":0.88,"2160":0.82}, "cpu_weight":0.16, "cpu_cap":{"1080":260,"1440":230,"2160":190}, "low1":0.78},
    "elden_ring": {"scale":{"1080":0.82,"1440":0.78,"2160":0.72}, "cpu_weight":0.22, "cpu_cap":{"1080":180,"1440":160,"2160":140}, "low1":0.78},
    "baldurs_gate3": {"scale":{"1080":0.86,"1440":0.82,"2160":0.76}, "cpu_weight":0.28, "cpu_cap":{"1080":220,"1440":195,"2160":165}, "low1":0.76, "ram_hungry":True},
    "ghost_of_tsushima": {"scale":{"1080":0.78,"1440":0.74,"2160":0.68}, "cpu_weight":0.18, "cpu_cap":{"1080":260,"1440":230,"2160":190}, "low1":0.78, "ram_hungry":True},
    "red_dead_redemption2": {"scale":{"1080":0.72,"1440":0.68,"2160":0.62}, "cpu_weight":0.20, "cpu_cap":{"1080":245,"1440":215,"2160":178}, "low1":0.76, "ram_hungry":True},
    "horizon_forbidden_west": {"scale":{"1080":0.66,"1440":0.62,"2160":0.56}, "cpu_weight":0.16, "cpu_cap":{"1080":230,"1440":205,"2160":170}, "low1":0.75, "ram_hungry":True},
    "god_of_war_ragnarok": {"scale":{"1080":0.82,"1440":0.78,"2160":0.70}, "cpu_weight":0.18, "cpu_cap":{"1080":250,"1440":220,"2160":180}, "low1":0.77, "ram_hungry":True},
    "black_myth_wukong": {"scale":{"1080":0.56,"1440":0.52,"2160":0.46}, "cpu_weight":0.14, "cpu_cap":{"1080":210,"1440":185,"2160":150}, "low1":0.72, "ram_hungry":True},
    "hogwarts_legacy": {"scale":{"1080":0.64,"1440":0.60,"2160":0.54}, "cpu_weight":0.24, "cpu_cap":{"1080":220,"1440":195,"2160":160}, "low1":0.70, "ram_hungry":True},
    "starfield": {"scale":{"1080":0.52,"1440":0.49,"2160":0.43}, "cpu_weight":0.40, "cpu_cap":{"1080":150,"1440":130,"2160":105}, "low1":0.68, "ram_hungry":True},
    "genshin_impact": {"scale":{"1080":1.35,"1440":1.20,"2160":1.00}, "cpu_weight":0.24, "cpu_cap":{"1080":240,"1440":210,"2160":180}, "low1":0.82},
    "wuthering_waves": {"scale":{"1080":1.06,"1440":0.96,"2160":0.80}, "cpu_weight":0.30, "cpu_cap":{"1080":260,"1440":225,"2160":185}, "low1":0.78, "ram_hungry":True},
    "zenless_zone_zero": {"scale":{"1080":1.28,"1440":1.14,"2160":0.94}, "cpu_weight":0.24, "cpu_cap":{"1080":260,"1440":225,"2160":185}, "low1":0.82},
    "lostark": {"scale":{"1080":1.28,"1440":1.18,"2160":1.00}, "cpu_weight":0.42, "cpu_cap":{"1080":370,"1440":320,"2160":270}, "low1":0.78},
    "wow": {"scale":{"1080":1.35,"1440":1.24,"2160":1.05}, "cpu_weight":0.48, "cpu_cap":{"1080":360,"1440":310,"2160":260}, "low1":0.76, "ram_hungry":True},
    "ffxiv": {"scale":{"1080":1.16,"1440":1.08,"2160":0.92}, "cpu_weight":0.30, "cpu_cap":{"1080":310,"1440":270,"2160":225}, "low1":0.79},
    "cities_skylines2": {"scale":{"1080":0.45,"1440":0.42,"2160":0.38}, "cpu_weight":0.50, "cpu_cap":{"1080":110,"1440":95,"2160":78}, "low1":0.70, "ram_hungry":True},
    "msfs2024": {"scale":{"1080":0.42,"1440":0.39,"2160":0.35}, "cpu_weight":0.55, "cpu_cap":{"1080":105,"1440":90,"2160":75}, "low1":0.68, "ram_hungry":True},
    "farming_sim": {"scale":{"1080":0.92,"1440":0.86,"2160":0.76}, "cpu_weight":0.28, "cpu_cap":{"1080":240,"1440":205,"2160":170}, "low1":0.76},
    "default": {"scale":{"1080":1.00,"1440":0.96,"2160":0.90}, "cpu_weight":0.24, "cpu_cap":{"1080":260,"1440":230,"2160":190}, "low1":0.78},
}

GAME_FPS_PROFILES.update(ADDITIONAL_FPS_PROFILES)
GAME_FPS_PROFILES.update(EXTENDED_FPS_PROFILES)
# The server and the offline holdout evaluator must share the same game settings.
GAME_FPS_PROFILES.update({
    game: {**GAME_FPS_PROFILES["default"], "cpu_weight": cpu_weight, "low1": low1, "ram_hungry": True}
    for game, cpu_weight, low1 in (
        ("fortnite", .48, .76), ("marvel_rivals", .40, .74),
        ("cod_black_ops6", .32, .76), ("dragons_dogma2", .55, .68),
        ("dying_light2", .22, .76), ("resident_evil4", .20, .78), ("alan_wake2", .16, .72),
    )
})
