import unittest
from unittest.mock import patch

from backend_patch import patch_backend, patch_saved_products
from pcbuilder.common.cache import MemoryCache
from pcbuilder.products.graphics_names import gpu_maker_normalize
from pcbuilder.products.product_filters import facets, FIELDS, matches_specs, normalize_specs
from pcbuilder.products.product_search import product_matches_query
from pcbuilder.products.product_specs import with_stated_facts
from pcbuilder.shops import product_browser
from pcbuilder.shops.quote_rules import market_component_name_valid
from pcbuilder.web import catalog
import services as s

class ProductFilterTests(unittest.TestCase):
    def test_representative_combinations_and_unknowns(self):
        examples=[
          ('cpu','Intel Core i5-14600KF','소켓1700 / DDR5, DDR4 / 14코어 / 20스레드', {'platform':['Intel'],'socket':['LGA1700'],'cpu_family':['Core i5']}),
          ('mb','ASUS TUF GAMING B650-PLUS','AMD AM5 / B650 / DDR5 / ATX / PCIe 4.0 x16', {'platform':['AMD'],'socket':['AM5'],'chipset':['B650'],'memory_type':['DDR5'],'form_factor':['ATX']}),
          ('ram','G.SKILL DDR5-6000 CL30 32GB (16GB×2)','PC용 / 1.35V / RGB / 화이트', {'memory_type':['DDR5'],'capacity_gb':['32'],'speed':['6000'],'cl':['30']}),
          ('storage','Samsung SSD 2TB M.2 2280','PCIe 4.0 x4 / NVMe 1.4 / TLC / 3D NAND / 읽기: 7,000MB/s / 쓰기: 6,500MB/s', {'form_factor':['M.2 2280'],'interface':['PCIe 4.0 x4'],'protocol':['NVMe'],'capacity_gb':['2000'],'nand':['TLC']}),
          ('psu','Seasonic 850W ATX 3.1','ATX 파워 / 80 PLUS Gold / Full Modular / 12V-2x6', {'form_factor':['ATX'],'watt_range':['800–899W'],'rating':['Gold'],'modular':['Full']}),
          ('hdd','Seagate NAS HDD 8TB','NAS용(3.5인치) / SATA3 / 7,200 RPM / 캐시: 256MB', {'usage':['NAS'],'capacity_gb':['8000'],'rpm':['7200']}),
        ]
        for kind,name,spec,filters in examples:
            with self.subTest(kind=kind):
                data=normalize_specs({'name':name,'spec_text':spec},kind)
                self.assertTrue(matches_specs(data,filters),data)
                self.assertFalse(matches_specs({},filters))
        ram=normalize_specs({'name':examples[2][1],'spec_text':examples[2][2]},'ram')
        self.assertEqual('16GB × 2',ram['kit'])
        self.assertFalse(matches_specs(ram,{'capacity_gb':['16']}))

    def test_one_of_several_values_is_enough_and_a_missing_one_never_matches(self):
        cpu = {'memory_type': ('DDR5', 'DDR4'), 'socket': 'LGA1700'}
        self.assertTrue(matches_specs(cpu, {'memory_type': ['DDR4'], 'socket': ['AM5', 'LGA1700']}))
        self.assertFalse(matches_specs(cpu, {'memory_type': ['DDR3']}))
        self.assertFalse(matches_specs(cpu, {'cores': ['8']}))
        # Products say "NVMe 1.4" or "NVMe 2.0"; the filter asks for either.
        self.assertTrue(matches_specs({'protocol': 'NVMe 1.4'}, {'protocol': ['NVMe']}))

    def test_no_guessed_specs_or_unrelated_pcie(self):
        board=normalize_specs({'name':'ASUS B650M','spec_text':'M-ATX / M.2 PCIe 5.0 / DDR5'},'mb')
        self.assertEqual('M-ATX',board['form_factor'])
        self.assertNotIn('pcie_x16',board)
        self.assertNotIn('socket',board)
        self.assertNotIn('led',normalize_specs({'name':'Samsung DDR5 16GB'},'ram'))
        self.assertNotIn('rating',normalize_specs({'name':'PSU Cybenetics Gold 850W'},'psu'))
        self.assertNotIn('capacity_gb',normalize_specs({'name':'SSD M.2','spec_text':'500GB / 1TB / 2TB'},'storage'))

    def test_how_retailers_write_each_specification(self):
        def specs(kind, name, spec='', **fields):
            return normalize_specs({'name': name, 'spec_text': spec, **fields}, kind)

        ssd = specs('storage', '삼성전자 테스트 SSD 1TB',
                    'M.2 (2280) / PCIe4.0x4 / 순차읽기 : 7,450MB/s / 순차쓰기 : 6,900MB/s')
        self.assertEqual(('Samsung', 'M.2 2280', 'PCIe 4.0 x4', '7,000–9,999', '3,000–6,999'), tuple(
            ssd[key] for key in ('manufacturer', 'form_factor', 'interface', 'read_range', 'write_range')))
        self.assertNotIn('read_range', specs('storage', 'unknown', tier='low'))
        self.assertNotIn('protocol', specs('storage', 'SSD M.2 SATA 1TB'))
        for name in ('SSD 2.5 SATA3', 'SSD SATA6Gb/s'):
            self.assertEqual('SATA III', specs('storage', name)['interface'])
        self.assertEqual('PCIe 4.0 x4', specs('storage', 'SSD', 'M.2 / PCIeGen4 x4')['interface'])

        ram = specs('ram', 'CORSAIR DDR4 RGB WHITE (32GB)')
        self.assertEqual((('DDR4',), 'White', 'yes'), (ram['memory_type'], ram['color'], ram['led']))
        self.assertEqual('no', specs('ram', 'DDR5', 'LED : 미포함')['led'])

        psu = specs('psu', '700W 80PLUS실버 ATX3.1')
        self.assertEqual(('Silver', '700–799W', '3.1'), (psu['rating'], psu['watt_range'], psu['atx_version']))
        self.assertEqual('Titanium', specs('psu', 'PSU', '80 PLUS 티타늄')['rating'])
        self.assertNotIn('rating', specs('psu', 'PSU', 'ETA인증 : GOLD / LAMBDA인증 : STANDARD'))
        self.assertEqual('Full', specs('psu', '850W 풀모듈러 ATX3.1')['modular'])
        self.assertNotIn('atx_version', specs('psu', 'ATX 파워', '깊이 : 13.0cm'))
        self.assertEqual('3.1', specs('psu', 'ATX 파워', atx_version='3.1')['atx_version'])
        self.assertEqual('850', specs('psu', 'darkFlash 850W', watt=1199)['watt'])

        board = specs('mb', '인텔 보드', '인텔(소켓1700) / DDR4', socket='AM5', ram_type='DDR5')
        self.assertEqual(('LGA1700', ('DDR4',), 'Intel'), (board['socket'], board['memory_type'], board['platform']))
        self.assertEqual('AM3+', specs('cpu', 'AMD CPU', 'AMD(소켓AM3+)')['socket'])

    def test_a_case_is_described_by_the_boards_it_holds(self):
        danawa = normalize_specs({'name': 'DAVEN D7 Mesh 세븐팬 (화이트)', 'brand': 'DAVEN', 'spec_text': (
            'ATX 케이스 / 지원보드규격 : ATX , ATX (후면커넥터) , M-ATX , ITX / 미들타워 / 지원파워규격 : 표준-ATX')}, 'case')
        self.assertEqual({'manufacturer': 'DAVEN', 'boards': ('ATX', 'M-ATX', 'Mini-ITX'), 'largest_board': 'ATX',
                          'size': '미들타워', 'color': 'White'}, danawa)
        compuzone = normalize_specs({'name': '[FRACTAL DESIGN] North XL [빅타워]', 'brand': '[FRACTAL', 'spec_text': (
            'PC케이스(ATX) / 빅타워 / Extended-ATX / 표준-ATX / Micro-ATX / 표준-ITX / 블랙, 화이트 중 선택')}, 'case')
        self.assertEqual(('Fractal Design', ('E-ATX', 'ATX', 'M-ATX', 'Mini-ITX'), '빅타워'),
                         (compuzone['manufacturer'], compuzone['boards'], compuzone['size']))
        self.assertNotIn('color', compuzone)
        small = {'name': '3RSYS R30', 'spec_text': 'M-ATX 케이스 / 지원보드규격 : M-ATX , ITX / 지원파워규격 : 표준-ATX'}
        self.assertEqual('M-ATX', normalize_specs(small, 'case')['largest_board'])
        self.assertNotIn('boards', normalize_specs({'name': '라이저 케이블', 'spec_text': '액세서리'}, 'case'))
        # Saved products were once all read as mATX, because every larger case also holds such a board.
        saved = {'name': 'DAVEN D7', 'form_factor': 'mATX', 'spec_text': '지원보드규격 : ATX , M-ATX'}
        self.assertEqual('ATX', with_stated_facts(saved, 'case')['form_factor'])

    def test_a_licence_is_read_from_the_name_and_not_from_the_shared_description(self):
        for name, licence in (('Microsoft Windows 11 Home (처음사용자용 한글)', '처음사용자용'),
                              ('Microsoft Windows 11 Home (DSP 64bit 한글)', 'DSP(COEM)'),
                              ('한컴오피스 2024 기업용 (2 Copy이상 라이선스)', '라이선스'), ('다크소울 (스팀코드)', None)):
            specs = normalize_specs({'name': name, 'spec_text': '운영체제/처음사용자용(FPP)'}, 'software')
            self.assertEqual(licence, specs.get('license'), name)

    def test_a_socket_is_found_by_its_full_name_however_it_is_written(self):
        board = {'name': 'ASUS PRIME B760M-A D4', 'socket': 'LGA1700'}
        for query in ('LGA1700', 'lga 1700', 'LGA-1700', '소켓1700 에이수스'):
            self.assertTrue(product_matches_query(query, board), query)
        cpu = {'name': 'AMD Ryzen 7 9800X3D', 'socket': 'AM5'}
        for query in ('AM5', '소켓 AM5', '라이젠 am5'):
            self.assertTrue(product_matches_query(query, cpu), query)
        self.assertFalse(product_matches_query('AM4', cpu))
        # The number alone belongs to a processor such as the Ryzen 7 1700.
        self.assertFalse(product_matches_query('1700', board))

    def test_a_graphics_card_belongs_to_its_maker_and_not_to_its_distributor(self):
        for name, maker in (('[SAPPHIRE] 라데온 RX 9070 XT PULSE D6 16GB 이엠텍', 'sapphire'),
                            ('PALIT 지포스 RTX 5070 INFINITY 3 D7 12GB 이엠텍', 'palit'),
                            ('이엠텍 지포스 RTX 5070 MIRACLE WHITE D7 12GB', 'emtek'), ('STCOM 라데온 RX 580', '')):
            self.assertEqual(maker, gpu_maker_normalize(name), name)

    def test_a_maker_has_one_name_however_the_shops_write_it(self):
        for kind, names, maker in (
                ('mb', ('[Colorful] CVN X870E ARK FROZEN V14', 'COLORFUL BATTLE-AX B850M-PLUS'), 'COLORFUL'),
                ('ram', ('[Team Group] T-CREATE DDR5 PC5-48000', 'TeamGroup T-CREATE DDR5-6000', '팀그룹 DDR5'), 'TeamGroup'),
                ('storage', ('[HUAWEI] eKitStor Xtreme 201', '화웨이 eKitStor Xtreme 201'), 'HUAWEI')):
            for name in names:
                self.assertEqual(maker, normalize_specs({'name': name, 'brand': name.split()[0]}, kind)['manufacturer'], name)
        self.assertEqual('Advantech', normalize_specs({'name': 'ADVANTECH ASMB-807', 'brand': 'Antec'}, 'mb')['manufacturer'])
        self.assertNotIn('manufacturer', normalize_specs({'name': '[NVIDA] RTX PRO 5000 Blackwell 72GB'}, 'gpu'))

    def test_the_same_value_is_one_option(self):
        volts = facets('ram', [{'name': 'DDR4 16GB', 'spec_text': spec} for spec in ('1.2V', '1.20V', '1.35V')])
        self.assertEqual({'1.20V', '1.35V'}, {label for group in volts if group['key'] == 'voltage'
                                             for _value, label in group['options']})

    def test_a_transfer_rate_is_not_a_capacity(self):
        msata = {'name': '타무즈 GKX570 mSATA 벌크 (16GB)', 'spec_text': '내장형SSD / SATA3(6Gb/s) / TLC'}
        self.assertEqual('16', normalize_specs(msata, 'storage')['capacity_gb'])
        self.assertNotIn('capacity_gb', normalize_specs({'name': 'WD BLUE HDD', 'spec_text': 'SATA3(6Gb/s)'}, 'hdd'))

    def test_the_makers_of_a_category_come_before_companies_that_also_sell_there(self):
        rows = [{'name': f'{maker} SSD {size}TB'} for maker in ('MSI', 'Transcend') for size in (1, 2, 4)]
        rows += [{'name': '삼성전자 990 PRO'}, {'name': 'Western Digital WD BLACK'}]
        makers = next(group for group in facets('storage', rows) if group['key'] == 'manufacturer')
        self.assertEqual(['Samsung', 'Western Digital'], [value for value, _label in makers['options'][:2]])
        boards = facets('case', [{'name': 'A', 'spec_text': '지원보드규격 : M-ATX , ITX'},
                                 {'name': 'B', 'spec_text': '지원보드규격 : E-ATX , ATX , M-ATX , ITX'}])
        self.assertEqual(['E-ATX', 'ATX', 'M-ATX', 'Mini-ITX'], [value for value, _label in boards[0]['options']])

    def test_every_option_has_a_product_in_the_list(self):
        rows = [{'id': name, 'name': name, 'price': 100000} for name in (
            'AMD 라이젠 스레드리퍼 9960X', 'AMD 라이젠5-2세대 2600X (중고)', 'AMD 라이젠7 9800X3D')]
        with patch_saved_products(rows):
            options = [(group['key'], value) for group in product_browser.facets_with_saved('cpu', ())
                       for value, _label in group['options']]
            listed = product_browser._listable('cpu')
        self.assertEqual(['AMD 라이젠 스레드리퍼 9960X', 'AMD 라이젠7 9800X3D'], [row['name'] for row in listed])
        self.assertTrue(options)
        for key, value in options:
            self.assertTrue(any(matches_specs(row['specs'], {key: [value]}) for row in listed), (key, value))

    def test_tools_and_brackets_for_drives_are_not_drives(self):
        for kind, name in (('hdd', '[디존아이] DZONEI FHC511 PRO HDD복사기'), ('hdd', '[2MONS] 핫스왑베이-3'),
                           ('hdd', '[아마퀘스트] V1-H500 5bay Hot-swap'), ('hdd', '[디존아이] DZP-1200T용 천공핀'),
                           ('storage', '[JOYCOOL] SSD 듀얼 가이드')):
            self.assertFalse(market_component_name_valid(kind, name), name)
        for kind, name in (('hdd', '[SEAGATE] BARRACUDA HDD'), ('storage', '삼성전자 990 PRO 히트싱크 M.2 NVMe (1TB)'),
                           ('cpu', 'AMD 라이젠 스레드리퍼 9960X (멀티팩 정품)')):
            self.assertTrue(market_component_name_valid(kind, name), name)
        self.assertFalse(market_component_name_valid('cpu', 'AMD 라이젠5 5600X (리퍼)'))

    def test_options_read_the_same_in_every_group(self):
        groups = facets('psu', [{'name': 'A 700W 80PLUS실버'}, {'name': 'B 700W 80PLUS골드'}])
        ratings = next(group for group in groups if group['key'] == 'rating')
        self.assertEqual({'Silver', 'Gold'}, {label for _value, label in ratings['options']})
        for kind, fields in FIELDS.items():
            self.assertFalse([label for _key, label in fields if ' · ' in label], kind)

    def test_dependent_chipsets_keep_selected_zero_result_option(self):
        rows=[{'name':'ASUS B650 PLUS','socket':'AM5'},{'name':'MSI B760','socket':'LGA1700'}]
        groups=facets('mb',rows,{'socket':['AM5']})
        chip=next(g for g in groups if g['key']=='chipset')
        self.assertEqual([['B650','B650']],chip['options'])
        groups=facets('mb',rows,{'socket':['AM5'],'chipset':['B760']})
        chip=next(g for g in groups if g['key']=='chipset')
        self.assertEqual(0,chip['counts']['B760'])

    def test_filters_before_pagination_preserve_prices_links_images(self):
        s.MARKET_SEARCH_CACHE.clear()
        rows=[{'id':str(i),'name':'ASUS B650 PLUS','socket':'AM5' if i%2 else 'AM4','spec_text':'DDR5 / ATX', 'url':f'https://prod.danawa.com/info/?pcode={10000+i}', 'image_url':f'https://example.com/{i}.png','price':200000-i,'price_status':'cached'} for i in range(240)]
        empty={'items':[],'has_more':False,'status':'empty','source_url':'','cached':False}
        with patch_saved_products(rows),patch_backend(s,'market_source_page',return_value=empty):
            filters={'socket':['AM5'],'memory_type':['DDR5'],'form_factor':['ATX']}
            a=s.market_products_response('mb',filters=filters,sort='price_asc',source='danawa')
            b=s.market_products_response('mb',filters=filters,sort='price_asc',source='danawa',page=2,cursor=a['cursor'])
        self.assertEqual((50,50),(len(a['items']),len(b['items'])))
        self.assertFalse({r['id'] for r in a['items']} & {r['id'] for r in b['items']})
        allrows=a['items']+b['items']; prices=[r['price'] for r in allrows]
        self.assertEqual(sorted(prices),prices)
        self.assertTrue(all(r['specs']['socket']=='AM5' and r['image_url'] and r['url'] for r in allrows))

    def test_compact_catalog_does_not_send_retail_inventory(self):
        with patch.object(catalog, '_documents', MemoryCache()), \
                patch_saved_products([{'id':'retail-test','name':'ASUS B650','socket':'AM5'}]):
            data=s.catalog_response(compact=True)
        self.assertNotIn('retail-test',{r['id'] for r in data['mbs']})
        self.assertTrue(data['filter_facets']['mb'])

if __name__=='__main__': unittest.main()
