"""PSU recommendations must retain quality and electrical headroom at every budget."""
import copy
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from backend_patch import patch_saved_products
from pcbuilder.catalogs.part_catalog import CATALOGS
from pcbuilder.hardware.power_requirements import (
    cable_fit,
    card_demand,
    cpu_peak_watt,
    power_summary,
    recommended_psu_watt,
    supply_drawback,
    supply_need,
    useful_supplies,
    with_known_cables,
)
from pcbuilder.prices import database
from pcbuilder.recommendation import inventory
from pcbuilder.recommendation.candidates import build_tier_candidates
from pcbuilder.recommendation.ranking import psu_candidates_for
from pcbuilder.shops import product_browser


def part(kind, key):
    return copy.deepcopy(next(p for p in CATALOGS[kind] if p['id'] == key))


def supply(watt, spec_text='', name='시소닉', **fields):
    title = f'{name} {watt}W 80 PLUS 골드'
    return {'id': title, 'name': title, 'watt': watt, 'spec_text': spec_text, **fields}


def card(connector, **fields):
    return {'name': 'graphics card', 'tdp': 200, 'spec_text': f'전원 포트: {connector}' if connector else '', **fields}


class PowerRequirementsTests(unittest.TestCase):
    def setUp(self):
        self.cpu = part('cpu', 'cpu_r5_7600')
        self.gpu = part('gpu', 'gpu_rtx5070')

    def candidates(self, rows):
        need = supply_need(cpu_peak_watt(self.cpu), card_demand(self.gpu))
        return psu_candidates_for(need, rows, lambda psu, kind: psu['price'])

    def test_gold_is_required_even_if_bronze_is_cheaper(self):
        rows = [dict(id='bronze', name='PSU 850W 80 PLUS Bronze', watt=850, price=30000),
                dict(id='gold', name='PSU 850W 80 PLUS Gold', watt=850, price=110000)]
        self.assertEqual(['gold'], [p['id'] for p in self.candidates(rows)])

    def test_unknown_and_unrelated_gold_labels_do_not_qualify(self):
        for name in ('PSU 850W', 'Gold edition 850W', '850W Cybenetics Gold',
                     '850W 80 PLUS Bronze Cybenetics Gold'):
            with self.subTest(name=name):
                self.assertEqual([], self.candidates([dict(name=name, watt=850, price=30000)]))

    def test_gold_platinum_and_titanium_qualify(self):
        for grade in ('Gold', 'Platinum', 'Titanium', '골드', '플래티넘', '플레티넘', '티타늄'):
            with self.subTest(grade=grade):
                self.assertTrue(self.candidates([dict(name=f'PSU 850W 80 PLUS {grade}', watt=850, price=100000)]))

    def test_insufficient_gold_does_not_fall_back_to_bronze(self):
        self.assertEqual([], self.candidates([
            dict(id='small', name='PSU 500W 80 PLUS Gold', watt=500, price=100000),
            dict(id='bronze', name='PSU 1200W 80 PLUS Bronze', watt=1200, price=90000)]))

    def test_gpu_manufacturer_floor_is_applied(self):
        for key, floor in [('gpu_rtx5070', 650), ('gpu_rtx5060ti16', 600),
                           ('gpu_rtx5080', 850), ('gpu_rtx5090', 1000),
                           ('gpu_rx7700xt', 700), ('gpu_rx9070xt', 750)]:
            with self.subTest(gpu=key):
                self.assertGreaterEqual(recommended_psu_watt(self.cpu, part('gpu', key)), floor)

    def test_high_power_cpu_and_gpu_need_more_than_gpu_minimum(self):
        cpu = part('cpu', 'cpu_i9_14900k')
        self.assertEqual(1200, recommended_psu_watt(cpu, part('gpu', 'gpu_rtx5090')))
        self.assertGreaterEqual(recommended_psu_watt(cpu, part('gpu', 'gpu_rtx5080')), 900)

    def test_retail_reference_preserves_power_requirements(self):
        cpu = dict(id='retail-cpu', performance_ref_id='cpu_i9_14900k', tdp=125)
        gpu = dict(id='retail-gpu', performance_ref_id='gpu_rtx5090', tdp=575)
        self.assertEqual(1200, recommended_psu_watt(cpu, gpu))

    def test_explicit_higher_board_power_and_psu_requirement_are_preserved(self):
        gpu = dict(self.gpu, board_power_watt=350, recommended_psu_watt=1000)
        self.assertGreaterEqual(recommended_psu_watt(self.cpu, gpu), 1000)
        cpu = dict(self.cpu, max_power_watt=300)
        self.assertGreaterEqual(recommended_psu_watt(cpu, gpu), 1000)

    def test_product_specific_requirement_in_retail_specs_is_applied(self):
        gpu = dict(self.gpu, spec_text='소비전력: 320W / 권장파워: 850W 이상 / 전원 포트: 16핀')
        self.assertGreaterEqual(recommended_psu_watt(self.cpu, gpu), 850)

    def test_inventory_filters_quality_before_cheapest_per_watt_bucketing(self):
        rows = []
        for index, grade in enumerate(('Bronze', 'Silver', 'Gold')):
            name = f'FSP 850W 80 PLUS {grade}'
            rows.append(dict(id=grade, name=name, product_name=name, watt=850,
                             price=50000 + index * 20000,
                             url=f'https://prod.danawa.com/info/?pcode={90000 + index}',
                             image_url=f'https://img.danuri.io/psu-{index}.jpg',
                             price_source='danawa_live', price_status='verified',
                             price_checked_at=datetime.now(timezone.utc).isoformat()))
        with patch.object(product_browser, 'market_products_response',
                          side_effect=lambda kind, **kw: {'items': rows if kind == 'psu' else []}), \
             patch_saved_products(), \
             patch.object(inventory, 'fetch_product_image', return_value=(b'photo', 'image/jpeg')):
            found = inventory.verified_recommendation_inventory()['psu']
        self.assertEqual(['Gold'], [p['id'] for p in found])

    def test_processor_power_is_the_most_it_may_draw(self):
        for name, fields, watt in [
                ('Core i9-14900K', {'tdp': 125}, 253), ('Core i5-14400F', {'tdp': 65}, 148), ('Ryzen 7 9800X3D', {'tdp': 120}, 162),
                ('Ryzen 5 7600', {'tdp': 65, 'spec_text': 'TDP: 65W / PPT: 88W'}, 88), ('Core i5-10400F', {'tdp': 65}, 155)]:
            with self.subTest(name=name):
                vendor = 'AMD' if 'Ryzen' in name else 'Intel'
                self.assertEqual(watt, cpu_peak_watt({'name': name, 'vendor': vendor, **fields}))


