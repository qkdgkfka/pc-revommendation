"""Additional popular/benchmark games, with explicitly unmeasured workload priors.

Selection sources are not FPS evidence. No entry here creates a benchmark row,
native RT result, graphics-feature support claim, or measured 1% Low.
"""

SELECTION_SOURCES = {
    'steam': 'https://store.steampowered.com/charts/mostplayed',
    'gpu_review': 'https://www.techspot.com/review/2947-nvidia-geforce-rtx-5080/',
    'kcd_review': 'https://www.techspot.com/review/2952-kingdom-come-deliverance-2-benchmark/',
    'intel_suite': 'https://download.intel.com/newsroom/2024/client-computing/Intel-Core-Ultra-Series-2-Media-Deck.pdf',
    'riot': 'https://www.leagueoflegends.com/en-sg/how-to-play/',
    'hoyoverse': 'https://hsr.hoyoverse.com/',
    'steam_store': 'https://store.steampowered.com/',
    'new_subculture_games': 'https://zdnet.co.kr/view/?no=20261217095410',
}

# Store IDs also drive the existing artwork collector; aliases refer to the
# exact PC edition (GTA V Legacy is deliberately distinct from Enhanced).
_GAMES = [
    ('rust', '러스트', 'Rust', 'openworld', 'openworld', 252490, 'steam', ['러스트', 'rust']),
    ('palworld', '팰월드', 'Palworld', 'openworld', 'openworld', 1623730, 'steam', ['팔월드']),
    ('helldivers2', '헬다이버즈 2', 'HELLDIVERS 2', 'fps', 'fps', 553850, 'steam', ['헬다이버2', '헬다이버즈2']),
    ('diablo4', '디아블로 IV', 'Diablo IV', 'rpg', 'game', 2344520, 'steam', ['디아블로4', '디아4', 'Diablo 4']),
    ('path_of_exile2', '패스 오브 엑자일 2', 'Path of Exile 2', 'rpg', 'game', 2694490, 'steam', ['POE2', 'POE 2', '패오엑2']),
    ('monster_hunter_wilds', '몬스터 헌터 와일즈', 'Monster Hunter Wilds', 'rpg', 'openworld', 2246340, 'steam', ['몬헌 와일즈', '몬헌와일즈']),
    ('valheim', '발헤임', 'Valheim', 'openworld', 'openworld', 892970, 'steam', []),
    ('warframe', '워프레임', 'Warframe', 'fps', 'fps', 230410, 'steam', []),
    ('gta5_legacy', 'GTA V 레거시', 'Grand Theft Auto V Legacy', 'openworld', 'openworld', 271590, 'steam', ['GTA V', 'GTA5', 'GTA 5 Legacy']),
    ('total_war_warhammer3', '토탈 워: 워해머 III', 'Total War: WARHAMMER III', 'sim', 'game', 1142710, 'steam', ['토탈워 워해머3', '워해머3', 'Total War Warhammer 3']),
    ('civilization6', '시드 마이어의 문명 VI', "Sid Meier's Civilization VI", 'sim', 'game', 289070, 'steam', ['문명6', '문명 6', 'Civ6', 'Civilization 6']),
    ('destiny2', '데스티니 가디언즈', 'Destiny 2', 'fps', 'fps', 1085660, 'steam', ['데스티니2', '데스티니 2']),
    ('stalker2', '스토커 2: 하트 오브 초르노빌', 'S.T.A.L.K.E.R. 2: Heart of Chornobyl', 'openworld', 'openworld', 1643320, 'gpu_review', ['스토커2', 'STALKER 2', 'Stalker2']),
    ('delta_force', '델타 포스', 'Delta Force', 'fps', 'fps', 2507950, 'gpu_review', ['델타포스']),
    ('jedi_survivor', '스타워즈 제다이: 서바이버', 'STAR WARS Jedi: Survivor', 'aaa', 'aaa', 1774580, 'gpu_review', ['제다이 서바이버', 'Jedi Survivor']),
    ('plague_tale_requiem', '플래그 테일: 레퀴엠', 'A Plague Tale: Requiem', 'aaa', 'aaa', 1182900, 'gpu_review', ['플래그테일 레퀴엠', 'Plague Tale Requiem']),
    ('dragon_age_veilguard', '드래곤 에이지: 베일가드', 'Dragon Age: The Veilguard', 'rpg', 'aaa', 1845910, 'gpu_review', ['드래곤에이지 베일가드', 'Dragon Age Veilguard']),
    ('war_thunder', '워 썬더', 'War Thunder', 'sim', 'fps', 236390, 'gpu_review', ['워썬더']),
    ('spider_man_remastered', '마블 스파이더맨 리마스터', "Marvel's Spider-Man Remastered", 'openworld', 'openworld', 1817070, 'gpu_review', ['스파이더맨 리마스터', 'Spider-Man Remastered']),
    ('kingdom_come_deliverance2', '킹덤 컴: 딜리버런스 II', 'Kingdom Come: Deliverance II', 'rpg', 'openworld', 1771300, 'kcd_review', ['킹덤컴2', '킹덤 컴 2', 'KCD2', 'Kingdom Come Deliverance 2']),
    ('league_of_legends', '리그 오브 레전드', 'League of Legends', 'moba', 'fps', None, 'riot', ['롤', 'LoL', '리그오브레전드']),
    ('forza_horizon5', '포르자 호라이즌 5', 'Forza Horizon 5', 'sim', 'game', 1551360, 'intel_suite', ['포르자5', '포르자 호라이즌5', 'FH5']),
    ('shadow_of_tomb_raider', '섀도 오브 더 툼 레이더', 'Shadow of the Tomb Raider', 'aaa', 'aaa', 750920, 'intel_suite', ['섀도 오브 툼레이더', '쉐도우 오브 툼레이더', 'SOTTR']),
    ('control', '컨트롤', 'Control Ultimate Edition', 'aaa', 'aaa', 870780, 'intel_suite', ['Control']),
    ('honkai_star_rail', '붕괴: 스타레일', 'Honkai: Star Rail', 'subculture', 'subculture', None, 'hoyoverse', ['스타레일', '붕괴 스타레일', '붕스', 'HSR']),
    ('arknights_endfield', '명일방주: 엔드필드', 'Arknights: Endfield', 'subculture', 'subculture', 4732690, 'steam_store', ['엔드필드', '명일방주 엔드필드', 'Endfield']),
    ('neverness_to_everness', '이환', 'Neverness to Everness', 'subculture', 'subculture', 4508340, 'steam_store', ['NTE', '이환 NTE']),
    ('silver_palace', '실버 팰리스', 'Silver Palace', 'subculture', 'subculture', None, 'new_subculture_games', ['실버팰리스']),
    ('azur_promilia', '아주르 프로밀리아', 'Azur Promilia', 'subculture', 'subculture', None, 'new_subculture_games', ['아주르프로밀리아']),
    ('infinity_nikki', '인피니티 니키', 'Infinity Nikki', 'subculture', 'subculture', 3164330, 'steam_store', ['인피니티니키', '니키']),
    ('duet_night_abyss', '듀엣 나이트 어비스', 'Duet Night Abyss', 'subculture', 'subculture', 3950020, 'steam_store', ['듀엣나이트어비스', 'DNA']),
    ('seven_deadly_sins_origin', '일곱 개의 대죄: Origin', 'The Seven Deadly Sins: Origin', 'subculture', 'subculture', 3679080, 'steam_store', ['일곱 개의 대죄 오리진', '일곱개의 대죄 오리진', '칠대죄 오리진']),
]

