# MOAMOA Supabase 배포 및 오픈 체크리스트

이 문서는 GitHub Pages 정적 홈페이지와 Supabase 프로젝트를 안전하게 연결하기 위한 운영 절차입니다.

- 프로젝트 URL: https://gugyczralmtvowfhulqe.supabase.co
- 홈페이지: https://hongjw321.github.io/moamoa/
- 브라우저에 공개 가능한 키: publishable/anon key만 사용
- 절대 브라우저, GitHub 저장소, Windows EXE에 넣지 말 것: service_role / secret key

## 1. SQL 마이그레이션

Supabase Dashboard에서 해당 프로젝트를 선택하고 **SQL Editor**를 엽니다.

다음 순서로 저장소의 SQL 파일 전체를 각각 실행합니다.

1. `supabase-schema.sql` — 사용자별 데이터 테이블과 RLS 정책
2. `supabase-admin-operations.sql` — 운영 공지 및 활동/오류 로그
3. `supabase-admin-accounts.sql` — 관리자 계정
4. `supabase-admin-capabilities.sql` — 세부 관리자 권한
5. `supabase-admin-security-events.sql` — 보안 이벤트
6. `supabase-moamoa-server-validation.sql` — 서버 승인 무료 뽑기 및 한국 시간 기준 출석 원장
7. `supabase-moamoa-commerce.sql` — 상품 카탈로그/재고, 관리자 전용 주문 원장 및 공개 읽기 전용 상품 이미지 버킷

재실행 가능하도록 작성된 스크립트라도 운영 DB에 적용하기 전에는 Supabase 백업 또는 복구 지점을 확보하고, 결과 메시지에 오류가 없는지 확인합니다. 기존 데이터 이관은 중복을 건너뛰도록 설계되어 있습니다.

### SQL 적용 후 확인

SQL Editor에서 다음 확인 쿼리를 실행합니다.

```sql
select to_regclass('public.user_data') as user_data,
       to_regclass('public.moamoa_gacha_draws') as gacha_draws,
       to_regclass('public.moamoa_attendance') as attendance,
       to_regclass('public.moamoa_products') as products,
       to_regclass('public.moamoa_orders') as orders;

select routine_name
from information_schema.routines
where routine_schema = 'public'
  and routine_name in ('draw_free_character', 'claim_daily_attendance')
order by routine_name;
```

다섯 테이블 이름과 두 함수가 모두 조회되어야 합니다. 상품 카탈로그는 비활성 상품이 익명 사용자에게 노출되지 않는지 확인하고, 주문 테이블은 anon/authenticated 권한으로 직접 조회할 수 없는지 확인합니다. 실제 사용자 계정으로 무료 뽑기 1회, 같은 계정의 재시도, 출석 1회, 같은 날짜 재시도를 각각 확인합니다. 두 번째 뽑기/출석 요청은 기존 결과를 반환해야 하며 중복 지급이 없어야 합니다.

## 2. Edge Functions 배포

Supabase Dashboard > Edge Functions에서 다음 함수를 배포합니다.

### admin-users
- 소스: `supabase/functions/admin-users/index.ts`
- 상품·주문 관리 및 상품 이미지 업로드 기능을 사용하려면 최신 Edge Function을 재배포해야 합니다. 이미지 업로드는 `products_manage` 권한으로만 가능하며 JPG/PNG/WebP 최대 3MB를 허용합니다. Storage 버킷은 공개 읽기 전용이며 업로드는 service_role을 사용하는 관리자 함수만 수행합니다. 일반 관리자에게는 `products_manage`, `orders_read`, `orders_manage` 권한을 필요한 범위만 선택해 부여합니다.
- 관리자 프로그램 v1.31.0의 회원별 활동 이력 조회(`list_member_activity_logs`)를 사용하려면 이 Edge Function을 최신 저장소 코드로 다시 배포해야 합니다. 별도 SQL 변경은 없으며 `activity_logs_read` 권한을 서버에서 검사합니다.
- JWT verification: 활성화
- 필수 Secrets:
  - `MOAMOA_ADMIN_EMAILS`: 관리자 이메일 allowlist, 쉼표로 구분
  - `SUPABASE_SERVICE_ROLE_KEY`: Supabase 서버 Secret에만 저장
