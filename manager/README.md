# MOAMOA MANAGER

## Version 1.83.0 updates
- Wrapped each manager page in a resizable scroll area so smaller windows can reach content below the fold without requiring maximized mode.


## Version 1.82.0 updates
- Product SKUs are generated automatically for new products and product copies. Existing product SKUs are preserved when editing; operators no longer need to type internal product codes.


## Version 1.81.1 updates
- Fixed startup crash in compact navigation: the page selector now receives each navigation button's text instead of a QPushButton object.

# Version 1.81.0 updates
- Coupons can target lifetime purchase-frequency segments: pre-first-purchase (0), first purchase (1), repeat (2–4), loyal (5–9), and VIP (10+). The admin dashboard reports aggregate audience counts and confirmed sales without exporting member identifiers. Checkout validation is enforced by PostgreSQL, not only by the manager UI.


## Version 1.80.0 updates
- Coupon performance can now be filtered by an optional date range and exported as a UTF-8 CSV report with aggregate totals and per-coupon redemption/discount metrics. Exported coupon codes are protected against spreadsheet formula injection.


## Version 1.79.0 updates
- Added 5–9 purchase loyal-customer and 10+ purchase VIP segments, with member counts and confirmed sales in the admin report and formula-safe CSV export. The cumulative 5+ purchase metric remains available.
- Extended the admin-users API response with loyal/VIP member counts and sales; no database schema migration was required.

# Version 1.78.0 updates
- Added repeat-purchase segments for 2 purchases and 3–4 purchases, with member counts and confirmed sales in the admin report and CSV export.

# Version 1.77.0 updates
- Repeat-purchase analysis now reports one-time vs repeat buyers, member order count, average orders per member, repeat-order share and repeat-sales share.
- Added a formula-safe UTF-8 CSV summary export. Metrics are based on confirmed orders linked to member IDs; no customer identifiers are exported. Anonymous checkout orders remain in total sales but are excluded from member repeat-rate denominators.


## Version 1.76.0 updates
- Added responsive compact navigation: the sidebar collapses into a page selector below 900px window width, keeping all admin sections reachable on smaller screens.
- Navigation selection stays synchronized when switching between compact and desktop layouts.


Windows desktop administration app for the MOAMOA GitHub Pages project.

## Version 1.72.0 updates
- Added a product profitability CSV report with unit margin, sales margin rate, cost markup and flags for missing cost, unit loss and margins below 20%.
- Report excludes payment fees, discounts and shipping; estimates are not realized net profit.

# Version 1.71.0 updates
- Added a header-only product CSV template export.

# Version 1.75.0 updates
- Unified operations timeline now supports 7/30/90/365-day filters and requests expanded server-side member/admin activity history, capped at 5,000 records per stream. Duplicate admin entries are removed from the member stream. Admin audit access is gated by `activity_logs_read`; the existing default 200-record activity view remains unchanged.

# Version 1.74.0 updates
- Member purchase history now shows confirmed purchase count and amount, and exports the selected member's order history to formula-safe UTF-8 CSV. Cancelled, refunded, and pending-payment orders are excluded from confirmed purchase totals.

# Version 1.73.0 updates
- Current order page shows advisory alerts for payment pending over 24 hours, paid orders not entering preparation after 24 hours, preparation over 48 hours, and shipped orders without tracking numbers. Alerts are limited to the loaded page and never change order status.

# Version 1.72.0 updates
- Added a product profitability CSV report with unit margin, margin rate and markup; flags missing cost, unit loss and margins below 20%.

# Version 1.71.0 updates
- Added a header-only product CSV template export.

# Version 1.70.0 updates
- Bulk product CSV import uses the exported catalogue columns, validates SKU uniqueness, supplier references, numeric ranges and HTTPS image URLs before saving.
- Import is capped at 200 rows and 5MB, previews the batch, aborts on any validation error, and registers new products as inactive for safe review.

