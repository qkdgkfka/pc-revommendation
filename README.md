# 🖥️ PC 견적 도우미 (PC Config Server)

![Python](https://img.shields.io/badge/Python-3.9+-blue.svg)
![React](https://img.shields.io/badge/React-18.3.1-blue.svg)
![Vite](https://img.shields.io/badge/Build-Vite-purple.svg)

**PC 견적 도우미**는 사용자 예산과 목적(게이밍, 작업 등)에 맞춰 최적의 PC 부품 조합을 추천해 주는 오프라인/온라인 하이브리드 추천 서비스입니다. 다나와 및 컴퓨존의 실시간 가격과 벤치마크 데이터를 기반으로 성능 및 호환성을 자동으로 검증합니다.

---

## 🚀 시작하기

운영 화면은 Vite로 빌드하고 Python 서버에서 제공합니다. Node.js 22.12 이상과 Python 3.9 이상이 필요합니다.

```sh
npm ci
npm run build
python3 server_fixed.py --port 4000
```

브라우저에서 `http://127.0.0.1:4000`에 접속하세요. 빌드 결과가 없어도 API는 동작하며 웹 접속에는 빌드 안내가 표시됩니다. 다른 정적 파일 폴더는 `--static-dir`로 지정할 수 있습니다.

4000번(또는 `--port`로 지정한 포트)이 이미 사용 중이면 사용 가능한 포트로 자동 시작합니다. 이때 터미널의 `Serving at ...`에 표시된 실제 주소로 접속하세요. 기존 서버는 계속 실행되며, 현재 서버는 `Ctrl+C`로 종료하면 포트를 반납합니다.

개발할 때는 두 터미널을 사용합니다.

```sh
# 터미널 1: Python API
python3 server_fixed.py --port 4000

# 터미널 2: Vite 화면과 자동 새로고침
npm run dev
```

개발 화면 `http://localhost:5173`의 `/api`와 `/health` 요청은 Python 서버로 전달됩니다. React는 18.3.1을 유지하며 버전은 npm 잠금 파일로 고정합니다.

Vite의 API 프록시는 4000번을 사용합니다. 개발 화면에서 새로 실행한 Python 서버를 연결하려면 4000번의 기존 서버를 `Ctrl+C`로 종료한 후 Python 서버를 실행하세요.

---

## ✨ 주요 기능

### 게임별 FPS 예측 탭

상단의 **게임별 FPS 예측**에서 CPU·GPU·게임·해상도를 선택합니다. 부품 이름 일부와 게임 별칭으로 검색할 수 있고, 게임 이름 옆에 작은 이미지를 표시합니다. CPU에 맞는 DDR4/DDR5 32GB RAM을 기준으로 기존 `/api/estimate-fps` 엔진을 사용합니다.

- 저옵·중옵·고옵·최고옵의 평균 FPS와 1% Low를 함께 비교합니다.
- 고옵 기준 DLSS/FSR·FG·MFG 결과는 지원 및 보정 자료가 있는 조합에 표시합니다. 생성된 표시 FPS와 실제 렌더링 FPS를 구분하며, 모드별 1% Low는 표시 FPS가 아니라 실제 렌더링 FPS를 기준으로 추정합니다.
- CPU/GPU 병목은 선택 게임·해상도·옵션의 자체 모델 추정입니다. 사용률이나 범용 병목률이 아니며, 두 비율의 합은 100%가 아닙니다. 렌더링 모드를 바꾼 뒤의 병목률은 별도 산출하지 않습니다.
- 결과에서 실측·보정·모델 추정 구분과 옵션별 근거를 확인할 수 있습니다. 측정 출처는 화면에 표시하지 않고 데이터 파일에만 보관합니다. 입력 변경 시 이전 결과와 요청을 무효화하고, 탭을 오가도 선택 조건은 유지합니다.

[FPS 계산기](https://pc-builds.com/ko/fps-calculator/)와 [병목 계산기](https://pc-builds.com/ko/bottleneck-calculator/)는 화면 구성 참고이며 해당 사이트의 FPS·병목 수치를 복사하지 않습니다.

새 탭의 실제 API·데스크톱·모바일·검색·재시도 검증: `node tests/fps-calculator.browser.mjs` (서버 기본 주소 `http://127.0.0.1:4000`).

### 1. 실시간 부품 검색 및 가격 연동
- **다나와·컴퓨존 연동**: 공개된 상품 목록에서 제품 옵션별 가격, 상세 페이지, 대표 이미지를 실시간으로 조회합니다.
- **캐시 및 최적화**: 동일 조건의 동시 조회를 공유하고, 제품 목록은 판매처 조회 완료 후 표시합니다. 저장된 확인가는 출처·시각을 유지하며 24시간이 지나면 이전 가격임을 명시합니다.
- **가격 추이**: 직접 사양 선택에서 부품을 누르면 지난 가격 그래프와 함께 지금이 사기 좋은 때인지 알려줍니다. AI 추천에서는 전체 견적의 가격 추이를 보여줍니다. [판정 기준](docs/price-history.md)
- **UX 편의성**: 목록, 구성품, 추천 결과 등에서 부품에 마우스를 올리면 제품 썸네일 이미지를 즉시 확인할 수 있습니다.

### 2. 스마트 PC 추천 시스템
- **목적 맞춤형 추천**: 선택한 게임, 해상도, 목표 FPS 또는 작업 용도를 분석해 최적의 조합을 제안합니다.
- **철저한 호환성 검증**: CPU 세대와 메인보드 칩셋의 지원표, 소켓, BIOS 업데이트 필요 여부, 전원부, RAM 규격을 검사하고 근거를 화면에 표시합니다. [판정 기준](docs/compatibility.md)
- **구성에 맞춘 파워**: CPU 최대 전력과 그래픽카드 보드 전력으로 필요한 출력을 계산하고, 그래픽카드 커넥터에 바로 연결되는 파워를 고릅니다. [계산 방법](docs/psu-recommendations.md)
- **합리적 예산 분배**: 예산 내 구성이 불가능할 경우 예산을 살짝 초과하더라도 **가장 합리적인 최소 호환 구성**을 찾아 제시하며, LOW → MID → HIGH의 가격·성능 역전을 막아줍니다.
- **가성비(프레임당 가격) 분석**: `본체 부품 합계 ÷ 선택한 게임·해상도의 높음 옵션 예상 평균 FPS`를 계산하여 1프레임당 가격을 보여줍니다.

### 3. FPS 예측 및 벤치마크
- **실측 기반 데이터**: GamersNexus, GeekaWhat 등 신뢰할 수 있는 리뷰에서 크롤링한 실측 데이터를(`data/game_benchmarks.json`) 우선 사용합니다.
- **학습한 추정치 제공**: 같은 구성의 실측이 없으면 리뷰 실측 약 4만 5천 건으로 학습한 모델이 평균 FPS와 1% Low, 오차 범위를 추정합니다. [모델과 오차](docs/learned-performance-models.md)
- **최신 기술 적용 (RT / DLSS / FSR)**: 레이 트레이싱과 업스케일링, 프레임 생성 기술을 적용했을 때의 시나리오를 비교하여 보여줍니다.

---

## 🔄 데이터 갱신 방법

크롤러를 통해 최신 부품 가격, 벤치마크, 하드웨어 통계를 갱신할 수 있습니다. 스크립트 실행을 위해 추가 의존성이 필요할 수 있습니다.

```sh
# 1. 필요 패키지 설치
python3 -m pip install -r requirements.txt

# 2. 다나와/컴퓨존 상품 카탈로그 갱신
python3 scripts/refresh_product_catalog.py --pages 5 --source all
# 이때 확인한 가격은 가격 추이에도 기록됩니다. 프로젝트에 포함할 때만 실행하세요.
python3 scripts/bundle_price_history.py

# 3. Steam 하드웨어 통계 갱신 (참고 자료이며 서버는 읽지 않습니다)
python3 steam_hardware.py

# 4. 기준 부품의 다나와 가격 저장, 직접 정리한 벤치마크 CSV 가져오기
python3 crawl_data.py crawl-prices --limit 10
python3 crawl_data.py import-csv measurements.csv

# 5. 게임별 FPS 벤치마크 갱신
python3 crawl_game_benchmarks.py

# 6. DLSS·FSR·FG 보정 자료 갱신 (네이티브 DB와 별도 저장)
python3 scripts/refresh_rendering_calibration.py

# 7. FPS·DLSS·FSR·FG 예측 모델 다시 학습 (numpy, scipy, torch 필요)
python3 scripts/train_frame_rate_model.py
python3 scripts/train_rendering_model.py
```

> [!NOTE]
> `crawl_game_benchmarks.py`는 원문 조건과 FPS 문구를 검증해 갱신하며, 페이지 구조가 변경된 경우 기존 데이터를 보존합니다. 출처, 원문 조건, 수집 시각은 스냅샷과 추천 근거에 남습니다.

---

## 🧪 테스트 (회귀 검사)

가격, FPS 검증, 호환성 로직의 안정성을 확인하기 위한 단위 테스트를 제공합니다.

```sh
python3 scripts/run_python_tests.py
npm test
npm run build
```

운영 서버를 실행한 뒤 Chrome 화면 검증은 `FRONTEND_URL=http://127.0.0.1:4000 npm run test:browser`로 실행합니다. 성능 비교와 검증 조건은 [리팩토링 검증 보고서](docs/refactor-verification.md)를 참고하세요.

추가 로딩 최적화의 변경 내용과 전후 측정값은 [2026-10-11 성능 검증](docs/performance-optimization-2026-10-11.md)에 정리되어 있습니다.

CPU·GPU 병목은 동일 조건의 실측 구성 비교를 우선 사용합니다. [2026-10-12 계산 근거와 검증](docs/bottleneck-accuracy-2026-10-12.md)에서 참고 자료, 비율의 의미와 지원 범위를 확인할 수 있습니다.

> [!IMPORTANT]  
> 성능 기준 모델이 명확하지 않은 상품은 정확도를 위해 이웃 모델의 벤치마크를 임의로 끌어와 사용하지 않도록 설계되었습니다. 가격과 FPS의 검증 범위는 철저히 분리되어 동작합니다.

## 코드 구조와 유지보수

실행 진입점은 `server_fixed.py`이며 시작 코드는 `pcbuilder/server.py`에 있습니다. Python 표준 라이브러리의 `ThreadingHTTPServer`가 기존 API와 `dist/`의 빌드 파일을 제공합니다. BeautifulSoup은 판매처 HTML 파싱을 보완합니다.

### 서버: `pcbuilder/`

각 폴더는 표에서 자기보다 위에 있는 폴더만 가져다 씁니다.

| 폴더 | 맡은 일 |
|---|---|
| `common/` | 다운로드, 파일 저장, 캐시, HTML·숫자 읽기 등 부품과 무관한 도구 |
| `catalogs/` | 기준 부품, 게임, 작업 목록과 제조사 공개 자료 |
| `products/` | 상품의 이름·규격·이미지 해석, 기준 부품과의 짝짓기, 검색과 필터 |
| `hardware/` | 부품 호환성, 필요한 파워 용량 |
| `shops/` | 다나와·컴퓨존 조회, 저장한 상품, 날짜별 가격 기록 |
| `prices/` | 부품의 현재 가격과 가격 추이, SQLite 스냅샷 |
| `performance/` | 실측과 학습 모델을 이용한 FPS, DLSS·FSR·FG, 레이 트레이싱, 병목 |
| `recommendation/` | 예산과 목적에 맞는 세 가지 구성 탐색 |
| `web/` | HTTP 경로, 요청 검증, 응답 |

### 화면: `src/`

| 폴더 | 맡은 일 |
|---|---|
| `domain/` | 화면과 무관한 계산: 이름, 가격, 주소, 규격, 필터, 작업 점수, 가격 추이 |
| `state/` | 상태 저장소와 서버 요청 |
| `components/` | 화면을 이루는 부분과 그 스타일 |
| `screens/` | AI 자동 추천, 직접 사양 선택, 게임별 FPS 예측 화면 |

부품 선택은 상태 저장소에 보관하며 숨겨진 HTML 선택 요소에 의존하지 않습니다.

### 도구와 테스트

- `crawl_data.py`, `crawl_game_benchmarks.py`, `steam_hardware.py`, `train_model.py`, `scripts/`: 데이터 수집, 모델 학습, 검증을 위해 직접 실행하는 명령입니다.
- `tests/`: Python 회귀 검사, ES 모듈 기반 Node 검사, 화면 동작 검증을 제공합니다. Python 테스트 실행 도구는 DB와 시장 카탈로그를 임시 폴더에 복사하여 사용합니다.

### 동작 원칙

프론트엔드의 `src/state/store.js`는 상태 발행과 모듈 연결을 담당합니다. 상품 조회·필터는
`productBrowser.js`, 부품 선택·가격 갱신은 `buildSelection.js`, 직접 구성 FPS는
`manualFps.js`, 추천·가져오기는 `recommendations.js`에서 관리합니다. 각 모듈은 같은
요청 관리자를 사용하고 비동기 응답을 반영할 때 최신 상태와 요청 유효성을 확인합니다.
`requests.js`의 `runRequest`는 중복 요청의 완료 작업을 공유하고, 로딩·성공·오류
콜백을 연결합니다. 취소되거나 교체된 요청의 응답은 상태에 반영하지 않습니다.

상품 ID 조회는 검색 결과 → 보관한 선택 상품 → 기준 카탈로그 순서로 첫 항목을 찾으며,
정렬용 가격·이름은 상품별 한 번 계산합니다. 서버의 가격 이름 검색은 정확한 일치를
먼저 조회하고, 유사 이름은 기존 점수와 동점 우선순위를 유지하면서 선택될 수 있는
후보만 검증합니다. 저장 상품의 SQLite 캐시는 DB 본체와 WAL의 변경 및 파일 교체를
확인하여 갱신됩니다.

화면은 추천 견적으로 시작합니다. 다른 화면과 그래픽 상세는 필요할 때 로드하고, 화면 전환 후에도 입력과 선택 부품을 유지합니다. 새로운 검색 조건에는 완료된 판매처 조회 결과를 표시하며, 취소된 요청이나 이전 응답이 최신 상태를 덮어쓰지 않도록 처리합니다.

정적 빌드 자산은 해시 파일명과 gzip 압축을 사용합니다. HTML은 재검증하며, 가격·추천 응답은 브라우저에 저장하지 않습니다. 서버 내부의 짧은 조회 캐시와 기존 24시간 가격 유효기간은 별도로 적용하고 확인 시각과 오래된 가격 표시를 유지합니다.

제품의 `image_url`은 이미지 주소이며 구매 주소와 별개입니다. 기존 API 호환성을 위해
구매 주소의 `url`/`source_url` 별칭과 RAM의 DDR 세대를 뜻하는 `type`을 유지합니다.
부품 종류는 `component_type`/`part_type`으로 전달되며, 프론트엔드 경계에서 정규화됩니다.

현재 페이지에는 제품 가져오기 UI나 `/api/import/*` 라우트가 없습니다. 기존에 저장한 가져오기 상품을 읽는 카탈로그 경로는 유지됩니다.

HTTP 입력 검증은 `pcbuilder/web/requests.py`, 응답·보안 헤더는 `pcbuilder/web/transport.py`에서 관리합니다.
POST API는 `Content-Length`와 `application/json`을 요구하며, 64KiB 이하의 JSON 객체만 받습니다.
비정상 숫자·과도한 중첩·잘못된 요청은 4xx로 응답하고 내부 예외 내용은 서버 로그에만 기록합니다.
브라우저 API는 동일 출처에서 호출해야 하며, 개발 시에는 위의 Vite 프록시를 사용합니다.
다른 출처에 대한 무제한 CORS 허용은 제공하지 않습니다.

페이지 미리보기의 서버 조회는 HTTPS 다나와·컴퓨존 상품 상세 페이지로 제한하고,
리다이렉트에서도 판매처와 상품 식별자가 유지되는지 확인합니다. 그 외 주소는 전달된 제목만 표시합니다.
미리보기 캐시는 용량·항목 수·유효기간을 제한하며 호출자가 전달한 대체 제목은 캐시하지 않습니다.
이 제한은 [OWASP의 SSRF 방어 지침](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html)의
허용 목록 및 리다이렉트 검증 원칙을 따릅니다.

브라우저의 외부 링크 검증은 `src/domain/urls.js`, 숫자 변환은 `src/domain/numbers.js`를 공유합니다.
구매·출처 링크에는 HTTP(S) 주소만 사용하고, 누락된 관측값은 0으로 바꾸지 않습니다.
가격에 무한대나 잘못된 값이 들어오면 미확인으로 표시합니다.

`train_model.py`는 신경망 학습 대신 보정 JSON을 생성하는 독립 도구입니다.
`artifacts/`의 과거 모델 파일은 현재 서버가 로드하지 않지만, 출처 확인 전까지 보존합니다.
운영에는 `data/`의 기준 데이터와 `dist/` 빌드 파일이 필요합니다. 서체와 게임 아이콘은 빌드에 포함됩니다.
`.gjc/`, `node_modules/`, 로그, Python 캐시, 실행 중 생성되는 시장 캐시는 Git 추적 대상이 아닙니다.

직접 선택의 상세 조건은 같은 항목 내 OR, 항목 간 AND로 적용됩니다. 검색어 없이
필터를 선택하면 판매처 조건을 유지하면서 저장된 전체 카탈로그도 함께 검색합니다.

직접 선택에서는 CPU와 메인보드의 소켓을 정규화해 비교합니다. 소켓이 다르면
내 부품 구성 상단에 제품명과 소켓을 표시하고, 정보가 없으면 확인 필요로 안내합니다.
부품을 고르면 `POST /api/compatibility`가 추천과 같은 기준으로 메인보드·메모리·파워를 검사해,
맞지 않는 항목과 필요한 파워 용량을 내 부품 구성에 보여줍니다.
CPU를 변경해도 선택한 메인보드를 유지하며 다른 소켓의 제품도 계속 검색할 수 있습니다.
SSD 속도는 판매처에 기재된 순차 읽기·쓰기 MB/s이며, 누락된 사양은 `미확인`으로
분류합니다. M.2 폼팩터와 SATA/NVMe 인터페이스, 80 PLUS와 다른 인증은 구분합니다.


HTTP의 FPS 계산은 예측 결과를 DB에 쓰지 않습니다. 저장이 필요하면 `python3 scripts/precompute_game_predictions.py`를 별도로 실행하세요. 현재 실측·보정 자료에 없는 그래픽 옵션은 임의 수치로 생성하지 않습니다. 테스트의 검증된 보정 자료는 운영 데이터와 별도로 `tests/fixtures/`에 보관합니다.

DLSS·FSR·FG 계산은 전후 실측으로 학습한 `data/rendering_model.json`을 사용하고, 없으면 `data/rendering_calibration.json`의 측정값으로 보정합니다.
각 배율의 처리 비용과 CPU 제한을 반영하고, 실측과 다른 게임·구성의 예측은 상세 화면에 표시합니다.
보정 방식과 자료의 한계는 [계산 기준](docs/rendering-calibration.md),
이번 수정의 결과는 [DLSS·FSR·FG 검증 보고서](docs/rendering-fix-verification.md)를 참고하세요.
운영 서버에서 실제 FPS API를 연결한 화면 검증은
`FRONTEND_URL=http://127.0.0.1:4000 node tests/rendering.browser.mjs`로 실행합니다.
가격 추이 화면은 같은 방법으로 `tests/price-history.browser.mjs`를 실행해 확인합니다.
