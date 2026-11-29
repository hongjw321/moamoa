# MOAMOA — 모아모아

GitHub Pages와 Supabase를 사용하는 캐릭터 수집 서비스 및 Windows 운영 관리자 도구입니다.

## 서비스 주소
- 홈페이지: https://hongjw321.github.io/moamoa/
- 저장소: https://github.com/hongjw321/moamoa

## 홈페이지 기능
- 이메일 회원가입, 로그인, 이메일 인증, 비밀번호 재설정
- 이름·닉네임 필수 및 휴대폰·주소 선택 프로필
- 회원별 클라우드 데이터 저장 및 기기 간 동기화
- 무료 체험 뽑기, 캐릭터 도감/프로필, 수집 기록
- 출석 체크, 마이페이지, 장바구니 미리보기
- 운영 공지사항 표시
- 회원 탈퇴 UI 및 서버 함수 연동
- 이용약관/개인정보 처리방침 안내 페이지

## 설치형 웹앱 및 오프라인 지원
- 홈페이지를 지원 브라우저에서 홈 화면/앱으로 설치할 수 있도록 Web App Manifest를 제공합니다.
- Service Worker가 앱 셸과 방문한 정적 페이지·리소스를 캐시해 네트워크가 불안정할 때 기본 화면을 표시합니다.
- 오프라인 상태에서는 로그인, 무료 뽑기, 출석 체크, 클라우드 동기화가 작동하지 않습니다. 데이터 변경 작업은 인터넷 연결 후 이용해야 합니다.
- 배포 후 첫 방문 시 서비스 워커가 설치되며, 새 버전은 브라우저가 새 캐시를 준비한 뒤 적용합니다.

