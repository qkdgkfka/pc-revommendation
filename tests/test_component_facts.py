"""What decides whether parts fit together must be read from a listing correctly or not at all."""
import unittest

from pcbuilder.catalogs.hardware_facts import (
    chipset_in,
    intel_turbo_watt,
    launched,
    processor_family,
    processor_in,
    processor_socket,
)
from pcbuilder.products.graphics_names import gpu_vendor
from pcbuilder.products.product_metadata import infer_mb_metadata, infer_psu_watt
from pcbuilder.products.product_specs import normalize_specs, stated_facts, with_stated_facts
from pcbuilder.shops.quote_rules import retail_quote_valid


def specs(kind, name, spec_text=''):
    return normalize_specs({'name': name, 'spec_text': spec_text}, kind)


class ProcessorTests(unittest.TestCase):
    def test_model_number_and_suffix_decide_which_processor_it_is(self):
        for name, vendor, number, suffix in [
                ('AMD 라이젠7-6세대 9800X3D 그래니트 릿지', 'AMD', '9800', 'x3d'),
                ('AMD Ryzen 9 7900 X', 'AMD', '7900', 'x'),
                ('AMD 라이젠9-5세대 7900 (라파엘)', 'AMD', '7900', ''),
                ('인텔 코어i5-14세대 14600KF (랩터레이크 리프레시)', 'Intel', '14600', 'kf'),
                ('인텔 코어 울트라7 시리즈2 265K (애로우레이크)', 'Intel', '265', 'k'),
                ('Intel Core Ultra 7 270K Plus', 'Intel', '270', 'k plus')]:
            with self.subTest(name=name):
                model = processor_in(name)
                self.assertEqual((vendor, number, suffix), (model.vendor, model.number, model.suffix))

    def test_names_without_a_known_desktop_model_have_none(self):
        for name in ('', 'ASUS B650M DDR5 6000', 'AMD Threadripper 7970X', 'Intel Xeon W-2495', 'Ryzen 7 (AM5)'):
            with self.subTest(name=name):
                self.assertIsNone(processor_in(name))

    def test_socket_follows_from_the_model(self):
        for name, family, socket in [
                ('Ryzen 5 3400G', '2000', 'AM4'), ('Ryzen 5 5600X', '5000', 'AM4'), ('Ryzen 7 8700G', '8000', 'AM5'),
                ('Ryzen 7 9700X', '9000', 'AM5'), ('Core i9-9900K', '9', 'LGA1151'), ('Core i5-10400F', '10', 'LGA1200'),
                ('Core i5-12400F', '12', 'LGA1700'), ('Core i7-14700K', '14', 'LGA1700'), ('Core Ultra 5 245K', '200', 'LGA1851')]:
            with self.subTest(name=name):
                model = processor_in(name)
                self.assertEqual((family, socket), (processor_family(model), processor_socket(model)))

    def test_core_x_shares_numbers_but_not_the_socket(self):
        self.assertEqual('', processor_socket(processor_in('Intel Core i9-10900X')))

    def test_launch_dates_say_whether_they_are_known_for_the_model(self):
        self.assertEqual(('2024-11', True), launched(processor_in('Ryzen 7 9800X3D')))
        self.assertEqual(('2022-09', False), launched(processor_in('Ryzen 5 7999')))
        self.assertEqual(('', False), launched(None))

    def test_turbo_power_is_that_of_the_model(self):
        for name, watt in [('Core i9-14900KF', 253), ('Core i5-13400F', 148), ('Core i5-13400', 154),
                           ('Core Ultra 7 265KF', 250), ('Ryzen 9 9950X', 0)]:
            with self.subTest(name=name):
                self.assertEqual(watt, intel_turbo_watt(processor_in(name)))