# Version 1.69.0 updates
- Coupon and homepage-promotion scheduling validates ISO 8601 timestamps and rejects malformed or reversed date windows before saving.

# Version 1.68.0 updates
- Product gallery manager: add HTTPS URLs, move images up/down to control storefront order, and remove entries without deleting stored files.
- Individual product option choice editor: add, rename, change extra price, and remove choices while preserving existing option groups.

# Version 1.67.0 updates
- Guided product-option editor: add, rename, remove groups; set required/optional; add choices and extra prices without JSON entry.
- Multi-file product gallery upload with existing-image preservation, per-file 3MB checks, and an eight-image limit.

# Version 1.66.0 updates
- Safe product duplication: copies catalogue details, gallery URLs and option groups into a new inactive draft with a unique SKU; database identity is never copied.

## Version 1.65.0 updates
- Local homepage design revision history: retain the latest 20 successful saves on this PC and restore a selected revision after confirmation.
- Revision history is explicitly local to the current Windows PC; it is not represented as cloud-synced or cross-device history.

## Version 1.64.0 updates
- Product catalogue search by SKU/name/category and filters for active state and fulfilment mode.
- Full product catalogue CSV export with spreadsheet-formula injection protection.
- Move selected homepage promotions up or down directly from the promotion manager.

## Build locally
1. Install 64-bit Python 3.11 or newer on Windows.
2. Open this folder and double-click `build_windows.bat`.
3. The executable is created under `dist\MOAMOA-Manager\MOAMOA-Manager.exe`.

## Production deployment
- Supabase SQL migrations, Edge Function deployment, Auth URL configuration and production verification: see the repository root [SUPABASE-DEPLOYMENT.md](../SUPABASE-DEPLOYMENT.md).
- The desktop manager does not deploy Supabase SQL or Edge Functions. Never store service_role/secret keys in the manager.

## First launch
- Supabase URL and browser-safe publishable/anon key are saved in `%APPDATA%\MOAMOA Manager\settings.json`.
- GitHub Fine-grained Personal Access Token is stored with Windows Credential Manager through Python keyring.
- Use the least privilege needed (repository metadata/content read and Actions read). Do not grant administration unless a later feature explicitly requires it.
- Never enter Supabase service_role/secret keys in this app.

## Current working features
- Current version: 1.76.0.
- Expanded homepage visual editor: shared logo/header/menu, footer, hero, section titles/order/visibility, theme colors, and optional popup. Includes PC/mobile preview, section move controls, one-click color theme presets, tabbed editing across 11 subpages, and a preview window with live-linked title/description/image editing, actual remote image rendering, and a direct link to the published website.
- Homepage design editor: edit hero copy, CTA, hero image, theme colors, and homepage section visibility/order from the Windows manager. Settings are stored in `moamoa_site_settings` and read publicly through a narrow RLS policy.
- Marketing manager: upload JPG/PNG/WebP banner artwork directly from the desktop app (max 3MB), then save it to the active homepage promotion/banner content. Files are stored in the existing public product-image bucket under a separate `promotions/` path; the admin API checks `promotions_manage`.
- Supplier fulfillment: internal jobs are queued when a MOAMOA order is paid; they are not transmitted to a supplier until a verified supplier API adapter is enabled.
- Supplier operations: product-to-supplier mapping, production/shipping lead times, expected unit cost, manual order-sheet CSV export, production stages, tracking numbers and delivery status.
- Supplier settlement: payable/paid/outstanding balances, settlement terms, overdue tracking, monthly summaries and manual payment records (records do not initiate bank transfers).
- POD SHOP onboarding: account approval is tracked separately from developer/API approval, sandbox verification and production approval. API credentials are not stored in the manager.
- Sales reporting: provisional gross margin, known supplier costs and per-order shipping/payment/other expense entry; incomplete cost data is clearly flagged.
- Product options: multiple gallery images and option groups with server-validated extra prices.
- Order safeguards: supplier-managed orders cannot be advanced manually through the customer order screen; fulfillment progress must be updated in the supplier operations tab.
- Latest Windows build must be produced from the same commit as the website/manager source; check the workflow run SHA before distributing an executable.
- Supabase Auth connectivity and GitHub repository / Actions deployment status.
- Authenticated admin API health check, including server-validated administrator role.
- Local backup freshness indicator, automatic-backup schedule status and stale-backup warning.
- Dashboard refresh for connection and backup status.
- Member management, permission-gated data export/restore, announcements, activity/error/security logs, operational analytics and reports.\n- Product catalogue, inventory, product image upload, order lookup and shipping status management.\n- Product and stock administration, plus direct JPG/PNG/WebP product image uploads (maximum 3MB) through the protected admin Edge Function.\n- Order and shipping status management; Toss test-payment approval is available only with test_ keys; live keys are blocked. Refund/cancellation API and payment webhooks are not yet implemented.
- Local automatic backups while the application is running and an administrator with `data_read` permission is signed in.