## Windows 관리자 프로그램
- 버전: 1.19.0
- 데이터 안전성 보강: 전체 회원·데이터 페이지 조회 한도 도달 시 부분 결과를 정상 완료로 오인하지 않고 중단하며, 복구 데이터의 50,000건·단일 레코드 4MB 제한을 사전 검사
- 복구 사전 검사 강화: 모든 레코드 형식·중복 회원 ID·요청 묶음 크기를 서버 변경 전에 전부 검증해 뒤쪽 오류로 인한 불필요한 부분 복구 방지
- 백업 내보내기 안정성: JSON 임시 파일 작성 후 원자적 교체로 저장하며, 복구 실패 이력을 백업 이벤트 로그에 기록
- 자동 회귀 테스트: 잘못된 후속 레코드·중복 ID·500건 묶음 분할·빈 복구·원자적 파일 저장 테스트를 CI에서 실행
- 자동 백업 정리 보호: 허용 보관 기간(7/30/90/180일)만 허용하고, 백업 폴더 바로 아래의 `MOAMOA_backup_*.json` 자동 백업만 정리하며 수동·외부 파일과 심볼릭 링크는 보존
- 자동 백업 보존 회귀 테스트: 만료/최근/수동/폴더 외부 파일 보호 및 백업 이벤트 로그 100건 상한 검증
- 백업 저장소 현황: 로컬 백업 파일 수·전체 용량·최근 파일 시각·파일 누락 이력 건수를 관리자 화면에서 확인
- 백업 저장소 현황 회귀 테스트: 파일 개수·용량·누락된 이력 참조 계산 검증
- 회원 활동 이상 징후 탐지: 최근 조회된 활동 로그에서 10분 내 반복 로그인(8회 이상), 60분 내 동일 이메일 반복 가입(3회 이상)을 참고 신호로 표시하며 자동 차단은 하지 않음
- 이상 징후 회귀 테스트: 반복 패턴 탐지, 정상 활동 미탐지, 잘못된 시각 데이터 무시 검증
- 로컬 설정·보안 이력 저장: 임시 파일 작성 후 원자적 교체 방식 적용
- 서버 분석 정확도 개선: 뽑기·출석 원장을 1,000건 단위 페이지네이션으로 전체 조회하여 과거의 1,000/2,000건 상한 제거
- 백업 안정성: 임시 파일 작성 후 원자적 교체로 저장, 마이크로초 단위 파일명, 백업 무결성 검사 시 100MB 제한 및 중복 회원 ID 차단
- 데이터 복구 사전 검사: 파일 크기 100MB 제한, 회원 ID·payload 구조 검사, 중복 회원 ID 차단, SHA-256 무결성 확인 및 복구 전 요약 표시
- 회원 무료 뽑기·출석체크 서버 검증 및 기존 기록 이관
- 서버 승인 무료 뽑기·출석 KPI와 캐릭터별 서버 승인/기존 기록 이관 통계
- 회원별 서버 뽑기·출석 요약 및 서버 검증 기록 CSV 내보내기
- 관리자 알림 센터: 회원 활동·시스템 오류·보안 이벤트 통합 조회(권한별 표시, 수동 새로고침)
- 운영 상태 점검: Supabase Auth, GitHub 저장소/배포, 로그인된 관리자 API 및 로컬 자동 백업 최신 상태 확인
- 대시보드 전체 회원·캐릭터·뽑기·출석·장바구니 통계(페이지 전체 수집)
- 캐릭터별 보유 회원 수·뽑기 기록 순위 및 보유 비율 분석(브라우저 저장 데이터 집계)
- Python / PySide6 기반 데스크톱 관리자
- 관리자 로그인 및 최고 관리자/일반 관리자 권한 분리
- 회원 검색·페이지 조회·정보 수정·차단·해제·삭제
- 회원 데이터 조회, 전체 백업/복구, JSON 내보내기
- 백업 SHA-256 무결성 검증, 복구 전 안전 백업, 백업 이력
- 자동 백업(프로그램 실행 및 권한 있는 관리자 로그인 중에만 작동)
- 공지사항 관리, 회원 활동 로그, 오류 로그, 운영 분석
- 관리자 계정 및 세부 권한 관리
- 로컬 PC 보안 이력 및 서버 중앙 보안 이벤트 조회
- CSV 및 PDF 운영 보고서
- Windows 빌드: [GitHub Actions](https://github.com/hongjw321/moamoa/actions/workflows/build-manager-windows.yml)

## Supabase 구성

### 브라우저 설정
1. `supabase-config.js`에 Supabase URL과 publishable/anon key를 설정합니다.
2. 브라우저에는 publishable/anon key만 사용합니다.
3. service_role key, secret key, 관리자 비밀번호를 저장소에 커밋하지 않습니다.

### SQL 스크립트
필요한 스크립트를 Supabase SQL Editor에서 실행합니다.
- `supabase-schema.sql`: 회원별 `user_data` 및 RLS
- `supabase-admin-operations.sql`: 공지, 활동 로그, 오류 로그, Auth 활동 트리거
- `supabase-admin-accounts.sql`: 관리자 계정 테이블
- `supabase-admin-capabilities.sql`: 관리자 세부 권한
- `supabase-admin-security-events.sql`: 중앙 보안 이벤트
- `supabase-moamoa-server-validation.sql`: 회원 무료 뽑기·출석체크 서버 검증 및 기존 사용 기록 이관

`supabase-moamoa-server-validation.sql`은 테이블·인덱스·권한·함수 생성 및 기존 기록 이관을 중복 실행에 안전하도록 작성했습니다. 최신 파일 전체를 다시 실행해도 기존 서버 기록을 덮어쓰지 않습니다. 다른 SQL 스크립트는 각 파일의 설명과 현재 DB 스키마를 확인한 뒤 적용합니다.

### Edge Functions
- `supabase/functions/admin-users/index.ts`: 관리자 API
- `supabase/functions/delete-account/index.ts`: 본인 계정 삭제
- `admin-users`: 서버 검증 뽑기/출석 기록의 관리자 조회 API
- 서버 뽑기·출석 조회는 최신 GitHub 코드 반영 후 Supabase Dashboard에서 Edge Function을 재배포해야 합니다.

저장소의 코드가 변경되어도 Supabase Edge Function은 자동 배포되지 않습니다. 변경 후 Supabase Dashboard에서 해당 함수 코드를 갱신하고 Deploy 해야 합니다.

### 관리자 보안 환경 변수
- `MOAMOA_ADMIN_EMAILS`: 관리자 이메일 allowlist
- `MOAMOA_SUPER_ADMIN_EMAILS`: 최고 관리자 이메일만 지정
- Supabase가 제공하는 URL, publishable/anon 및 service role/secret 환경 변수는 Supabase 환경에서만 사용

일반 관리자에게는 필요한 최소 권한만 부여합니다. 최고 관리자 이메일은 `MOAMOA_SUPER_ADMIN_EMAILS`로 별도 지정해야 합니다.

## 자동 검증 및 배포
- `MOAMOA Quality Checks`: JavaScript 구문, Python 구문, HTML의 정적 로컬 자산 경로 검사
- GitHub Pages: 홈페이지 배포
- Build MOAMOA Manager (Windows): Windows 실행 파일 빌드

각 workflow가 성공했는지 GitHub 저장소의 Actions에서 확인합니다. Pages 배포 성공은 웹 정적 파일 배포를 의미하며 Supabase Edge Function 배포까지 의미하지는 않습니다.

## 현재 운영상 제한 — 반드시 확인

이 프로젝트는 현재 운영 가능한 MVP 단계이며, 결제/유료 서비스를 제공하는 상용 완성본은 아닙니다.

- Supabase에 로그인한 회원의 무료 뽑기와 출석체크는 `supabase-moamoa-server-validation.sql` 적용 및 최신 `admin-users` Edge Function 배포 후 서버에서 승인됩니다. 비회원 체험은 브라우저 로컬 데모이며 보안·공정성 검증 대상이 아닙니다. 서버 검증 뽑기는 계정당 1회, 출석은 한국 시간 기준 하루 1회로 제한됩니다.
- 클라우드 동기화는 회원별 저장 데이터 MVP입니다. 계정 전환 시 다른 사용자의 로컬 데이터가 새 계정에 업로드되지 않도록 분리하고, 클라우드 데이터를 불러오지 못한 경우 동기화 쓰기를 중지합니다.
- 샵은 상품 미리보기와 장바구니 데모입니다. 결제, 주문 생성, 재고, 배송, 환불 기능이 없습니다.
- 자동 백업은 관리자 프로그램이 실행 중이고 `data_read` 권한이 있는 관리자가 로그인한 동안에만 작동합니다. PC가 꺼져 있거나 프로그램이 종료된 동안에는 실행되지 않습니다.
- 관리자 중앙 보안 이벤트는 인증 성공과 등록되지 않았거나 비활성화된 계정의 접근 거부를 기록합니다. 모든 로그인 실패/네트워크 오류를 중앙에서 수집하는 기능은 아닙니다.
- 대량 데이터 복구는 여러 묶음으로 순차 처리합니다. 전체 복구가 하나의 원자적 트랜잭션으로 실행되는 것은 아니며, 중간 오류 시 앞선 묶음은 이미 반영됐을 수 있습니다. 복구 전 안전 백업을 확인해야 합니다.
- 회원 탈퇴는 `delete-account` Edge Function 배포 및 실제 테스트가 완료되어야 합니다.
- `terms.html` 및 `privacy.html`은 검토용 초안입니다. 운영자 정보, 연락처, 개인정보 보유기간, Supabase 국외 이전 여부 등을 확정하고 법률 검토 후 실제 공개해야 합니다.

## 회원 탈퇴 Edge Function 배포
1. Supabase Dashboard > Edge Functions에서 `delete-account` 함수를 생성합니다.
2. `supabase/functions/delete-account/index.ts` 내용을 배포합니다.
3. Edge Function Secrets에 `SUPABASE_SERVICE_ROLE_KEY`를 설정합니다. 키를 GitHub나 브라우저 코드에 넣지 않습니다.
4. JWT verification을 활성화합니다.
5. 테스트 계정으로 탈퇴를 실행하고 Supabase Auth Users 및 `user_data`에서 계정과 연결 데이터 삭제를 확인합니다.

## 운영 전 최종 체크리스트
- [ ] `supabase-moamoa-server-validation.sql` 적용 및 기존 뽑기/출석 기록 이관 확인
- [ ] 최신 `admin-users` 및 `delete-account` Edge Function 배포
- [ ] 최고 관리자 이메일과 일반 관리자 권한 확인
- [ ] 회원가입·이메일 인증·로그인·비밀번호 재설정 테스트
- [ ] 본인 데이터만 읽고 쓸 수 있는지 RLS 교차 계정 테스트
- [ ] 계정 전환/클라우드 장애 상황에서 데이터 분리 테스트
- [ ] 백업 전체 내보내기·무결성 검증·복구 테스트
- [ ] 회원 탈퇴 후 Auth 계정과 `user_data` 삭제 확인
- [ ] 모바일/PC 브라우저 실제 화면 QA
- [ ] 개인정보 처리방침 및 이용약관 확정
- [ ] 유료화 전 서버 측 뽑기, 제한, 보상 원장, 결제/주문/환불 기능 별도 구현
