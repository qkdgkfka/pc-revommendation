# CPU·메인보드·메모리 호환성 기준

2026-12-30 적용. 구현: `pcbuilder/hardware/component_compatibility.py`, 제조사 자료: `pcbuilder/catalogs/hardware_facts.py`, 상품 정보 해석: `pcbuilder/products/product_specs.py`.
자동 추천과 직접 견적(`POST /api/compatibility`)이 같은 규칙을 쓴다.

## 판정

| 상태 | 뜻 | 자동 추천 |
|---|---|---|
| `compatible` | 모든 항목이 확인됨 | 사용 |
| `bios_check_required` | 지원하지만 보드의 출고 BIOS에 따라 업데이트가 필요할 수 있음 | 사용, 화면에 표시 |
| `unknown` | 상품 정보에 필요한 사실이 없음 | 제외 |
| `incompatible` | 맞지 않음 | 제외 |

확인되지 않은 정보를 호환으로 추측하지 않는다.

## 확인 항목

- **소켓**: CPU는 모델 번호, 보드는 칩셋으로 정한다. 판매처가 적은 소켓이 이와 다르면 잘못된 상품 정보로 보고 제외한다.
  인텔 Core X처럼 번호만으로 소켓을 정할 수 없는 모델은 미확인으로 둔다.
- **CPU 세대와 칩셋**: 아래 표의 조합만 허용한다. 보드에 CPU 지원 목록이 있으면 목록이 우선한다.
- **BIOS**: 보드의 칩셋이 CPU보다 먼저 나왔으면 업데이트가 필요할 수 있다고 알린다. 판매처 재고의 BIOS 버전은 알 수 없다.
- **보드 전원부**: 보급형 칩셋(A320, A520, A620, H610, H810)은 최대 125W, 그 외는 182W까지 문제없다고 본다.
  그보다 많이 쓰는 CPU는 코어 전원부 8페이즈 이상 또는 전원부 방열판이 확인되어야 한다.
  부족한 보드는 155W를 넘는 CPU에 추천하지 않고, 사양이 적혀 있지 않은 보드는 확인이 필요하다고 표시한다.
- **메모리**: 세대(DDR4/DDR5), 종류(일반·노트북용·서버용), 모듈 수와 슬롯 수, 최대 용량, 판매처가 적은 플랫폼 제한.
- **그래픽카드 슬롯**: H610T처럼 얇은 보드에는 x16 슬롯이 없으므로 그래픽카드와 함께 추천하지 않는다.

| 소켓 | 칩셋 | 지원 세대 |
|---|---|---|
| AM4 | A320, B350, X370, X470, B450 | Ryzen 1000–5000 |
| AM4 | X570 | Ryzen 2000–5000 |
| AM4 | B550, A520 | Ryzen 3000–5000 |
| AM5 | A620, B650(E), X670(E), B840, B850, X870(E) | Ryzen 7000–9000 |
| LGA1700 | H610, B660, H670, Z690, B760, H770, Z790 | Core 12–14세대 |
| LGA1851 | H810, B860, Z890 | Core Ultra 200S |

125W, 182W, 8페이즈는 제조사 규격이 아닌 추천 정책이다. 보드별 전원부 측정 자료가 없어 보수적으로 정했다.

## 보드 선택

판매가에 아래 불리한 점을 더한 금액이 가장 낮은 보드를 고른다. 추천에 쓸 수 있는 모든 CPU마다
가장 유리한 보드가 후보에 남으므로, 싼 보드에 밀려 맞는 보드가 사라지지 않는다.

| 불리한 점 | 더하는 금액 |
|---|---:|
| BIOS 업데이트가 필요할 수 있음 | 15,000원 |
| 위와 같으나 CPU 없이 업데이트 가능(플래시백) | 5,000원 |
| 1세대 AM4 칩셋(A320, B350, X370, X470, B450)에 업데이트가 필요할 수 있음 | 60,000원 |
| 전원부가 약하거나 사양이 적혀 있지 않음 | 20,000원 |

## 근거

- [Intel: 600·700 시리즈 보드와 13·14세대](https://www.intel.com/content/www/us/en/support/articles/000092294/processors.html):
  BIOS 업데이트 필요 여부. [지원 칩셋 목록](https://www.intel.com/content/www/us/en/support/articles/000092149/processors.html).
- [AMD: 새 CPU에 필요한 BIOS](https://www.amd.com/en/resources/support-articles/faqs/cpu-99.html)
- [AMD AM5 칩셋](https://www.amd.com/en/products/processors/chipsets/am5.html)
- [ASRock: 800 시리즈 보드와 Core Ultra 200S Plus](https://www.asrock.com/news/index.asp?ID=5756)

## 한계

- 칩셋이 지원해도 보드 제조사가 특정 CPU용 BIOS를 내지 않았을 수 있다. 특히 1세대 AM4 보드가 그렇다.
  최종 확인은 보드 제조사의 CPU 지원 목록으로 한다.
- 메모리의 개별 모델 호환(QVL)과 케이스·쿨러의 치수는 확인하지 않는다.