The local backup indicator reports files on this Windows PC only. It does not mean backups are uploaded to Supabase or GitHub. The admin API status requires an active administrator session.


## 회원 관리 API 설정 (필수)
회원 목록/수정/삭제는 Supabase Edge Function을 통해서만 실행합니다. EXE와 GitHub 저장소에는 service_role 키를 넣지 않습니다.

1. Supabase Dashboard > Edge Functions에서 `admin-users` 함수를 생성합니다.
2. 저장소의 `supabase/functions/admin-users/index.ts` 전체 내용을 붙여 넣고 Deploy 합니다.
3. Edge Function Secrets에 `MOAMOA_ADMIN_EMAILS`를 추가하고 관리자 로그인에 사용할 이메일 주소를 정확히 입력합니다. 여러 명이면 쉼표로 구분합니다.
4. `SUPABASE_SERVICE_ROLE_KEY`는 Supabase Edge Function Secrets에만 저장합니다. 이 키를 EXE, 웹사이트, GitHub 코드/Actions에 입력하지 마세요.
5. Edge Function의 JWT verification을 켜 둡니다.
6. EXE > 환경 설정에 Supabase URL과 publishable/anon key가 저장되어 있는지 확인합니다.
7. 회원 관리 화면에서 허용 목록에 등록한 이메일과 Supabase 비밀번호로 로그인합니다.

관리자 로그인 세션은 Windows 자격 증명 저장소에 저장됩니다. 비밀번호는 저장하지 않습니다. 회원 삭제는 되돌릴 수 없으며 해당 회원의 `user_data`도 외래 키의 ON DELETE CASCADE 설정에 따라 함께 삭제됩니다.

현재 회원 목록은 한 번에 최대 100명까지 표시합니다. 이메일·이름·닉네임 검색, 프로필(이름/닉네임/휴대폰/주소) 수정, 계정 영구 삭제를 지원합니다. 이메일 주소와 비밀번호 자체는 이 화면에서 수정하지 않습니다.


### v1.22.0
- 오류 메시지에서 이메일·UUID·URL·시간·숫자 식별값을 일반화해 반복 오류 유형을 묶어 집계합니다. 원본 오류 로그는 변경하지 않습니다.
- 운영 관리 > 오류 로그에 반복 오류 유형 TOP 10, 출처, 발생 건수, 최근 발생 시각을 표시합니다.
- 오류 유형 정규화, 출처별 분리, 요약 개수 상한에 대한 회귀 테스트를 추가했습니다.


### v1.23.0
- 복구 전에 서버 데이터와 백업 파일을 회원 ID·payload 기준으로 비교합니다.
- 신규 추가·기존 변경·동일·백업에 없는 기존 데이터 건수를 미리 표시합니다.
- 백업 파일에 없는 기존 회원 데이터는 삭제하지 않는다는 점을 복구 전 명시합니다.
- 영향도 미리보기 후 취소하면 서버 데이터 변경 없이 종료하며 취소 이력을 남깁니다.
- 비교 분류 및 원본 데이터 불변성 회귀 테스트를 추가했습니다.