- 선택 Secret:
  - `MOAMOA_SUPER_ADMIN_EMAILS`: 최고 관리자 이메일 allowlist
- 프로젝트의 현재 키 설정에 따라 `SUPABASE_PUBLISHABLE_KEYS` / `SUPABASE_SECRET_KEYS` JSON secret을 사용하거나, 플랫폼이 제공하는 기본 `SUPABASE_ANON_KEY` / `SUPABASE_SERVICE_ROLE_KEY`를 사용할 수 있습니다.

관리자 이메일은 실제 로그인 이메일과 정확히 일치해야 합니다. 최고 관리자 이메일을 지정하지 않으면 최고 관리자 승격을 시도하지 않습니다.

### delete-account
- 소스: `supabase/functions/delete-account/index.ts`
- 함수 이름: `delete-account`
- JWT verification: 활성화
- Edge Function 서버에 `SUPABASE_SERVICE_ROLE_KEY`가 설정되어 있어야 합니다.
- 서비스 역할 키는 브라우저나 GitHub 저장소에 넣지 않습니다.

`auth.html`의 로그인 상태 화면에 회원 탈퇴 버튼이 표시됩니다. 탈퇴는 브라우저에서 2단계 확인 후 `delete-account` 함수를 호출하며, 함수는 전달된 세션 토큰으로 사용자를 다시 검증한 뒤 해당 사용자 ID만 삭제합니다. 함수 배포 전에는 탈퇴 요청이 성공하지 않으며, 운영 계정이 아닌 별도 테스트 계정으로 먼저 확인해야 합니다.\n\n배포 후 로그인한 테스트 계정으로 회원 탈퇴를 검증합니다. 테스트 계정은 운영 계정이 아닌 별도 계정을 사용하고, 삭제 후 Auth 사용자 및 연결된 사용자 데이터가 함께 삭제됐는지 확인합니다.

## 3. Auth 설정

Supabase Dashboard > Authentication > URL Configuration에서:

- Site URL: `https://hongjw321.github.io/moamoa`
- Redirect URL 허용 목록: `https://hongjw321.github.io/moamoa/**`

이메일 확인 기능을 켠 경우 실제 이메일 수신과 확인 링크 이동을 테스트합니다. SMTP를 별도로 구성하지 않았다면 기본 이메일 발송 제한이 있을 수 있습니다.

## 4. 보안 및 기능 테스트

- 테스트 계정 A는 자신의 `user_data`만 읽고 쓸 수 있어야 합니다.
- 테스트 계정 B에서 A의 사용자 ID를 지정한 읽기/수정 요청은 거부되어야 합니다.
- 비로그인 사용자는 서버 RPC 무료 뽑기/출석 함수를 실행할 수 없어야 합니다.
- 한 계정은 무료 뽑기를 한 번만 받을 수 있어야 합니다.
- 한 계정은 한국 시간 날짜별 출석을 한 번만 받을 수 있어야 합니다.
- 계정 전환 시 이전 사용자의 로컬 저장 데이터가 새 계정으로 섞이지 않아야 합니다.
- 백업 내보내기, SHA-256 검사, 복구 미리보기, 테스트 계정 복구를 검증합니다.
- 회원 탈퇴는 별도 테스트 계정에서만 실행합니다.

## 5. 실제 판매 오픈 전

홈페이지는 로그인 회원의 주문 생성 및 15분 재고 예약을 지원합니다. 토스페이먼츠 테스트 결제 연동이 추가되었으며 테스트 키만 허용합니다. 라이브 결제/환불은 비활성 상태이고, 미결제 예약은 자동 취소되어 재고가 복구됩니다.

실제 유료 판매 오픈 전에 별도 구현 및 검증할 항목:
- PG사 가맹점 계정 및 결제 승인/취소 API
- 결제 웹훅 서명 검증과 주문의 결제 상태 확정
- 중복 결제 방지, 부분 취소/환불, 환불 후 재고 정책
- 배송지/배송 정책, 청약철회 및 환불 정책
- 개인정보 처리방침, 이용약관, 사업자 정보의 실제 운영 정보 반영
- 테스트 계정으로 주문·취소·15분 만료·재고 복구 전 과정 검증

