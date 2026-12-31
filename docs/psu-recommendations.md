# 파워 추천 기준

2026-10-12 적용, 2026-12-30 케이블·규격·상품 정보 해석 추가. 구현: `pcbuilder/hardware/power_requirements.py`.
자동 추천과 직접 견적(`POST /api/compatibility`)이 같은 규칙을 쓴다.

## 필수 조건

- 자동 견적은 **80 PLUS Gold / Platinum / Titanium**만 선택한다. 인증 불명,
  Standard, Bronze, Silver는 예산과 관계없이 제외한다.
- 상품명·상세 사양의 `80 PLUS` 인증을 확인한다. 단순 Gold 상품명/색상이나
  Cybenetics Gold를 80 PLUS Gold로 취급하지 않는다. 서로 다른 등급이 표시되면
  보수적으로 낮은 등급을 따른다. 기본 카탈로그에는 인증 등급을 명시한다.
- 판매 상품을 용량별로 압축하기 **전에** 인증을 필터링한다. 저렴한 Bronze 두
  제품 때문에 같은 용량의 Gold 제품이 추천 후보에서 사라지지 않는다.
- 조건을 만족하는 제품이 없으면 해당 조합을 제외한다. 낮은 등급이나 부족한
  출력으로 대체하지 않는다. 수동 부품 검색은 기존 상품을 계속 제공한다.
- SFX·TFX·Flex-ATX·서버용처럼 전용 케이스가 필요한 규격은 추천하지 않는다.
- 그래픽카드에 필요한 케이블이 없다고 확인된 제품은 추천하지 않는다.

## 용량 계산

`50W 단위 올림(max(GPU별 권장 시스템 파워, (CPU 최대 전력 + GPU 보드 전력 + 100W) / 0.8))`

100W는 보드·메모리·저장장치·팬 등 주변 부품을 위한 설계 여유다. 0.8은 정격
DC 출력의 20%를 남기기 위한 정책이며, 인증 효율이나 실측 소비전력을 뜻하지
않는다. PSU 자체 효율을 적용해 정격 출력을 낮추지 않는다.

CPU는 검증한 Intel 최대 터보 전력과 명시적인 `max_power_watt`,
`max_turbo_power`, `ppt` 중 큰 값을 사용한다. 알려진 최대 전력이 없으면 AMD는
TDP × 1.35(AMD 소켓의 PPT), 그 외는 TDP × 2.1 및 보수적인 155W/253W 하한을 적용한다. 이 대체값은
제조사 스펙이 아닌 추천 정책이다. 기본 설정의 일반 데스크톱을 대상으로 하며
무제한 전력 해제나 오버클럭을 보장하지 않는다.

GPU는 카탈로그 소비전력, 상품별 명시적인 보드 전력, 상세 사양의 소비전력 중
큰 값을 사용한다. GPU 제조사 권장 시스템 용량 및 상품별 더 높은 권장 용량을
하한으로 적용한다. 판매처 상품 ID가 달라도 `performance_ref_id`를 통해 원래
CPU/GPU 기준을 유지한다.

인증 등급은 효율 분류다. 보호회로나 과도 부하 대응을 검증했다는 의미는 아니다.

## 정격 출력의 해석

상품명에 적힌 출력, 상세 사양의 정격 출력, 상세 사양에 처음 나오는 출력 순으로 읽는다. `800~1199W` 같은
검색 필터 구간은 출력이 아니다. 저장된 상품도 불러올 때 다시 해석한다. 이전 해석에서는 저장된 파워 59개의
출력이 틀렸고(예: 850W 제품을 1200W로 기록) 25개는 비어 있었다.

## 그래픽카드 전원 케이블

그래픽카드의 단자(16핀, 8핀 개수)와 파워의 케이블을 비교한다. 단자가 적혀 있지 않은 RTX 5070 / 5070 Ti / 5080 / 5090은
16핀으로 본다. 단자가 적힌 판매 상품 282개 모두 16핀이었다(외장형 제외).