### v1.24.0
- 오류 로그 화면에 최근 14일 일별 발생 건수를 표시합니다. 발생이 없던 날짜도 0건으로 표시하며, 잘못된 시각 형식은 집계에서 제외합니다.
- 로컬 백업 이력에서 전체 백업 파일을 한 번에 검사하는 기능을 추가했습니다.
- 일괄 검사는 백업 형식·레코드 구조·중복 회원 ID·SHA-256 체크섬을 확인하며, 파일을 수정하거나 삭제하지 않습니다.
- 100MB 초과 파일과 심볼릭 링크는 검사 대상에서 제외하거나 건너뜁니다.
- 오류 추이 및 백업 무결성 검증 회귀 테스트를 추가했습니다.


### v1.25.0
- 백업 일괄 검사에서 체크섬이 없는 구버전 백업을 손상 파일로 오인하지 않도록 구조 검사 통과와 SHA-256 검증 통과를 분리합니다.
- 검사 결과에 SHA-256 정상, 구버전 구조 정상, 문제, 건너뜀 건수를 각각 표시합니다.
- 단일 백업 검사와 동일하게 구버전 파일은 구조만 확인하고 체크섬 미검증 상태임을 명확히 안내합니다.
- 구버전 백업 검증 회귀 테스트를 추가했습니다.


### v1.26.0
- 최고 관리자 전용 관리자 활동 분석에 관리자별 전체 작업 건수와 주의 작업 건수를 분리 표시합니다.
- 회원 계정 삭제, 회원 차단, 관리자 권한 변경, 관리자 비활성화, 데이터 복구를 주의 작업으로 집계합니다.
- 주의 작업 건수가 많은 관리자부터 정렬하고 최근 활동 시각을 함께 표시합니다.
- 최근 최대 500건의 감사 로그 범위 내 집계임을 상태 문구에 명시합니다.
- 관리자별 집계, actor_email 대체 필드 및 비정상 행 처리 회귀 테스트를 추가했습니다.


### v1.27.0
- 대시보드에 운영 위험 신호를 추가해 기존 시스템 오류·보안 실패·백업/복구 실패·백업 파일 누락을 한 곳에서 확인합니다.
- 알림은 기존 서버 및 로컬 로그를 분석하는 참고 정보이며 자동 차단·자동 삭제를 실행하지 않습니다.
- 데이터 복구 실패 시 HTTP 인증/권한/요청 크기/호출 제한/서버 장애 유형별 확인 순서와 재시도 전 안전 점검을 안내합니다.
- 일부 복구 묶음이 이미 반영됐을 수 있는 경우 즉시 재실행하지 않도록 경고합니다.
- 운영 알림 분류 및 오류 안내 회귀 테스트를 추가했습니다.


### v1.28.0
- 관리자 대시보드에서 GitHub Actions 전체 실행 중 가장 최근 작업을 배포 상태로 오인하지 않도록 Pages 배포와 자동 품질 검사를 각각 분리해 표시합니다.
- Windows 프로그램 빌드 상태가 Pages 배포 상태에 섞이지 않도록 워크플로 이름과 실행 시각 기준으로 구분합니다.
- 워크플로 상태 선택 로직 회귀 테스트를 추가했습니다.


### v1.29.0
- 운영 위험 신호 센터에 짧은 시간 내 반복 로그인 및 반복 가입 탐지 결과를 통합했습니다.
- 회원 상세 화면에서 선택 회원의 최근 활동 이력을 표 형태로 확인하고 CSV로 저장할 수 있습니다. 민감정보 키는 내보내기 전에 제외합니다.
- 기존 회원 활동 로그에서 반복 패턴을 참고 신호로 표시하며 자동 차단이나 제재는 하지 않습니다.
- 회원 활동 이상 징후 통합 알림 회귀 테스트를 추가했습니다.