class BoardTests(unittest.TestCase):
    def test_chipset_is_read_from_board_names(self):
        for name, chipset in [('ASUS TUF GAMING B650E-PLUS', 'B650E'), ('MSI MAG B650EM', 'B650E'), ('GIGABYTE B650M K', 'B650'),
                              ('ASRock H610M-HVS', 'H610'), ('ASUS PRIME X870-P', 'X870'), ('ROG CROSSHAIR X870E HERO', 'X870E'),
                              ('ASUS PRIME A620M-A', 'A620'), ('Unspecified board', ''), ('Corsair H150i', '')]:
            with self.subTest(name=name):
                self.assertEqual(chipset, chipset_in(name))

    def test_memory_stays_open_when_boards_exist_for_two_generations(self):
        self.assertEqual({'socket': 'LGA1700'}, infer_mb_metadata('ASUS PRIME B760M-K'))
        self.assertEqual('DDR4', infer_mb_metadata('ASUS PRIME B760M-K D4')['ram_type'])
        self.assertEqual('DDR5', infer_mb_metadata('ASUS PRIME B760M-K', '인텔(소켓1700) / DDR5')['ram_type'])
        self.assertEqual({'socket': 'AM5', 'ram_type': 'DDR5'}, infer_mb_metadata('MSI B850M MORTAR'))

    def test_slots_memory_and_power_stage(self):
        found = specs('mb', 'GIGABYTE B860M', '인텔(소켓1851) / DDR5 4개, 최대 256GB / PCIe5.0 x16 / 8+1+2페이즈 / 전원부 방열판 / BIOS 플래시백')
        self.assertEqual(('4', '256', '8', 'yes', 'yes'), tuple(found.get(field) for field in (
            'memory_slots', 'max_memory_gb', 'power_phases', 'cooled_power_stage', 'bios_flashback')))
        self.assertNotIn('graphics_slot', found)

    def test_only_the_lower_end_of_a_range_of_phases_is_certain(self):
        self.assertEqual('7', specs('mb', 'ASUS B760M', '7~8페이즈')['power_phases'])
        self.assertNotIn('power_phases', specs('mb', 'ASUS B760M', 'DDR5'))

    def test_thin_boards_have_no_slot_for_a_graphics_card(self):
        self.assertEqual('no', specs('mb', 'ASUS PRO H610T D4-CSM', '19V DC')['graphics_slot'])
        self.assertEqual('SO-DIMM', specs('mb', 'ASUS PRO H610T D4-CSM', 'DDR4 노트북용')['module'])


class PowerSupplyTests(unittest.TestCase):
    def test_rated_output_belongs_to_the_product_not_to_a_filter(self):
        for name, spec_text, watt in [
                ('마이크로닉스 Classic II 850W 80PLUS골드', '800~899W', 850),
                ('SuperFlower SF-850F14XG', 'ATX 파워 / 850W / 1000~1200W', 850),
                ('시소닉 FOCUS GX', '정격 출력: 750W / 최대 900W', 750),
                ('잘만 메가맥스', 'ATX 파워 / 800~1199W', 0),
                ('FSP 500 W 80 PLUS Bronze', '', 500)]:
            with self.subTest(name=name):
                self.assertEqual(watt, infer_psu_watt(name, spec_text))

    def test_cables_for_graphics_cards(self):
        for spec_text, cables in [
                ('16핀(12+4) 커넥터: 1개 / PCIe 8핀(6+2): 3개', '16핀 x1 + 8핀 x3'),
                ('PCIe 8핀(6+2): 2개', '8핀 x2'),
                ('PCIe 8핀(6+2): 4개 / PCIe 8핀(6+2) 4개 → 3개로 변경', '8핀 x4')]:
            with self.subTest(spec_text=spec_text):
                self.assertEqual(cables, specs('psu', 'PSU 850W', spec_text)['gpu_cables'])
        self.assertNotIn('gpu_cables', specs('psu', 'PSU 850W', 'ATX 파워 / 80 PLUS 골드'))

    def test_small_and_server_formats_are_told_apart(self):
        for name, spec_text, form in [('커세어 SF850', 'SFX 파워 / ATX 3.1', 'SFX'), ('실버스톤 SFX-L 700W', '', 'SFX-L'),
                                      ('시소닉 850W', 'ATX 파워 / SFX', 'ATX'), ('리던던트 1200W', '서버용 파워', 'Server')]:
            with self.subTest(name=name):
                self.assertEqual(form, specs('psu', name, spec_text)['form_factor'])


class GraphicsCardTests(unittest.TestCase):
    def test_power_connector_consumption_and_required_supply(self):
        for spec_text, connector, board, system in [
                ('사용전력: 최대 360W / 정격파워 850W 이상 / 전원 포트: 16핀(12V2x6) x1', '16핀 x1', '360', '850'),
                ('소비전력: 220W / 권장파워: 650W / 전원 포트: 8핀 x2', '8핀 x2', '220', '650'),
                ('사용전력: 75W / 전원 포트: 없음', '없음', '75', None)]:
            with self.subTest(spec_text=spec_text):
                found = specs('gpu', 'GeForce RTX', spec_text)
                self.assertEqual((connector, board, system),
                                 (found.get('power_input'), found.get('board_watt'), found.get('system_watt')))


