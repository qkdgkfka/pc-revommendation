"""Kinds of work: how much each part counts for them, and the least that they need."""

WORK_PROFILES = {
    "video_1080p": {
        "label": "FHD 영상 편집",
        "group": "영상 편집",
        "weights": {"gpu": 0.22, "cpu": 0.42, "ram": 0.22, "storage": 0.14},
        "requirements": {"gpu": 35, "cpu": 45, "ram_gb": 16, "storage_tb": 1},
    },
    "video_4k": {
        "label": "4K 영상 편집",
        "group": "영상 편집",
        "weights": {"gpu": 0.32, "cpu": 0.34, "ram": 0.24, "storage": 0.10},
        "requirements": {"gpu": 58, "cpu": 64, "ram_gb": 32, "storage_tb": 2},
    },
    "video_8k": {
        "label": "8K/RAW 영상 편집",
        "group": "영상 편집",
        "weights": {"gpu": 0.36, "cpu": 0.34, "ram": 0.24, "storage": 0.06},
        "requirements": {"gpu": 78, "cpu": 82, "ram_gb": 64, "storage_tb": 2},
    },
    "motion_graphics": {
        "label": "모션그래픽/After Effects",
        "group": "영상 편집",
        "weights": {"gpu": 0.28, "cpu": 0.38, "ram": 0.28, "storage": 0.06},
        "requirements": {"gpu": 55, "cpu": 68, "ram_gb": 32, "storage_tb": 1},
    },
    "graphic_design": {
        "label": "그래픽 디자인",
        "group": "그래픽",
        "weights": {"gpu": 0.24, "cpu": 0.34, "ram": 0.32, "storage": 0.10},
        "requirements": {"gpu": 35, "cpu": 45, "ram_gb": 16, "storage_tb": 1},
    },
    "large_canvas_design": {
        "label": "대형 캔버스/인쇄 디자인",
        "group": "그래픽",
        "weights": {"gpu": 0.24, "cpu": 0.30, "ram": 0.38, "storage": 0.08},
        "requirements": {"gpu": 42, "cpu": 55, "ram_gb": 32, "storage_tb": 1},
    },
    "modeling_3d": {
        "label": "3D 모델링/뷰포트",
        "group": "3D 모델링",
        "weights": {"gpu": 0.46, "cpu": 0.28, "ram": 0.18, "storage": 0.08},
        "requirements": {"gpu": 55, "cpu": 55, "ram_gb": 32, "storage_tb": 1},
    },
    "rendering_3d": {
        "label": "3D 렌더링/GPU 렌더",
        "group": "3D 모델링",
        "weights": {"gpu": 0.58, "cpu": 0.22, "ram": 0.16, "storage": 0.04},
        "requirements": {"gpu": 74, "cpu": 62, "ram_gb": 32, "storage_tb": 1},
    },
    "cad_archviz": {
        "label": "CAD/건축 시각화",
        "group": "3D 모델링",
        "weights": {"gpu": 0.38, "cpu": 0.34, "ram": 0.22, "storage": 0.06},
        "requirements": {"gpu": 55, "cpu": 62, "ram_gb": 32, "storage_tb": 1},
    },
    "music_prod": {
        "label": "음악 제작/DAW",
        "group": "음악/개발",
        "weights": {"gpu": 0.04, "cpu": 0.58, "ram": 0.32, "storage": 0.06},
        "requirements": {"gpu": 15, "cpu": 60, "ram_gb": 32, "storage_tb": 1},
    },
    "coding": {
        "label": "코딩/개발",
        "group": "음악/개발",
        "weights": {"gpu": 0.05, "cpu": 0.52, "ram": 0.34, "storage": 0.09},
        "requirements": {"gpu": 15, "cpu": 55, "ram_gb": 32, "storage_tb": 1},
    },
    "ai_dev": {
        "label": "AI 개발/로컬 추론",
        "group": "AI/개발",
        "weights": {"gpu": 0.62, "cpu": 0.18, "ram": 0.16, "storage": 0.04},
        "requirements": {"gpu": 72, "cpu": 55, "ram_gb": 32, "storage_tb": 1},
    },
}

# Names that earlier versions of the site sent.
WORK_ALIASES = {
    "video_editing": "video_4k",
    "graphic_design_basic": "graphic_design",
    "modeling": "modeling_3d",
    "modeling_3d": "modeling_3d",
    "music": "music_prod",
    "dev": "coding",
}
