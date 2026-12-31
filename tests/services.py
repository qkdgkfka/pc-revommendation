"""The services under one name, for tests that cover several modules of the backend."""

from pcbuilder.catalogs.game_catalog import GAME_OPTIONS
from pcbuilder.catalogs.part_catalog import CATALOGS, CPU_CATALOG, GPU_CATALOG, MB_CATALOG
from pcbuilder.hardware.power_requirements import recommended_psu_watt
from pcbuilder.performance.fps import (
    attach_graphics_modes,
    estimate_fps_bundle,
    fps_estimate_response,
    resolve_fps_part,
)
from pcbuilder.performance.fps_model import db_lookup_benchmarks
from pcbuilder.performance.games import game_frame_cap, normalized_game_key, target_fps_for_game
from pcbuilder.performance.value import value_metrics
from pcbuilder.prices.database import _ensure_db_connection, db_lookup_price, db_lookup_price_info, store_danawa_price
from pcbuilder.prices.pricing import (
    part_price,
    price_lookup_response,
    resolve_recommendation_price_cache,
    summarize_part,
)
from pcbuilder.products.graphics_names import gpu_search_metadata
from pcbuilder.products.name_matching import compatible_price_name
from pcbuilder.products.product_images import fetch_product_image, fetch_product_page_image
from pcbuilder.products.product_parsing import canonical_name
from pcbuilder.recommendation.candidates import build_tier_candidates, CandidateEvaluationCache
from pcbuilder.recommendation.inventory import verified_recommendation_inventory
from pcbuilder.recommendation.parts import is_desktop_cpu, is_recommendable_gpu, PartPrices
from pcbuilder.recommendation.plans import recompute_plan_total
from pcbuilder.recommendation.ranking import (
    filter_compatible_mb,
    filter_compatible_ram,
    score_cpu,
    score_gpu,
    tier_component_pools,
)
from pcbuilder.recommendation.request import RecommendationRequest, tier_budget_for_user
from pcbuilder.recommendation.service import recommend
from pcbuilder.recommendation.tiers import (
    complete_recommendation_tiers,
    select_ordered_tier_plans,
    tier_upgrade_quality,
)
from pcbuilder.runtime import IMAGE_URL_CACHE, MARKET_BROWSE_CACHE, MARKET_SEARCH_CACHE, RECOMMENDATION_CACHE
from pcbuilder.shops.listing_parser import (
    parse_compuzone_browse_products,
    parse_danawa_browse_products,
    performance_reference_for_danawa_product,
)
from pcbuilder.shops.market_catalog import remember_products, saved_products
from pcbuilder.shops.product_browser import market_products_response
from pcbuilder.shops.quote_rules import danawa_category_matches, danawa_name_rejected, market_component_name_valid
from pcbuilder.shops.retail import _market_fetch_html, fetch_market_top_product, market_source_page, saved_market_page
from pcbuilder.web.catalog import catalog_response
from pcbuilder.web.part_images import resolve_part_image_url, saved_part_image_urls, send_part_image