class CableTests(unittest.TestCase):
    def fit(self, connector, psu, **fields):
        return cable_fit(psu, card_demand(card(connector, **fields)).cables).status

    def test_cables_that_a_listing_states(self):
        both, eight = '16핀(12+4) 커넥터: 1개 / PCIe 8핀(6+2): 3개', 'PCIe 8핀(6+2): 2개'
        for connector, psu, status in [
                ('16핀(12V2x6) x1', supply(850, both), 'pass'), ('16핀(12V2x6) x1', supply(850, eight), 'adapter'),
                ('16핀(12V2x6) x1', supply(650, 'PCIe 8핀(6+2): 1개'), 'fail'), ('8핀 x3', supply(850, both), 'pass'),
                ('8핀 x3', supply(850, eight), 'fail'), ('없음', supply(500), 'pass')]:
            with self.subTest(connector=connector, psu=psu['spec_text']):
                self.assertEqual(status, self.fit(connector, psu))

    def test_cables_that_a_listing_does_not_state_are_not_confirmed(self):
        for connector, psu, status in [
                ('16핀(12V2x6) x1', supply(850, 'ATX 3.1'), 'likely'), ('16핀(12V2x6) x1', supply(650, 'ATX 3.1'), 'unknown'),
                ('16핀(12V2x6) x1', supply(850), 'unknown'), ('8핀 x1', supply(500), 'pass'), ('8핀 x2', supply(650), 'likely'),
                ('8핀 x2', supply(550), 'unknown'), ('8핀 x3', supply(850), 'unknown'), ('', supply(850), 'unknown')]:
            with self.subTest(connector=connector, watt=psu['watt']):
                self.assertEqual(status, self.fit(connector, psu))

    def test_a_card_that_draws_more_needs_more_cables_for_its_adapter(self):
        three = supply(1000, 'PCIe 8핀(6+2): 3개')
        self.assertEqual('adapter', self.fit('16핀 x1', three, tdp=360))
        self.assertEqual('fail', self.fit('16핀 x1', three, tdp=575))

    def test_chips_that_always_have_a_16_pin_connector(self):
        for key, pins in [('gpu_rtx5070', '16'), ('gpu_rtx5090', '16'), ('gpu_rtx5060', ''), ('gpu_rx9070xt', '')]:
            with self.subTest(gpu=key):
                self.assertEqual(pins, card_demand({'performance_ref_id': key, 'name': 'graphics card'}).cables.pins)

    def test_another_listing_of_the_same_model_tells_the_cables(self):
        stated = supply(850, 'PCIe 8핀(6+2): 3개', name='시소닉 FOCUS GX 풀모듈러')
        silent, other = supply(850, name='시소닉 FOCUS GX'), supply(850, name='시소닉 FOCUS PX')
        completed = with_known_cables([silent, other], [stated, silent, other])
        self.assertEqual(['8핀 x3', None], [psu.get('gpu_cables') for psu in completed])
        contradiction = supply(850, 'PCIe 8핀(6+2): 4개', name='시소닉 FOCUS GX')
        self.assertIsNone(with_known_cables([silent], [stated, contradiction])[0].get('gpu_cables'))


