"""A processor and a mainboard are only called compatible for reasons that are known."""
from email.message import Message
import io
import json
import unittest
from unittest.mock import Mock

from backend_patch import patch_saved_products
from pcbuilder.catalogs.hardware_facts import CHIPSETS
from pcbuilder.catalogs.part_catalog import CATALOGS
from pcbuilder.hardware.component_compatibility import board_facts, boards_for, platform_compatibility, useful_boards
from pcbuilder.web import http
from pcbuilder.web.compatibility import compatibility_response


def cpu(name, **fields):
    return {'id': name, 'name': name, **fields}


def board(name, spec_text='', **fields):
    return {'id': name, 'name': name, 'spec_text': spec_text, **fields}


def status_of(result, label):
    return next((check['status'] for check in result['checks'] if check['label'] == label), None)


class ProcessorAndBoardTests(unittest.TestCase):
    def test_every_chipset_supports_only_its_own_generations(self):
        models = {'3000': 'Ryzen 5 3600', '5000': 'Ryzen 5 5600', '7000': 'Ryzen 5 7600', '9000': 'Ryzen 7 9700X',
                  '11': 'Core i5-11400F', '12': 'Core i5-12400F', '14': 'Core i5-14400F', '200': 'Core Ultra 5 225F'}
        for chipset, facts in CHIPSETS.items():
            for family, name in models.items():
                with self.subTest(chipset=chipset, cpu=name):
                    result = platform_compatibility(cpu(name), board(f'ASUS {chipset}-PLUS'))
                    self.assertEqual(family in facts.families, result['compatible'])
                    self.assertEqual(family not in facts.families, result['status'] == 'incompatible')

    def test_a_missing_fact_is_unknown_and_not_compatible(self):
        for processor, mainboard in [(cpu('Ryzen 5 7600'), board('ASUS mainboard')), (cpu('Some processor'), board('ASUS B650'))]:
            with self.subTest(cpu=processor['name']):
                result = platform_compatibility(processor, mainboard)
                self.assertEqual((False, 'unknown'), (result['compatible'], result['status']))

    def test_a_stated_socket_that_contradicts_the_model_is_not_trusted(self):
        for processor, mainboard in [(cpu('Core i5-14400F', socket='AM5'), board('ASUS B650')),
                                     (cpu('Ryzen 5 7600'), board('ASUS B760', socket='AM5'))]:
            with self.subTest(cpu=processor['name']):
                self.assertEqual('incompatible', platform_compatibility(processor, mainboard)['status'])

    def test_list_of_supported_processors_decides(self):
        mainboard = board('ASUS B650', supported_cpu_ids=['Ryzen 5 7600'])
        self.assertTrue(platform_compatibility(cpu('Ryzen 5 7600'), mainboard)['compatible'])
        self.assertFalse(platform_compatibility(cpu('Ryzen 7 7700'), mainboard)['compatible'])


class FirmwareTests(unittest.TestCase):
    def check(self, processor, mainboard):
        return platform_compatibility(cpu(processor), mainboard)

    def test_only_boards_older_than_the_processor_may_need_an_update(self):
        for processor, chipset, status in [
                ('Ryzen 7 9800X3D', 'B650', 'bios_check_required'), ('Ryzen 7 9800X3D', 'B850', 'compatible'),
                ('Ryzen 5 7600', 'B650', 'bios_check_required'), ('Ryzen 5 7600X', 'B650', 'compatible'),
                ('Core i5-14600K', 'B760', 'bios_check_required'), ('Core i5-12400F', 'B760', 'compatible'),
                ('Core i5-14600K', 'Z790', 'bios_check_required'), ('Core i5-13600K', 'Z790', 'compatible')]:
            with self.subTest(cpu=processor, chipset=chipset):
                result = self.check(processor, board(f'ASUS {chipset}-PLUS'))
                self.assertEqual((True, status), (result['compatible'], result['status']))

    def test_update_without_a_processor_is_mentioned(self):
        plain = self.check('Ryzen 7 9800X3D', board('ASUS B650-PLUS'))
        flashback = self.check('Ryzen 7 9800X3D', board('ASUS B650-PLUS', 'BIOS 플래시백'))
        self.assertIn('판매처', ' '.join(plain['warnings']))
        self.assertIn('플래시백', ' '.join(flashback['warnings']))

    def test_unknown_launch_date_is_never_a_confirmation(self):
        self.assertEqual('warning', status_of(self.check('Ryzen 7 9999X', board('ASUS B850')), 'BIOS'))

    def test_verified_firmware_needs_no_check(self):
        mainboard = board('ASUS B650', bios_verified_cpu_ids=['Ryzen 7 9800X3D'])
        self.assertEqual('compatible', self.check('Ryzen 7 9800X3D', mainboard)['status'])