| 상태 | 뜻 | 선택 시 더하는 금액 |
|---|---|---:|
| `pass` | 필요한 케이블이 확인됨 | 0원 |
| `likely` | 표기가 없지만 같은 용량의 제품은 보통 제공함 | 7,000원 |
| `adapter` | 16핀 케이블이 없어 8핀 여러 개를 변환 젠더로 연결 | 35,000원(300W 이상 카드 45,000원) |
| `unknown` | 확인할 수 없음 | 45,000원 |
| `fail` | 케이블이 부족함 | 추천 제외 |

`likely`의 근거는 케이블이 적힌 판매 상품이다. 600W 이상 210개 중 207개가 8핀을 2개 이상, 750W 이상
ATX 3.x 142개 중 140개가 16핀 케이블을 제공한다. 같은 모델의 다른 판매 상품에 케이블이 적혀 있으면 그것을 쓴다.

## 선택

`판매가 + 케이블 상태의 금액 + 필요 용량보다 200W 넘게 큰 부분 1W당 50원`이 가장 낮은 제품을 고른다.
후보 목록은 450~1600W의 각 필요 용량과 단자 구성마다 가장 유리한 제품 두 개씩으로 만든다.
용량별 최저가만 남기던 이전 방식에서는 맞는 케이블이 있는 제품이 후보에서 빠질 수 있었다.

## 근거

- [NVIDIA 공식 GPU 비교표](https://www.nvidia.com/en-us/geforce/graphics-cards/compare/):
  RTX 30/40/50 시리즈의 Required System Power. 5060 Ti 600W,
  5070 650W, 5070 Ti 750W, 5080 850W, 5090 1000W 등.
- [ASUS CPU/GPU별 권장 파워 표](https://dlcdnets.asus.com/pub/ASUS/Accessory/Power_Supply/Manual/RECOMMENDED_PSU_TABLE.pdf):
  Radeon 기본 하한 참고. RX 6600/6650 XT 550W, 6750 XT 650W, 7600 550W,
  7900 XT 750W, 7900 XTX 850W, 9070 650W, 9070 XT 750W.
  7900 GRE는 표의 Ryzen 7 / i7 기준 750W를 보수적 하한으로 사용한다.
- [AMD 공식 GPU 사양](https://www.amd.com/es/products/specifications/graphics.html):
  RX 7700 XT 및 7800 XT는 AMD의 700W 하한을 유지한다.
- [Intel 터보 전력 설명](https://www.intel.com/content/www/us/en/support/articles/000055611/processors.html):
  기본 TDP만으로 최대 소비전력을 판단하지 않는다.
- [Intel K 시리즈 공식 표](https://www.intel.com/content/www/us/en/gaming/overclocking-intel-processors.html):
  i9-14900K / i7-14700K 253W, i5-14600K/KF 181W.
- [Intel i7 사양 안내](https://www.intel.com/content/www/us/en/support/articles/000006778/processors.html):
  i7-13700K 253W.
- [Intel 12세대 표](https://cdrdv2-public.intel.com/754040/CPM-21-02_12thGen_QuickRefGuide_P2_v2.pdf):
  i7-12700KF 190W.
- [Intel i5-12400F](https://www.intel.la/content/www/xl/es/products/sku/134587/intel-core-i512400f-processor-18m-cache-up-to-4-40-ghz/specifications.html): 117W.
- [Intel i5-14400F 비교표](https://www.intel.com/content/www/us/en/products/compare.html?productIds=236853%2C236777%2C236786%2C236854): 148W.
- [Intel Core Ultra Series 2](https://www.intel.com/content/www/us/en/products/docs/processors/core-ultra/core-ultra-desktop-processors-series-2-brief.html):
  265K 250W, 245K 159W.

예: Ryzen 5 7600 + RTX 5070 → 최소 650W, i9-14900K + RTX 5080 → 최소
900W, i9-14900K + RTX 5090 → 최소 1200W. 실제 추천은 이 용량 이상인 Gold 이상
판매 상품 중에서 고르므로 카탈로그 구성에 따라 한 단계 큰 제품이 선택될 수 있다.