GROUPS = {'fps': 'FPS / 경쟁형', 'aaa': 'AAA / GOTY', 'openworld': '오픈월드',
          'subculture': '서브컬쳐', 'game': '일반 게임'}
ADDITIONAL_GAMES = [dict(id=key, label=label, english_title=title, genre=genre, category=category,
                         group=GROUPS[category], steam_app_id=app_id, aliases=[title, *aliases],
                         selection_source=SELECTION_SOURCES[source])
                    for key, label, title, genre, category, app_id, source, aliases in _GAMES]


def workload_prior(scale, cpu_weight, cpu_cap, low1, ram_hungry=False):
    return dict(scale=dict(zip(('1080', '1440', '2160'), scale)), cpu_weight=cpu_weight,
                cpu_cap=dict(zip(('1080', '1440', '2160'), cpu_cap)), low1=low1,
                ram_hungry=ram_hungry, model_basis='unmeasured_workload_prior')


# Explicit heuristic priors: CPU-heavy simulations/multiplayer worlds differ
# from GPU-heavy single-player titles. They are not benchmark-derived numbers;
# the shared engine reports low confidence/±40% allowance without observations.
ADDITIONAL_FPS_PROFILES = {
    'rust': workload_prior((1.02, .94, .80), .52, (225, 205, 175), .66, True),
    'palworld': workload_prior((.86, .80, .68), .36, (205, 180, 150), .70, True),
    'helldivers2': workload_prior((.92, .85, .72), .46, (190, 170, 145), .72, True),
    'diablo4': workload_prior((1.46, 1.35, 1.14), .28, (300, 270, 225), .78, True),
    'path_of_exile2': workload_prior((.95, .88, .74), .46, (205, 185, 155), .66, True),
    'monster_hunter_wilds': workload_prior((.52, .48, .40), .50, (125, 115, 95), .65, True),
    'valheim': workload_prior((1.08, .99, .85), .50, (235, 210, 175), .68, True),
    'warframe': workload_prior((2.18, 2.02, 1.70), .26, (430, 385, 325), .82),
    'gta5_legacy': workload_prior((1.65, 1.49, 1.22), .42, (230, 210, 180), .76),
    'total_war_warhammer3': workload_prior((.90, .80, .66), .56, (155, 140, 118), .70, True),
    'civilization6': workload_prior((1.70, 1.56, 1.32), .58, (235, 210, 175), .74),
    'destiny2': workload_prior((1.72, 1.58, 1.30), .40, (285, 255, 210), .78),
    'stalker2': workload_prior((.52, .49, .43), .52, (145, 128, 108), .64, True),
    'delta_force': workload_prior((1.72, 1.59, 1.32), .44, (340, 300, 245), .76, True),
    'jedi_survivor': workload_prior((.80, .74, .64), .42, (170, 155, 130), .67, True),
    'plague_tale_requiem': workload_prior((.77, .72, .62), .24, (225, 200, 165), .74, True),
    'dragon_age_veilguard': workload_prior((.69, .63, .52), .30, (200, 175, 145), .73, True),
    'war_thunder': workload_prior((2.32, 2.18, 1.88), .36, (430, 380, 320), .82),
    'spider_man_remastered': workload_prior((1.18, 1.08, .91), .44, (250, 220, 185), .75, True),
    'kingdom_come_deliverance2': workload_prior((.84, .77, .63), .46, (210, 185, 150), .70, True),
    'league_of_legends': workload_prior((3.10, 2.86, 2.40), .62, (540, 480, 400), .80),
    'forza_horizon5': workload_prior((1.34, 1.22, 1.02), .28, (300, 265, 220), .82),
    'shadow_of_tomb_raider': workload_prior((1.49, 1.35, 1.12), .30, (320, 285, 235), .80),
    'control': workload_prior((1.08, 1.00, .86), .18, (280, 250, 210), .77),
    'honkai_star_rail': workload_prior((1.70, 1.52, 1.26), .22, (240, 215, 180), .80),
    'arknights_endfield': workload_prior((1.35, 1.20, .96), .32, (215, 195, 165), .72),
    'neverness_to_everness': workload_prior((.80, .74, .62), .40, (185, 165, 140), .66, True),
    'silver_palace': workload_prior((.85, .79, .70), .48, (175, 160, 135), .55, True),
    'azur_promilia': workload_prior((1.10, 1.00, .82), .46, (185, 165, 140), .58),
    'infinity_nikki': workload_prior((.95, .87, .72), .36, (190, 170, 145), .70, True),
    'duet_night_abyss': workload_prior((1.25, 1.13, .94), .30, (225, 200, 170), .76),
    'seven_deadly_sins_origin': workload_prior((.88, .81, .67), .38, (185, 165, 140), .70, True),
}