class PowerStageTests(unittest.TestCase):
    def test_strong_processors_need_more_than_an_entry_board(self):
        for processor, mainboard, status in [
                ('Core i9-14900K', board('ASUS H610M'), 'warning'), ('Core i5-12400F', board('ASUS H610M'), 'pass'),
                ('Core i9-14900K', board('ASUS B760M', '7페이즈'), 'warning'), ('Core i9-14900K', board('ASUS Z790', '16+1페이즈'), 'pass'),
                ('Core i9-14900K', board('ASUS B760M'), 'warning'), ('Core i9-14900K', board('ASUS B760M', '전원부 방열판'), 'pass')]:
            with self.subTest(cpu=processor, board=mainboard):
                self.assertEqual(status, status_of(platform_compatibility(cpu(processor), mainboard), '보드 전원부'))

    def test_too_weak_boards_are_not_recommended(self):
        boards = [board('ASUS H610M DDR5'), board('ASUS B760M DDR5', '6페이즈'), board('ASUS B760-PLUS DDR5', '12+1페이즈')]
        known = [(board_facts(item), item) for item in boards]
        chosen = {item['id'] for _, item in boards_for(cpu('Core i9-14900K'), None, known)}
        self.assertEqual({'ASUS B760-PLUS DDR5'}, chosen)
        self.assertEqual(3, len(boards_for(cpu('Core i5-12400F'), None, known)))


class MemoryAndSlotTests(unittest.TestCase):
    def check(self, mainboard, ram, gpu=None):
        return platform_compatibility(cpu('Core i5-12400F'), mainboard, ram, gpu)

    def test_generation_kind_slots_and_capacity(self):
        mainboard = board('ASUS B760M DDR5', 'DDR5 2개, 최대 96GB')
        for ram, compatible in [
                ({'name': 'DDR5 32GB (16GB×2)', 'type': 'DDR5', 'gb': 32}, True),
                ({'name': 'DDR4 32GB (16GB×2)', 'type': 'DDR4', 'gb': 32}, False),
                ({'name': 'DDR5 64GB (16GB×4)', 'type': 'DDR5', 'gb': 64}, False),
                ({'name': 'DDR5 128GB (64GB×2)', 'type': 'DDR5', 'gb': 128}, False),
                ({'name': '노트북용 DDR5 16GB', 'type': 'DDR5', 'gb': 16}, False),
                ({'name': 'DDR5 ECC/REG 32GB', 'type': 'DDR5', 'gb': 32}, False)]:
            with self.subTest(ram=ram['name']):
                self.assertEqual(compatible, self.check(mainboard, ram)['compatible'])

    def test_board_without_a_stated_memory_generation_is_unknown(self):
        result = self.check(board('ASUS B760M'), {'name': 'DDR5 32GB', 'type': 'DDR5', 'gb': 32})
        self.assertEqual((False, 'unknown'), (result['compatible'], result['status']))

    def test_thin_board_cannot_take_a_graphics_card(self):
        mainboard = board('ASUS PRO H610T', '19V DC / DDR4 노트북용')
        self.assertEqual('incompatible', self.check(mainboard, None, {'name': 'GeForce RTX 5060'})['status'])
        self.assertTrue(self.check(mainboard, None)['compatible'])
        self.assertEqual([], boards_for(cpu('Core i5-12400F'), None, [(board_facts(mainboard), mainboard)]))


class UsefulBoardsTests(unittest.TestCase):
    def test_every_processor_keeps_its_best_boards(self):
        boards = [board('ASUS B760M DDR5', price=150_000), board('ASUS H610M DDR5', price=90_000), board('ASUS Z790 DDR5', '16+1페이즈', price=300_000),
                  board('MSI Z790 DDR5', '16+1페이즈', price=290_000), board('MSI Z790 CARBON DDR5', '18+1페이즈', price=600_000),
                  board('ASUS B650M', price=150_000), board('ASUS B850M', price=160_000), board('ASUS X870E', price=700_000)]
        found = [item['name'] for item in useful_boards(boards, [cpu('Core i5-12400F'), cpu('Core i9-14900K'), cpu('Ryzen 7 9800X3D')],
                                                        lambda item: item['price'])]
        self.assertEqual(['ASUS B760M DDR5', 'ASUS H610M DDR5', 'MSI Z790 DDR5', 'ASUS B650M', 'ASUS B850M'], found)

    def test_nothing_is_returned_for_processors_without_a_board(self):
        self.assertEqual([], useful_boards([board('ASUS B650M', price=1)], [cpu('Core i5-12400F')], lambda item: 1))