class ChoiceTests(unittest.TestCase):
    def setUp(self):
        self.need = supply_need(162, card_demand(card('16핀(12V2x6) x1', tdp=360, recommended_psu_watt=850)))

    def test_only_supplies_that_fit_are_considered(self):
        cable = '16핀(12+4) 커넥터: 1개'
        self.assertEqual(850, self.need.watt)
        self.assertEqual(0, supply_drawback(supply(850, cable), self.need))
        for psu in (supply(750, cable), supply(850, cable + ' / SFX 파워'), supply(1200, cable + ' / 서버용 파워'),
                    supply(850, 'PCIe 8핀(6+2): 1개'), dict(supply(850, cable), name='시소닉 850W 80 PLUS 브론즈')):
            with self.subTest(psu=psu):
                self.assertIsNone(supply_drawback(psu, self.need))

    def test_a_native_cable_is_worth_more_than_a_small_saving(self):
        native, adapter = supply(850, '16핀(12+4) 커넥터: 1개'), supply(850, 'PCIe 8핀(6+2): 3개')
        self.assertLess(supply_drawback(native, self.need) + 20_000, supply_drawback(adapter, self.need))

    def test_far_too_much_output_counts_against_a_supply(self):
        cable = '16핀(12+4) 커넥터: 1개'
        self.assertEqual(0, supply_drawback(supply(1000, cable), self.need))
        self.assertGreater(supply_drawback(supply(1600, cable), self.need), 0)

    def test_every_need_keeps_a_supply(self):
        cable = '16핀(12+4) 커넥터: 1개 / PCIe 8핀(6+2): 4개'
        rows = [supply(watt, cable, price=watt * price, name=f'{price}') for watt in (550, 650, 750, 850, 1000, 1200, 1600) for price in (100, 120, 150)]
        found = useful_supplies(rows, lambda psu: psu['price'])
        self.assertEqual({550, 650, 750, 850, 1000, 1200, 1600}, {psu['watt'] for psu in found})
        self.assertFalse([psu for psu in found if psu['name'].startswith('150')])


class PowerSummaryTests(unittest.TestCase):
    def setUp(self):
        self.cpu, self.gpu = part('cpu', 'cpu_r7_9800x3d'), part('gpu', 'gpu_rtx5080')

    def summary(self, psu, gpu=None):
        return power_summary(self.cpu, gpu or self.gpu, psu)

    def test_load_and_requirement_are_explained(self):
        found = self.summary(supply(850, '16핀(12+4) 커넥터: 1개'))
        self.assertEqual(('pass', 850, 850, 162, 360, 100, 622), tuple(found[field] for field in (
            'status', 'supply_watt', 'required_watt', 'cpu_watt', 'gpu_watt', 'other_watt', 'load_watt')))
        self.assertIn('제조사 권장', found['basis'])
        self.assertIn('80%', self.summary(None, dict(self.gpu, tdp=450, board_power_watt=600))['basis'])

    def test_status_follows_the_worst_check(self):
        for psu, status in [(None, 'missing'), (supply(500), 'fail'), (supply(750, '16핀(12+4) 커넥터: 1개'), 'warning'),
                            (supply(850), 'unknown'), (supply(850, 'ATX 3.1'), 'warning'),
                            ({'name': '이름만 있는 파워', 'spec_text': '16핀(12+4) 커넥터: 1개'}, 'unknown'),
                            (supply(850, '16핀(12+4) 커넥터: 1개 / SFX 파워'), 'warning')]:
            with self.subTest(psu=psu):
                self.assertEqual(status, self.summary(psu)['status'])

    def test_recommended_build_gets_the_supply_that_fits_its_parts(self):
        native = '16핀(12+4) 커넥터: 1개 / PCIe 8핀(6+2): 3개'
        supplies = [supply(650, native, price=70_000), supply(850, 'PCIe 8핀(6+2): 1개', name='케이블 부족', price=80_000),
                    supply(850, 'PCIe 8핀(6+2): 3개', name='젠더 필요', price=100_000), supply(850, native, price=120_000),
                    supply(1600, native, price=125_000)]
        inventory = {'gpu': [self.gpu], 'cpu': [self.cpu], 'ram': [part('ram', 'ram_32_ddr5')], 'mb': [part('mb', 'mb_b650')],
                     'psu': supplies, 'storage': [part('storage', 'ssd_1tb_gen3')]}
        with patch.object(database, 'db_lookup_price', return_value=None), \
             patch.object(database, 'db_lookup_price_info', return_value=None):
            plans = build_tier_candidates({'budget_mode': 'unlimited', 'resolution': '2160', 'game': 'cyberpunk2077'}, 'high',
                                          inventory=inventory)
        self.assertEqual({supplies[3]['id']}, {plan['parts']['psu']['id'] for plan in plans})
        self.assertEqual({('pass', 850, 'pass')}, {tuple(plan['power'][field] for field in ('status', 'required_watt', 'cable_status'))
                                                   for plan in plans})


if __name__ == '__main__':
    unittest.main()
