"""The live search and the offline crawler must choose the same offer from a result page."""
import unittest

from backend_patch import patch_backend, patch_saved_products
import crawl_data as crawler
from pcbuilder.shops.retailer_pages import read_danawa_page
import services as server

SEARCH_URL = "https://prod.danawa.com/"


class RetailerParserRegressionTests(unittest.TestCase):
    def setUp(self):
        for cache in (server.MARKET_BROWSE_CACHE, server.MARKET_SEARCH_CACHE):
            cache.clear()
            self.addCleanup(cache.clear)
        for replaced in (patch_backend(server, "remember_products"), patch_saved_products()):
            replaced.start()
            self.addCleanup(replaced.stop)

    def live_offer(self, html, query, part_type):
        with patch_backend(server, "_market_fetch_html", return_value=html.replace('href="/', f'href="{SEARCH_URL}')):
            return server.fetch_market_top_product(query, part_type, source="danawa")

    def test_live_search_and_crawler_choose_the_cheapest_valid_product(self):
        html = """
        <li class="prod_item"><p class="prod_name"><a href="/info/?pcode=101">FSP Hydro 750W</a></p>
          <input id="productItem_categoryInfo_101" value="파워">
          <input id="min_price_101" value="120000"></li>
        <li class="prod_item"><p class="prod_name"><a href="/info/?pcode=102">FSP Hydro 750W</a></p>
          <input id="productItem_categoryInfo_102" value="파워">
          <p class="price_sect"><strong>100,000</strong>원</p></li>
        """
        rows = {"live search": self.live_offer(html, "FSP Hydro 750W", "psu")}
        for soup in (crawler.BeautifulSoup, None):
            with patch_backend(crawler, "BeautifulSoup", soup):
                rows[f"crawler with {soup}"] = crawler.parse_danawa_top_product(html, SEARCH_URL, "FSP Hydro 750W", "psu")
        for reader, row in rows.items():
            with self.subTest(reader=reader):
                self.assertEqual("FSP Hydro 750W", row["name"])
                self.assertEqual(100000, row["price"])
                self.assertEqual("https://prod.danawa.com/info/?pcode=102", row["url"])

    def test_missing_price_does_not_borrow_from_the_next_product(self):
        html = """
        <li id="productItem_101"><p class="prod_name"><a href="/info/?pcode=101">FSP Hydro 750W</a></p></li>
        <li id="productItem_102"><p class="prod_name"><a href="/info/?pcode=102">FSP Hydro 750W</a></p>
          <input id="min_price_102" value="100000"></li>
        """
        row = crawler.parse_danawa_top_product_regex(html, SEARCH_URL, "FSP Hydro 750W", "psu")
        self.assertEqual("https://prod.danawa.com/info/?pcode=102", row["url"])
        prices = {product.url: product.price for product in read_danawa_page(html, SEARCH_URL).products}
        self.assertEqual(100000, prices["https://prod.danawa.com/info/?pcode=102"])
        self.assertFalse(prices.get("https://prod.danawa.com/info/?pcode=101"))


if __name__ == "__main__":
    unittest.main()