class EndpointTests(unittest.TestCase):
    def test_catalogue_parts_are_judged_as_in_a_recommendation(self):
        found = compatibility_response({'parts': {'cpu': 'cpu_r7_9800x3d', 'mb': 'mb_b650', 'ram': 'ram_32_ddr5',
                                                  'gpu': 'gpu_rtx5080', 'psu': {'id': CATALOGS['psu'][0]['id']}}})
        self.assertTrue(found['compatibility']['compatible'])
        self.assertEqual(850, found['power']['required_watt'])

    def test_saved_listing_is_preferred_to_what_was_sent(self):
        url = 'https://prod.danawa.com/info/?pcode=4242'
        saved = {'id': 'x', 'name': '시소닉 850W 80 PLUS 골드', 'watt': 850, 'url': url,
                 'spec_text': 'ATX 파워 / ATX 3.1 / 16핀(12+4) 커넥터: 1개'}
        parts = {'cpu': 'cpu_r5_7600', 'gpu': 'gpu_rtx5070', 'psu': {'url': url, 'name': 'PSU', 'watt': 300}}
        with patch_saved_products([saved]):
            power = compatibility_response({'parts': parts})['power']
        self.assertEqual((850, 'pass'), (power['supply_watt'], power['cable_status']))

    def test_unknown_products_are_judged_by_the_fields_that_were_sent(self):
        parts = {'cpu': {'name': 'Core i9-14900K'}, 'mb': {'name': 'ASUS B650M'}, 'gpu': 'gpu_rtx5090',
                 'psu': {'name': '시소닉 750W 80 PLUS 골드', 'watt': 1500}}
        with patch_saved_products():
            found = compatibility_response({'parts': parts})
        self.assertEqual('incompatible', found['compatibility']['status'])
        self.assertEqual((750, 'fail'), (found['power']['supply_watt'], found['power']['status']))

    def test_parts_that_are_not_chosen_leave_the_answer_open(self):
        self.assertEqual({'compatibility': None, 'power': None}, compatibility_response({'parts': {'cpu': 'cpu_r5_7600'}}))
        power = compatibility_response({'parts': {'cpu': 'cpu_r5_7600', 'gpu': 'gpu_rtx5070'}})['power']
        self.assertEqual(('missing', 650), (power['status'], power['required_watt']))

    def test_malformed_requests(self):
        for body in (None, [], {}, {'parts': None}, {'parts': ['cpu']}):
            with self.subTest(body=body), self.assertRaises(ValueError):
                compatibility_response(body)
        with patch_saved_products():
            for value in (None, 5, [], {}, {'name': 7}, {'name': 'x', 'watt': 'many', 'tdp': float('inf')}, {'url': 'javascript:1'}):
                with self.subTest(value=value):
                    compatibility_response({'parts': {kind: value for kind in ('cpu', 'mb', 'ram', 'gpu', 'psu')}})

    def test_request_over_http(self):
        body = json.dumps({'parts': {'cpu': 'cpu_r5_7600', 'mb': 'mb_b760_ddr5', 'gpu': 'gpu_rtx5070'}}).encode()
        handler = http.Handler.__new__(http.Handler)
        handler.path, handler.headers = '/api/compatibility', Message()
        handler.headers['Content-Length'], handler.headers['Content-Type'] = str(len(body)), 'application/json'
        handler.rfile, handler.wfile = io.BytesIO(body), io.BytesIO()
        handler.send_response, handler.send_header, handler.end_headers = Mock(), Mock(), Mock()
        handler.do_POST()
        handler.send_response.assert_called_once_with(200)
        answer = json.loads(handler.wfile.getvalue())
        self.assertEqual(('incompatible', 650), (answer['compatibility']['status'], answer['power']['required_watt']))


if __name__ == '__main__':
    unittest.main()