## 현재 자동화 한계

GitHub Actions는 홈페이지 코드 검사·Pages 배포·Windows 관리자 EXE 빌드를 수행합니다. 이 워크플로는 Supabase Dashboard의 SQL Editor나 Edge Functions를 대신 조작하지 않습니다. 따라서 위 SQL 적용과 Edge Function 배포는 프로젝트 소유자가 Supabase Dashboard에서 수행하고, 결과를 실제 테스트로 확인해야 합니다.


## 6. 주문 예약 및 쇼핑몰 주문 API
1. `supabase-moamoa-order-reservations.sql`을 적용합니다. 이 SQL은 주문 멱등성 키, 15분 재고 예약, 예약 만료 시 재고 복구 함수를 추가합니다.
2. Supabase Database Extensions에서 `pg_cron`이 활성화되고 `moamoa-expire-order-reservations` 작업이 매분 실행되는지 확인합니다.
3. `supabase/functions/storefront-orders/index.ts`를 `storefront-orders` 함수로 배포하고 JWT verification을 활성화합니다.
4. 주문 API는 로그인한 사용자만 호출할 수 있으며 주문 내역은 JWT의 사용자 ID로 제한됩니다.
5. 테스트 상품을 등록한 뒤 별도 테스트 계정으로 주문을 생성하고, 재고 차감·멱등성 재호출·15분 만료 후 재고 복구를 검증합니다.
6. 결제 PG가 연결되기 전 주문은 결제 대기 예약이며, 결제 승인·실제 판매·환불은 활성화되지 않습니다.

\n## 7. 토스페이먼츠 테스트 결제 설정 (실제 청구 없음)
1. 토스페이먼츠 개발자센터에 이메일로 가입하고 테스트 상점을 선택합니다. 사업자 계약 전에도 문서용 테스트 또는 개인 테스트 상점 키로 연동을 시험할 수 있습니다.
2. 개발자센터의 API 키 메뉴에서 같은 테스트 상점에 발급된 주문서형/결제창형 연동 키 쌍을 준비합니다. 클라이언트 키는 `test_gck_...`, 시크릿 키는 `test_gsk_...` 형태입니다.
3. Supabase Dashboard > Project Settings > Edge Functions > Secrets에 다음 두 값을 등록합니다.
   - `TOSS_CLIENT_KEY`: 테스트 클라이언트 키
   - `TOSS_SECRET_KEY`: 같은 상점의 테스트 시크릿 키
4. 두 키 모두 반드시 `test_`로 시작해야 합니다. 현재 서버 함수는 라이브 키를 의도적으로 거부합니다. 시크릿 키는 GitHub, 브라우저, `supabase-config.js`에 넣지 않습니다.
5. GitHub Pages 배포가 끝난 뒤 로그인 테스트 계정으로 상품을 주문하고, 결제 UI에서 테스트 결제를 진행합니다. 성공 리다이렉트 후 서버가 토스 승인 API 응답의 주문번호·금액·결제키를 검증하고 주문을 `paid`로 전환해야 합니다.
6. 개발자센터의 테스트 결제 내역에서 결과를 확인합니다. 테스트 키 결제는 실제 카드/계좌에서 금액이 차감되지 않습니다.
7. 현재 상품 테이블이 비어 있으면 관리자 프로그램에서 테스트용 상품을 별도로 등록해야 주문 테스트가 가능합니다. 실제 판매용 상품이 아닌 테스트 상품임을 표시하고 테스트 후 비활성화/삭제하세요.

현재 구현 범위:
- 브라우저 결제 UI에는 공개 가능한 테스트 클라이언트 키만 전달합니다.
- 시크릿 키는 Supabase Edge Function 환경변수에서만 읽습니다.
- 서버는 JWT 사용자 소유 주문, 서버 저장 금액, 15분 예약 만료, PG 승인 응답의 `DONE` 상태/주문번호/금액/결제키를 검증합니다.
- 중복 성공 리다이렉트는 동일 결제키의 기존 승인으로 안전하게 응답합니다.
- 라이브 키는 차단되어 있으며, 취소/환불 API 및 웹훅은 아직 구현되지 않았습니다.