class MemoryTests(unittest.TestCase):
    def test_on_die_error_correction_is_not_server_memory(self):
        found = specs('ram', '삼성전자 DDR5-5600 (16GB)', '데스크탑용 / DDR5 / 온다이ECC')
        self.assertEqual('Desktop', found['usage'])
        self.assertNotIn('module', found)

    def test_laptop_and_registered_memory_are_other_modules(self):
        self.assertEqual('SO-DIMM', specs('ram', '삼성전자 노트북 DDR5-5600 (16GB)', '노트북용')['module'])
        self.assertEqual('RDIMM', specs('ram', '삼성전자 DDR5-4800 ECC/REG (32GB)', '서버용')['module'])


class GraphicsCardTests(unittest.TestCase):
    def test_the_chip_is_recognised_in_either_alphabet(self):
        for name, vendor in [
                ('SAPPHIRE 라데온 RX 9060 XT NITRO+ OC D6 16GB', 'AMD'), ('[AMD] Radeon™ PRO W5500 D6 8GB', 'AMD'),
                ('[AXLE] RX550 D5 4GB 에즈윈', 'AMD'), ('이엠텍 지포스 GT1030 D5 2GB', 'NVIDIA'),
                ('NVIDIA RTX PRO 4000 Blackwell SFF에디션 D7 24GB', 'NVIDIA'), ('MSI GeForce RTX 5070 게이밍 트리오', 'NVIDIA'),
                ('[ASRock] 인텔 Arc Pro B70 D6 Creator 32GB', 'Intel'), ('퓨리오사에이아이 워보이 NPU', '')]:
            with self.subTest(name=name):
                self.assertEqual(vendor, gpu_vendor(name))
                self.assertEqual(vendor, specs('gpu', name).get('gpu_vendor', ''))

    def test_the_name_counts_before_what_the_specification_mentions(self):
        self.assertEqual('NVIDIA', gpu_vendor('MSI 지포스 RTX 5070', 'AMD FreeSync 지원'))
        self.assertEqual('AMD', gpu_vendor('FORSA PRISM', '라데온 RX 6600'))


class StoredProductTests(unittest.TestCase):
    def test_a_radeon_does_not_stay_an_nvidia_card(self):
        stored = {'name': 'XFX 라데온 RX 9070 GRE SWIFT D6 12GB', 'vendor': 'NVIDIA'}
        self.assertEqual('AMD', with_stated_facts(stored, 'gpu')['vendor'])
        self.assertNotIn('vendor', with_stated_facts({'name': '퓨리오사에이아이 워보이 NPU', 'vendor': 'NVIDIA'}, 'gpu'))

    def test_another_model_does_not_keep_the_reference_of_a_similar_one(self):
        wrong = {'performance_ref_id': 'cpu_r9_7900', 'tdp': 65, 'perf': 86}
        unlisted = with_stated_facts({'name': 'AMD 라이젠9-5세대 7900X (라파엘)', **wrong}, 'cpu')
        self.assertEqual(('', 'AM5'), (unlisted['performance_ref_id'], unlisted['socket']))
        self.assertFalse({'tdp', 'perf'} & set(unlisted))
        listed = with_stated_facts({'name': 'Intel Core i9-14900K', **wrong}, 'cpu')
        self.assertEqual(('cpu_i9_14900k', 'LGA1700', 125), tuple(listed[field] for field in ('performance_ref_id', 'socket', 'tdp')))
        self.assertEqual(65, wrong['tdp'])

    def test_wrong_output_is_corrected_and_the_end_of_a_range_is_dropped(self):
        self.assertEqual(850, with_stated_facts({'name': 'SF-850F14XG 850W', 'watt': 1200}, 'psu')['watt'])
        self.assertNotIn('watt', with_stated_facts({'name': '메가맥스', 'spec_text': '800~1199W', 'watt': 1199}, 'psu'))
        self.assertEqual(700, with_stated_facts({'name': '메가맥스', 'watt': 700}, 'psu')['watt'])

    def test_only_stated_facts_are_returned(self):
        self.assertEqual({}, stated_facts({'name': 'Unknown board'}, 'mb'))
        self.assertEqual({'socket': 'AM5', 'ram_type': 'DDR5'}, stated_facts({'name': 'ASUS PRIME B650M-A'}, 'mb'))


class BundleTests(unittest.TestCase):
    def quote(self, kind, query, name):
        return retail_quote_valid(kind, query, {'name': name, 'price': 300_000, 'price_source': 'danawa_live',
                                                'url': 'https://prod.danawa.com/info/?pcode=12345'})

    def test_the_price_of_a_bundle_is_not_that_of_its_part(self):
        self.assertTrue(self.quote('mb', 'ASUS PRIME H810M-A', 'ASUS PRIME H810M-A'))
        self.assertFalse(self.quote('mb', 'ASUS PRIME H810M-A', '[ASUS] PRIME H810M-A + [INTEL] Ultra5 245K [결합할인]'))


if __name__ == '__main__':
    unittest.main()
