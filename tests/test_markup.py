"""The page reader against broken and hostile markup, as a compromised shop could send it."""
import time
import unittest

from unittest.mock import patch

from backend_patch import patch_saved_products
from pcbuilder.common.markup import MAX_DEPTH, opening_tag, read_all, read_element
from pcbuilder.runtime import MARKET_BROWSE_CACHE
from pcbuilder.shops import retail
from pcbuilder.shops.retailer_pages import MAX_ENTRIES, read_compuzone_page, read_danawa_page

SEARCH_URL = 'https://search.danawa.com/?query=x'


def compuzone_row(code, *, extra='', price='69,000'):
    return f'''<li class="li-obj" id="li-pno-{code}">
        <a class="prd_info_name prdTxt" href="../product/product_detail.htm?ProductNo={code}&MediumDivNo=1014">Memory {code}</a>
        {extra}<div class="prd_price" data-price="{price}"></div></li>'''


class ReaderTests(unittest.TestCase):
    def test_reads_text_attributes_and_nesting(self):
        element = read_element('''<li id=one><a href="/x?a=1&amp;b=2" TITLE='A "B"'>First <b>part</b></a><img src=/p.jpg><p>Second</p></li>rest''')
        link, image = element.first('a'), element.first('img')
        self.assertEqual('one', element.attribute('id'))
        self.assertEqual(('/x?a=1&b=2', 'A "B"'), (link.attribute('href'), link.attribute('title')))
        self.assertEqual('First part', link.text())
        self.assertEqual('First partSecond', element.text())
        self.assertEqual(['a', 'b', 'img', 'p'], [part.tag for part in element.inside()])
        self.assertIs(element, image.parent)

    def test_unquoted_values_keep_their_equals_signs(self):
        self.assertEqual('/detail?ProductNo=7&x=1', read_element('<a href=/detail?ProductNo=7&x=1>x</a>').attribute('href'))

    def test_stray_quote_ends_with_its_tag_like_in_a_browser(self):
        element = read_element('''<li><i class='note' style=max-width:360px;'>New</i><div class="price" data-price="5"></div></li>''')
        self.assertEqual(['i', 'div'], [part.tag for part in element.inside()])
        self.assertEqual('5', element.first('div', 'price').attribute('data-price'))
        self.assertEqual('note', element.first('i').attribute('class'))

    def test_unclosed_and_misplaced_tags_do_not_hide_what_follows(self):
        element = read_element('<li><b>one</i></span><p>two<div class="end">three</div></li><li>four</li>')
        self.assertEqual('three', element.first('div', 'end').text())
        self.assertEqual('onetwothree', element.text())

    def test_comments_are_not_content(self):
        self.assertEqual('one two', read_element('<li>one <!-- <b>x</b> -->two</li>').text())
        self.assertEqual('one <!-- two', read_element('<li>one <!-- two</li>').text())

    def test_unclosed_entry_never_takes_over_its_neighbour(self):
        first, second = read_all('<li id="p1">one<li id="p2">two</li>', opening_tag('li', 'id', 'p'))
        self.assertEqual(('one', 'two'), (first.text(), second.text()))

    def test_extreme_nesting_is_refused(self):
        self.assertEqual('x', read_element('<b>' * MAX_DEPTH + 'x').text())
        with self.assertRaises(ValueError):
            read_element('<b>' * (MAX_DEPTH + 1) + 'x')

    def test_time_grows_only_linearly_with_hostile_markup(self):
        for fragment in ('<a ', '<a href="', "<a x='", '''"'="<a =''', "'='<a ='", '<a =""x=">', '<li id="li-pno-1', '<!--', '<b></i>'):
            with self.subTest(fragment=fragment):
                html = '<li id="li-pno-1">' + fragment * (400_000 // len(fragment))
                started = time.process_time()
                for reader in (lambda: read_compuzone_page(html), lambda: read_danawa_page(html, SEARCH_URL)):
                    try:
                        reader()
                    except ValueError:
                        pass  # Refusing the page is as good as reading it.
                self.assertLess(time.process_time() - started, 5)


class RetailerPageLimitTests(unittest.TestCase):
    def setUp(self):
        MARKET_BROWSE_CACHE.clear()
        self.addCleanup(MARKET_BROWSE_CACHE.clear)

    def test_stray_quotes_in_a_row_do_not_cost_its_price(self):
        note = "<span class='tag' style='color: #135EBA;'>In store<i class='note' style=max-width:360px;'>Buy here</i></span>"
        page = read_compuzone_page(compuzone_row(1, extra=note) + compuzone_row(2))
        self.assertEqual([('1', 69000), ('2', 69000)], [(product.code, product.price) for product in page.products])

    def test_a_page_cannot_list_more_products_than_any_shop_does(self):
        page = read_compuzone_page(''.join(map(compuzone_row, range(1, MAX_ENTRIES + 50))))
        self.assertEqual(MAX_ENTRIES, len(page.products))

    def test_overlong_numbers_are_no_price(self):
        page = read_compuzone_page(compuzone_row(1, price='9' * 5000) + compuzone_row(2))
        self.assertEqual(['2'], [product.code for product in page.products])

    def test_a_page_that_cannot_be_read_counts_as_an_outage(self):
        nested = compuzone_row(1, extra='<b>' * (MAX_DEPTH + 1))
        with patch.object(retail, '_market_fetch_html', return_value=nested), \
                patch_saved_products(), \
                self.assertLogs('pcbuilder.shops.retail', 'WARNING'):
            page = retail.market_source_page('ram', '', 1, 20, 'compuzone', persist=False)
        self.assertEqual(('unavailable', []), (page['status'], page['items']))


if __name__ == '__main__':
    unittest.main()