## 8. Data API 최소 권한 및 기본 권한

2026-11-30 운영 프로젝트에 다음 권한 정리를 적용했습니다.

- `anon` / `authenticated`의 기존 공개 테이블 `TRUNCATE` 권한 제거
- 관리자 계정·관리자 로그·회원 활동 로그·출석·뽑기·주문 원장은 일반 API 역할의 직접 테이블 권한 제거
- 상품·공지사항은 읽기만 허용
- `user_data`는 로그인 사용자에게 SELECT/INSERT/UPDATE만 허용하며 실제 행 접근은 RLS 정책으로 제한
- `postgres` 역할이 향후 `public` 스키마에 생성하는 테이블·시퀀스·함수의 기본 권한에서 anon/authenticated/PUBLIC 접근 제거

권한 변경 후 실제 테이블 권한과 함수 EXECUTE 권한을 조회해 확인했습니다. `supabase_admin`은 Supabase 내부 역할이며 프로젝트 SQL 실행 역할로 기본 권한을 변경할 수 없었습니다. 따라서 내부 역할이 직접 만든 새 객체를 공개 API에 노출하기 전에는 해당 객체의 소유자와 ACL을 별도로 점검하고 필요한 권한만 명시적으로 부여해야 합니다. 기존 프로젝트 테이블에 대한 권한 정리는 적용되어 있습니다.

저장소의 `supabase-moamoa-server-validation.sql`에는 현재 적용한 권한 정책이 반영되어 있습니다. 향후 새 테이블이나 RPC를 추가할 때는 기본 권한을 그대로 신뢰하지 말고, RLS·테이블 GRANT·함수 EXECUTE를 각각 검토합니다.

## 9. 토스페이먼츠 결제 웹훅 (승인 결과 복구)
브라우저 성공 리다이렉트가 끊기거나 늦게 도착해도 결제 승인 상태를 서버에서 복구할 수 있도록 서명 검증 웹훅을 사용합니다.

1. `supabase/functions/toss-payment-webhook/index.ts`를 Supabase Edge Function `toss-payment-webhook`으로 배포합니다.
2. JWT verification은 **비활성화**합니다. 대신 함수가 토스 서명과 전송 시각(5분 이내)을 직접 검증합니다.
3. Supabase Edge Function Secrets에 다음 값을 설정합니다.
   - `TOSS_WEBHOOK_SECURITY_KEY`: 토스페이먼츠 개발자센터 웹훅 설정에서 발급·확인한 64자리 보안 키
   - `TOSS_SECRET_KEY`: 해당 상점의 API 시크릿 키 (테스트 결제 검증 시 테스트 키, 라이브 전환 시 같은 상점의 라이브 키)
   - Supabase 기본 `SUPABASE_URL` 및 `SUPABASE_SERVICE_ROLE_KEY` 또는 현재 프로젝트의 `SUPABASE_SECRET_KEYS` 설정도 필요합니다.
4. 토스페이먼츠 개발자센터의 웹훅 URL에 `https://gugyczralmtvowfhulqe.supabase.co/functions/v1/toss-payment-webhook`을 등록하고 `PAYMENT_STATUS_CHANGED` 이벤트를 선택합니다.
5. 테스트 결제에서 승인 상태가 `DONE`인 경우, 웹훅이 토스 결제 조회 API로 paymentKey·주문번호·금액을 재검증한 뒤 주문을 결제 완료로 전환하는지 확인합니다.
6. 서명 누락/위조, 5분보다 오래된 요청, 금액 불일치, 예약 만료 주문은 승인 처리하지 않습니다. 동일 결제 웹훅 재전송은 이미 결제 완료된 동일 paymentKey인지 확인해 멱등 처리합니다.

웹훅은 결제 승인 리다이렉트의 대체가 아니라 복구 경로입니다. 실제 판매 전에는 테스트 키로 정상 승인·중복 전송·서명 실패를 각각 검증하고, 라이브 키 전환 및 실제 웹훅 등록을 별도로 확인해야 합니다.
