"""The services under one name, for tests that cover several modules of the backend."""
from market_catalog import remember_products, saved_products
from pcbuilder.catalog import catalog_response
from pcbuilder.database import (
    _ensure_db_connection,
    db_lookup_price,
    db_lookup_price_info,
    store_danawa_price,
)
from pcbuilder.fps import (
    attach_graphics_modes,
    estimate_fps_bundle,
    fps_estimate_response,
    resolve_fps_part,
)
from pcbuilder.fps_model import db_lookup_benchmarks
from pcbuilder.games import game_frame_cap, normalized_game_key, target_fps_for_game
from pcbuilder.listing_parser import (
    parse_compuzone_browse_products,
    parse_danawa_browse_products,
    performance_reference_for_danawa_product,
)
from pcbuilder.part_images import resolve_part_image_url, saved_part_image_urls, send_part_image
from pcbuilder.plan_value import recompute_plan_total, value_metrics
from pcbuilder.pricing import price_lookup_response, resolve_recommendation_price_cache, summarize_part
from pcbuilder.product_browser import market_products_response
from pcbuilder.quote_rules import (
    danawa_category_matches,
    danawa_name_rejected,
    market_component_name_valid,
)
from pcbuilder.recommendation import (
    CandidateEvaluationCache,
    RecommendationRequest,
    build_tier_candidates,
    cached_part_price,
    complete_recommendation_tiers,
    filter_compatible_mb,
    filter_compatible_ram,
    is_desktop_cpu,
    is_recommendable_gpu,
    recommend,
    recommended_psu_watt,
    score_cpu,
    score_gpu,
    select_ordered_tier_plans,
    tier_budget_for_user,
    tier_component_pools,
    tier_upgrade_quality,
    verified_recommendation_inventory,
)
from pcbuilder.retail import (
    _market_fetch_html,
    fetch_market_top_product,
    market_source_page,
    saved_market_page,
)
from pcbuilder.runtime import (
    IMAGE_URL_CACHE,
    MARKET_BROWSE_CACHE,
    MARKET_SEARCH_CACHE,
    RECOMMENDATION_CACHE,
)
from product_images import fetch_product_image, fetch_product_page_image
from product_metadata import canonical_name, compatible_price_name, gpu_search_metadata
from server_catalogs import CATALOGS, CPU_CATALOG, GAME_OPTIONS, GPU_CATALOG, MB_CATALOG