### v1.34.0
- 상품 등록·수정·판매 중지 및 재고 관리, 주문 조회·배송 상태 관리 화면을 추가했습니다.
- 주문 상태 변경은 서버에서 전이 규칙과 동시 변경을 검사합니다. 결제 완료/환불 상태는 관리자 화면에서 임의로 변경할 수 없습니다.
- 실제 PG 승인·웹훅·환불·주문 생성은 별도 연동 전까지 비활성 상태입니다.
- 판매 SQL 및 최신 admin-users Edge Function 배포가 필요합니다.


## v1.38.0
- 주문 검색: 주문번호·주문자·이메일 기준 서버 검색
- 주문 기간 필터: 시작일·종료일 검증 및 날짜 범위 조회
- 검색 조건 변경 시 페이지 초기화 및 필터 전체 초기화 기능


## v1.39.0
- 매출 통계 탭: 기간별 확정 주문 매출, 주문 건수, 평균 주문액, 상품별 판매 수량 및 일자별 매출
- 회원 관리: 선택 회원의 최근 구매 내역(최대 100건) 조회
- 상품 관리: 선택 상품의 관리자 변경 이력(최대 100건) 조회
- 상품 수정·판매 중지 시 변경 전후 핵심 필드가 감사 로그에 기록됨


## v1.40.0
- 매출 통계 화면에 일자별 매출 및 상품별 판매 TOP 차트 추가
- 최근 30일 매출 조회 바로가기 추가
- 매출 통계 CSV 내보내기 추가
- 품절·재고 부족 상품만 모은 재고 보충 CSV 내보내기 추가
- CSV 수식 삽입 공격 방지 처리를 통계·재고 내보내기에도 적용


## v1.41.0
- 회원 관리 화면에 누적 구매액 기반 회원 등급·구매 실적 조회 추가 (일반/실버/골드/VIP)
- 등급 기준: 실버 5만원, 골드 15만원, VIP 30만원; 다음 등급까지 남은 구매액 표시
- 확정 주문(결제 완료·배송 진행·배송 완료)만 합산하고 취소/환불은 제외
- 조회 상한 20,000건 도달 시 결과가 일부일 수 있음을 명시
- 마케팅 관리용 쿠폰·프로모션 데이터베이스 테이블을 추가했으며, 관리자 화면/고객 결제 적용은 다음 개발 단계에서 연결


## v1.42.0
- 마케팅 관리 메뉴에 쿠폰 및 프로모션 관리 화면 추가
- 쿠폰 등록·수정·활성/중지, 정률/정액 할인, 최소 주문액, 최대 할인액, 사용 한도, 기간 설정
- 프로모션 등록·수정·활성/중지, 제목·설명·이미지 URL·CTA 링크·정렬 순서·기간 설정
- 관리자 권한을 쿠폰 관리와 프로모션 관리로 분리하고 서버 측 capability 검사를 적용
- 쿠폰 할인 결제 적용 및 프로모션 고객 홈페이지 노출은 별도 스토어프론트 연동 전까지 비활성 안내


## v1.78.0
- 재구매 분석에 구매 횟수별 고객 세그먼트(2회, 3~4회, 5회 이상)를 추가했습니다.
- 각 세그먼트별 회원 수와 해당 회원의 확정 매출을 함께 표시합니다.
- 재구매 분석 CSV에도 세그먼트별 회원 수·매출을 포함합니다.
- 조회 기간 내 결제 완료·상품 준비·배송 중·배송 완료 주문 중 회원 ID가 연결된 주문을 고객별로 묶습니다.
- 세그먼트 집계는 개인정보를 노출하지 않으며 기존 주문 상태나 결제 데이터를 변경하지 않습니다.


## v1.79.0
- 단골 고객 분석을 5~9회 구매 고객과 10회 이상 VIP 고객으로 세분화했습니다.
- 각 그룹의 회원 수와 그룹 매출을 관리자 화면 및 CSV에 표시합니다.
- 기존 5회 이상 단골 누적 지표는 유지해 이전 리포트와 비교할 수 있습니다.
