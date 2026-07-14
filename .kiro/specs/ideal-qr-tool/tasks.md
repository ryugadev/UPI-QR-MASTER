# Implementation Plan: iDEAL QR Tool

## Overview

Triển khai project độc lập hoàn toàn `ideal_qr_tool/` (Backend FastAPI/Python + Frontend Vue 3/Vite/TypeScript, SQLite riêng), theo đúng Payment_Module_Boundary: `core/` (DB engine, Settings Store, ProxyPool, AccountSessionCache, Job_Manager, interface `PaymentFlowHandler`, auth, redaction) được xây dựng trước và không phụ thuộc `payments/ideal/`; sau đó `payments/ideal/` implement toàn bộ logic nghiệp vụ (login → checkout → Stripe → approve/redirect → initiate iDEAL → chọn issuer → vẽ QR) và tự đăng ký vào `core/` qua side-effect import; tiếp theo là tầng `api/` (FastAPI routes) và Frontend Vue (Single_Screen_UI); cuối cùng là integration test end-to-end và kiểm tra kiến trúc/bảo mật.

Ngôn ngữ implementation: **Python 3.11+** (backend, đã chỉ định trong design.md — FastAPI, httpx, hypothesis) và **TypeScript/Vue 3** (frontend — Pinia, fast-check).

## Tasks

- [x] 1. Scaffold Backend Python project
  - [x] 1.1 Tạo `ideal_qr_tool/backend/pyproject.toml` và cấu trúc thư mục `backend/app/{core,payments/ideal,api}` (kèm `__init__.py` rỗng ở mỗi package)
    - Khai báo dependency: `fastapi`, `httpx`, `qrcode`, `Pillow`, `aiosqlite`, `sse-starlette` (hoặc tương đương), `pydantic`
    - Khai báo dev-dependency: `hypothesis`, `pytest`, `pytest-asyncio`, `respx`
    - _Requirements: 13.1, 13.2, 13.3_
  - [x] 1.2 Tạo `backend/runtime/` (gitignored, chứa SQLite file/QR PNG/session cache) và `backend/tests/{unit,property,integration}/` (kèm `__init__.py`/`conftest.py` cơ bản)
    - Thêm `runtime/` vào `.gitignore` của `ideal_qr_tool/`
    - _Requirements: 7.3, 10.1_

- [x] 2. Scaffold Frontend Vue project
  - [x] 2.1 Tạo `ideal_qr_tool/frontend/package.json`, `vite.config.ts`, cấu trúc `frontend/src/{components,composables}` và `main.ts`
    - Khai báo dependency: `vue`, `pinia`
    - Khai báo dev-dependency: `vitest`, `fast-check`, `typescript`
    - _Requirements: 12.1_

## Phase 1: Core Infrastructure (`core/`)

- [x] 3. DB engine và exception hierarchy chung
  - [x] 3.1 Implement `core/db.py` — `DbEngine` (connection factory `sqlite3`/`aiosqlite`, schema init bảng `settings` + index)
    - _Requirements: 11.1, 11.6_
  - [x] 3.2 Implement `core/errors.py` — `ProxyExhaustedError`, `SettingsValidationError` (base cho lỗi thuộc `core/`, không kế thừa `IdealFlowError`)
    - _Requirements: 9.4, 11.3, 11.4_

- [x] 4. Sensitive_Data_Redaction helper
  - [x] 4.1 Implement `core/redaction.py` — `redact_dict(payload)` và `redact_message(message, known_secrets)`, dùng chung `_SENSITIVE_FIELD_NAMES`
    - _Requirements: 1.9, 3.6, 4.9, 14.8_
  - [x] 4.2 Property test cho redaction (Property 5)
    - **Property 5: Sensitive_Data_Redaction bao trùm mọi trường nhạy cảm**
    - Dùng `hypothesis`, chèn ngẫu nhiên giá trị nhạy cảm vào chuỗi/dict tại vị trí bất kỳ, assert output không còn chứa giá trị thô
    - **Validates: Requirements 1.9, 3.6, 4.9, 14.8**

- [x] 5. Settings Store
  - [x] 5.1 Implement `core/settings_store.py` — `SettingsRepository` (`register_namespace`, `get`, `set`, `bulk_get`, `bulk_set`, `list`, `TypeConstraint` dataclass)
    - Validate whitelist + type constraint trước khi ghi; raise `SettingsValidationError` khi vi phạm, giữ giá trị cũ
    - Đăng ký sẵn namespace `proxy.*`, `session_cache.*`, `web.*` (theo bảng whitelist Requirement 11.7)
    - _Requirements: 9.1, 10.1, 11.1, 11.2, 11.3, 11.4, 11.6, 11.7_
  - [x] 5.2 Property test Settings validate đúng whitelist + type constraint (Property 38)
    - **Property 38: Settings Store validate đúng theo whitelist + type constraint cho toàn bộ key**
    - Dùng `hypothesis`, tham số hoá theo mọi key thuộc bảng Requirement 11.7 × giá trị hợp lệ/không hợp lệ theo constraint
    - **Validates: Requirements 2.5, 6.5, 6.6, 8.3, 8.9, 9.1, 10.1, 11.3**
  - [x] 5.3 Property test Settings từ chối key ngoài whitelist (Property 39)
    - **Property 39: Settings Store từ chối key ngoài whitelist**
    - Dùng `hypothesis`, sinh chuỗi key ngẫu nhiên không thuộc whitelist
    - **Validates: Requirements 11.4**
  - [x] 5.4 Property test Settings persistence round-trip qua restart (Property 40)
    - **Property 40: Settings Store persistence round-trip qua restart**
    - Dùng `hypothesis`, `set` toàn bộ rồi đóng/mở lại `SettingsRepository` trên cùng file SQLite, so sánh `get`
    - **Validates: Requirements 11.6**
  - [x] 5.5 Unit test whitelist đầy đủ 16 key đúng type/range như Requirement 11.7
    - Test từng key trong bảng whitelist có đúng type constraint đã đăng ký
    - _Requirements: 11.7_

- [x] 6. Proxy format và Proxy Pool
  - [x] 6.1 Implement `core/proxy_format.py` — hàm thuần `materialize_template(template, sid) -> str`
    - _Requirements: 9.7_
  - [x] 6.2 Property test materialize template (Property 31)
    - **Property 31: Materialize template {SID} không làm đổi phần còn lại của chuỗi**
    - Dùng `hypothesis`, sinh prefix/suffix/sid ngẫu nhiên, assert không còn literal `{SID}` và phần còn lại giữ nguyên
    - **Validates: Requirements 9.7**
  - [x] 6.3 Implement `core/proxy_pool.py` — `ProxyPool` (`ProxyLease`, `apply_settings`, `acquire`, `release`, `mark_dead`, `mark_alive`, `_materialize`)
    - `acquire` trả `None` khi Direct_Mode; raise `ProxyExhaustedError` khi hết proxy khả dụng
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.8_
  - [x] 6.4 Property test ProxyPool vận hành Direct_Mode hợp lệ khi danh sách rỗng (Property 26)
    - **Property 26: ProxyPool vận hành Direct_Mode hợp lệ khi danh sách rỗng**
    - Dùng `hypothesis`, gọi `acquire` liên tiếp N lần khi `proxy.list` rỗng, assert luôn trả `None`, không raise
    - **Validates: Requirements 9.2**
  - [x] 6.5 Property test ProxyPool tôn trọng giới hạn lease đồng thời trên mỗi proxy (Property 27)
    - **Property 27: ProxyPool tôn trọng giới hạn lease đồng thời trên mỗi proxy**
    - Dùng `hypothesis`, sinh danh sách proxy + `max_leases_per_proxy` ngẫu nhiên, kiểm tra bất biến `<= L` và thứ tự cyclic round-robin
    - **Validates: Requirements 9.3**
  - [x] 6.6 Property test ProxyPool áp dụng Fail_Fast ngay khi hết proxy khả dụng (Property 28)
    - **Property 28: ProxyPool áp dụng Fail_Fast ngay khi hết proxy khả dụng**
    - Dùng `hypothesis`, sinh trạng thái pool toàn dead/toàn full, assert `acquire` raise `ProxyExhaustedError` ngay lập tức
    - **Validates: Requirements 9.4**
  - [x] 6.7 Property test release lease khôi phục đúng trạng thái pool (Property 29)
    - **Property 29: Release lease khôi phục đúng trạng thái pool trước khi acquire**
    - Dùng `hypothesis`, `acquire` rồi `release` ngay, assert số lease active khôi phục về giá trị trước khi acquire
    - **Validates: Requirements 9.5**
  - [x] 6.8 Property test mark_dead/mark_alive round-trip (Property 30)
    - **Property 30: mark_dead/mark_alive round-trip loại và khôi phục proxy khỏi vòng xoay**
    - Dùng `hypothesis`, sinh số lỗi liên tiếp N ngẫu nhiên quanh `dead_threshold`
    - **Validates: Requirements 9.6**

- [x] 7. AccountSessionCache
  - [x] 7.1 Implement `core/session_cache.py` — `AccountSessionCache` (`apply_settings`, `get`, `save`, `clear`, `clear_all`, `CachedSession`)
    - Lỗi I/O trong `save` chỉ log warning, KHÔNG raise (ngoại lệ duy nhất của Fail_Fast_Policy)
    - _Requirements: 10.1, 10.2, 10.3, 10.5, 10.6, 10.7, 10.8, 10.9_
  - [x] 7.2 Property test AccountSessionCache round-trip theo TTL (Property 32)
    - **Property 32: AccountSessionCache round-trip theo TTL**
    - Dùng `hypothesis`, sinh `account_key`/payload/(T, T') quanh `session_cache.ttl_hours`
    - **Validates: Requirements 1.2, 10.2, 10.3, 10.5**
  - [x] 7.3 Property test revalidate thất bại luôn loại bỏ bản ghi cache (Property 33)
    - **Property 33: Revalidate thất bại luôn loại bỏ bản ghi cache**
    - Dùng `hypothesis`, giả lập kết quả `revalidate` true/false
    - **Validates: Requirements 10.4**
  - [x] 7.4 Property test `session_cache.enabled=false` khiến cache luôn bị bỏ qua (Property 34)
    - **Property 34: session_cache.enabled=false khiến cache luôn bị bỏ qua**
    - Dùng `hypothesis`, sinh `account_key`/payload ngẫu nhiên khi `enabled=false`
    - **Validates: Requirements 10.6**
  - [x] 7.5 Property test lỗi I/O khi ghi cache không bao giờ raise ra ngoài (Property 35)
    - **Property 35: Lỗi I/O khi ghi cache không bao giờ raise ra ngoài**
    - Dùng `hypothesis` + mock filesystem giả lập lỗi I/O trong `save`
    - **Validates: Requirements 10.7**
  - [x] 7.6 Property test clear cache 1 account là idempotent (Property 36)
    - **Property 36: Clear cache 1 account là idempotent**
    - Dùng `hypothesis`, gọi `clear` 2 lần liên tiếp trên `account_key` có/không có bản ghi
    - **Validates: Requirements 10.8**
  - [x] 7.7 Property test clear all xoá toàn bộ bản ghi cache (Property 37)
    - **Property 37: Clear all xoá toàn bộ bản ghi cache**
    - Dùng `hypothesis`, sinh tập `account_key` đã từng `save`
    - **Validates: Requirements 10.9**

- [x] 8. Interface `PaymentFlowHandler` và Job_Manager
  - [x] 8.1 Implement `core/payment_flow.py` — `JobStatus` enum, `Job`, `JobResult`, `CancellationToken` Protocol, `PaymentFlowHandler` Protocol
    - _Requirements: 13.2, 13.3_
  - [x] 8.2 Implement `core/sse.py` — SSE broadcaster (đăng ký client, broadcast event `job_status`/`job_log`)
    - _Requirements: 8.8_
  - [x] 8.3 Implement `core/job_manager.py` — `JobManager` (`register_handler`, `submit_batch`, `_scheduler_loop`, `stop`, `get_settings_snapshot_for_new_jobs`, `update_max_concurrent`)
    - Dùng `asyncio.Semaphore` rebuild theo `ideal.max_concurrent` (đọc qua callback generic `handler.get_max_concurrent_key()`, KHÔNG hardcode tên key `ideal.*`)
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7, 8.9, 11.2, 13.2, 13.5_
  - [x] 8.4 Property test xử lý batch dòng account bảo toàn tổng số và thứ tự (Property 23)
    - **Property 23: Xử lý batch dòng account bảo toàn tổng số và thứ tự**
    - Dùng `hypothesis`, sinh danh sách 0-500 dòng trộn hợp lệ/không hợp lệ ngẫu nhiên
    - **Validates: Requirements 8.1, 8.2**
  - [x] 8.5 Property test Job_Manager giữ đúng bất biến concurrency và tự bổ sung job khi có slot trống (Property 24)
    - **Property 24: Job_Manager giữ đúng bất biến concurrency và tự bổ sung job khi có slot trống**
    - Dùng `hypothesis` (model-based/stateful test), sinh chuỗi sự kiện tạo job/job kết thúc ngẫu nhiên với `ideal.max_concurrent = M` cố định
    - **Validates: Requirements 8.4, 8.5**
  - [x] 8.6 Property test stop job luôn chuyển stopped và giải phóng lease nếu có (Property 25)
    - **Property 25: Stop job luôn chuyển stopped và giải phóng lease nếu có**
    - Dùng `hypothesis`, sinh IdealJob ở `pending`/`running` có/không có ProxyLease
    - **Validates: Requirements 8.6**
  - [x] 8.7 Property test job mới không bị ảnh hưởng retroactive bởi thay đổi Settings sau khi đã tạo (Property 41)
    - **Property 41: Job mới không bị ảnh hưởng retroactive bởi thay đổi Settings sau khi đã tạo**
    - Dùng `hypothesis`, sinh thay đổi giá trị key xen giữa 2 lần tạo job
    - **Validates: Requirements 11.2**

- [x] 9. Auth middleware và startup security check
  - [x] 9.1 Implement `core/auth.py` — `require_auth_token` (FastAPI dependency, so khớp header `X-Auth-Token` với `web.auth_token`)
    - _Requirements: 14.5, 14.7_
  - [x] 9.2 Property test auth middleware chỉ cho qua khi header khớp chính xác web.auth_token (Property 43)
    - **Property 43: Auth middleware chỉ cho qua khi header khớp chính xác web.auth_token**
    - Dùng `hypothesis`, giả lập header ngẫu nhiên (rỗng/sai/đúng) với token T cố định
    - **Validates: Requirements 14.7**
  - [x] 9.3 Implement `core/startup_security.py` — `validate_startup_security(bind_host, auth_token)`
    - Raise fail-fast nếu bind non-loopback và token rỗng; cho phép start + log warning nếu loopback và token rỗng; luôn cho phép nếu token non-empty
    - _Requirements: 14.5, 14.6_
  - [x] 9.4 Property test chính sách bảo mật khởi động theo bind host và auth token (Property 42)
    - **Property 42: Chính sách bảo mật khởi động theo bind host và auth token**
    - Dùng `hypothesis`, sinh tổ hợp `(bind_host, web.auth_token)` ngẫu nhiên
    - **Validates: Requirements 14.5, 14.6**

- [x] 10. Checkpoint — Ensure all tests pass (core/)
  - Ensure all tests pass, ask the user if questions arise.

## Phase 2: `payments/ideal/`

- [x] 11. Exception hierarchy iDEAL
  - [x] 11.1 Implement `payments/ideal/errors.py` — `IdealFlowError` base + subclasses (`LoginError`, `RequiredFieldMissingError`, `StripeRetryExhaustedError`, `AddressValidationRejectedError`, `ConfirmInvalidResponseError`, `ApproveFailedError`, `RefreshPollExhaustedError`, `RedirectValidationError`, `InvalidTransactionViewError`, `NoIssuerAvailableError`, `QrRenderError`)
    - Mọi subclass mang `error_code` non-empty và `step`
    - _Requirements: 1.4, 1.7, 2.2, 2.4, 2.6, 3.4, 3.5, 4.2, 4.6, 4.8, 5.5, 5.6, 6.3, 7.6, 14.1, 14.3, 14.4_

- [x] 12. Domain models
  - [x] 12.1 Implement `payments/ideal/models.py` — `ParsedAccount`, `SessionBundle`, `CheckoutSession`, `StripePaymentPageInit`, `StripeElementsSession`, `BillingAddress`, `DeviceProfile`, `IssuerBank`, `IdealTransactionInitiate` (kèm hàm parse mỗi model từ response dict, raise `RequiredFieldMissingError` khi thiếu field bắt buộc)
    - _Requirements: 1.6, 1.7, 2.2, 2.4, 5.4, 5.7_
  - [x] 12.2 Property test response bắt buộc thiếu field → Fail_Fast (Property 3)
    - **Property 3: Response bắt buộc thiếu field → Fail_Fast (tham số hoá theo model)**
    - Dùng `hypothesis`, tham số hoá theo mỗi model (`CheckoutSession`, `StripePaymentPageInit`, `StripeElementsSession`, `IdealTransactionInitiate`), sinh dict ngẫu nhiên rồi xoá ngẫu nhiên 1 field bắt buộc
    - **Validates: Requirements 1.7, 2.2, 2.4, 5.6**

- [x] 13. IdealProfileGenerator
  - [x] 13.1 Implement `payments/ideal/profile_generator.py` — `IdealProfileGenerator.generate(email) -> BillingAddress` (locale NL)
    - _Requirements: 3.1_
  - [x] 13.2 Property test IdealProfileGenerator luôn sinh BillingAddress hợp lệ theo locale NL (Property 7)
    - **Property 7: IdealProfileGenerator luôn sinh BillingAddress hợp lệ theo locale NL**
    - Dùng `hypothesis`, sinh email hợp lệ ngẫu nhiên (RFC 5322 subset)
    - **Validates: Requirements 3.1**

- [x] 14. DeviceProfileAllocator
  - [x] 14.1 Implement `payments/ideal/device_profile.py` — `DeviceProfileAllocator` (`validate_profile`, `pick_for_job`)
    - `pick_for_job` cache kết quả trong scope 1 lần chạy `IdealFlowHandler.run()` cho cùng `job_id`
    - _Requirements: 5.1, 5.2, 5.3_
  - [x] 14.2 Property test DeviceProfile cố định trong vòng đời 1 job (Property 15)
    - **Property 15: DeviceProfile cố định trong vòng đời 1 job**
    - Dùng `hypothesis`, sinh `job_id` + danh sách `ideal.device_profiles` ngẫu nhiên (≥ 1 phần tử)
    - **Validates: Requirements 5.1, 5.3**
  - [x] 14.3 Property test validate DeviceProfile locale NL tại thời điểm lưu (Property 16)
    - **Property 16: Validate DeviceProfile locale NL tại thời điểm lưu**
    - Dùng `hypothesis`, sinh DeviceProfile ngẫu nhiên (locale đúng/sai)
    - **Validates: Requirements 5.2**

- [x] 15. ChatgptClient — login/checkout
  - [x] 15.1 Implement `payments/ideal/chatgpt_client.py` — `parse_account_line`, `classify_login_error`, `login`, `revalidate` (dùng `httpx.AsyncClient`, tích hợp `AccountSessionCache`)
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 10.4_
  - [x] 15.2 Property test parse account line nhận diện đúng 2 định dạng (Property 1)
    - **Property 1: Parse account line nhận diện đúng 2 định dạng**
    - Dùng `hypothesis`, sinh dòng hợp lệ theo cả 2 định dạng (`email|password|totp_secret` với totp_secret có thể rỗng, hoặc `email|access_token`)
    - **Validates: Requirements 1.1**
  - [x] 15.3 Property test phân loại nguyên nhân đăng nhập thất bại (Property 2)
    - **Property 2: Phân loại nguyên nhân đăng nhập thất bại**
    - Dùng `hypothesis`, sinh response lỗi giả lập thuộc 4 nhóm (`invalid_credential`, `mfa_required`, `account_locked`, `network_error`)
    - **Validates: Requirements 1.4**
  - [x] 15.4 Implement `payments/ideal/chatgpt_client.py` — `create_checkout` (billing NL/EUR) và `approve` (gọi đúng 1 lần, KHÔNG tự retry)
    - _Requirements: 1.5, 1.6, 1.8, 1.9, 4.1, 4.2_
  - [x] 15.5 Property test processor_entity khác giá trị mong đợi không làm fail flow (Property 4)
    - **Property 4: processor_entity khác giá trị mong đợi không làm fail flow**
    - Dùng `hypothesis`, sinh giá trị `processor_entity` non-empty bất kỳ
    - **Validates: Requirements 1.8**
  - [x] 15.6 Property test approve được gọi tối đa 1 lần cho mỗi lượt thử (Property 11)
    - **Property 11: Approve được gọi tối đa 1 lần cho mỗi lượt thử**
    - Dùng `hypothesis`, sinh response `approve` giả lập (thành công/lỗi kết nối/HTTP 4xx-5xx/200 thiếu `result=approved`), đếm call count qua mock
    - **Validates: Requirements 4.1, 4.2**

- [x] 16. StripeClient — init/elements
  - [x] 16.1 Implement `payments/ideal/stripe_client.py` — `init`, `elements_sessions`, `_bounded_retry` (retry tuyến tính có giới hạn cho lỗi mạng/5xx, không retry 4xx/lỗi validate)
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8_
  - [x] 16.2 Property test Stripe request retry-with-backoff có giới hạn, không retry lỗi validate/4xx (Property 6)
    - **Property 6: Stripe request retry-with-backoff có giới hạn, không retry lỗi validate/4xx**
    - Dùng `hypothesis`, sinh chuỗi kết quả giả lập (`timeout`/`5xx`/`4xx`/`ok`) cho `init` hoặc `elements/sessions`
    - **Validates: Requirements 2.6**
  - [x] 16.3 Implement `payments/ideal/stripe_client.py` — `confirm`, `_build_confirm_request` (tính `js_checksum`/`rv_timestamp` nội bộ, `passive_captcha_token` rỗng mặc định)
    - _Requirements: 3.2, 3.3, 3.4, 3.5, 3.6, 3.7_
  - [x] 16.4 Property test request confirm luôn chứa đầy đủ BillingAddress + type=ideal (Property 8)
    - **Property 8: Request confirm luôn chứa đầy đủ BillingAddress + type=ideal**
    - Dùng `hypothesis`, sinh `BillingAddress` hợp lệ ngẫu nhiên
    - **Validates: Requirements 3.2**
  - [x] 16.5 Property test lỗi validate địa chỉ từ Stripe luôn dẫn tới Fail_Fast kèm đúng field bị từ chối (Property 9)
    - **Property 9: Lỗi validate địa chỉ từ Stripe luôn dẫn tới Fail_Fast kèm đúng field bị từ chối**
    - Dùng `hypothesis`, sinh response lỗi validate địa chỉ giả lập với field bị Stripe từ chối ngẫu nhiên
    - **Validates: Requirements 3.4**
  - [x] 16.6 Property test response confirm không hợp lệ luôn dẫn tới Fail_Fast (Property 10)
    - **Property 10: Response confirm không hợp lệ luôn dẫn tới Fail_Fast**
    - Dùng `hypothesis`, sinh response `confirm` giả lập là HTTP lỗi hoặc HTTP thành công thiếu trạng thái xác nhận hợp lệ
    - **Validates: Requirements 3.5**
  - [x] 16.7 Implement `payments/ideal/stripe_client.py` — `refresh_poll`, `follow_redirect` (tự đọc 302 + Location, `follow_redirects=False`)
    - _Requirements: 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 4.10_
  - [x] 16.8 Property test refresh poll dừng đúng khi có redirect hoặc hết số lần tối đa (Property 12)
    - **Property 12: Refresh poll dừng đúng khi có redirect hoặc hết số lần tối đa**
    - Dùng `hypothesis`, sinh chuỗi response `refresh` độ dài k ngẫu nhiên (redirect xuất hiện ở lượt k, k có thể vượt `ideal.refresh_poll_max_attempts`)
    - **Validates: Requirements 4.3, 4.4, 4.5, 4.6**
  - [x] 16.9 Property test follow redirect chỉ chấp nhận đúng 302 + Location hợp lệ (Property 13)
    - **Property 13: Follow redirect chỉ chấp nhận đúng 302 + Location hợp lệ**
    - Dùng `hypothesis`, sinh (status, has_location) ngẫu nhiên
    - **Validates: Requirements 4.7, 4.8**

- [x] 17. TransactionClient
  - [x] 17.1 Implement `payments/ideal/transaction_client.py` — `initiate` (validate `view == INITIAL_VIEW`, `supportedIssuers[]` non-empty)
    - _Requirements: 5.1, 5.4, 5.5, 5.6, 5.7, 5.8, 5.9_
  - [x] 17.2 Property test `sig` được truyền nguyên vẹn tới bước initiate transaction (Property 14)
    - **Property 14: `sig` được truyền nguyên vẹn tới bước initiate transaction**
    - Dùng `hypothesis`, sinh chuỗi `sig` ngẫu nhiên (ký tự đặc biệt, độ dài khác nhau)
    - **Validates: Requirements 4.9**
  - [x] 17.3 Property test transaction initiate response được validate view và issuer đầy đủ (Property 17)
    - **Property 17: Transaction initiate response được validate view và issuer đầy đủ**
    - Dùng `hypothesis`, sinh response `initiate` giả lập (view + issuers ngẫu nhiên)
    - **Validates: Requirements 5.4, 5.5, 5.6, 5.7**

- [x] 18. IssuerSelector
  - [x] 18.1 Implement `payments/ideal/issuer_selector.py` — `IssuerSelector.select(issuers, default_issuer_id)`
    - Raise `NoIssuerAvailableError` kèm danh sách `id` khả dụng khi không khớp
    - _Requirements: 6.2, 6.3_
  - [x] 18.2 Property test IssuerSelector chỉ chọn issuer khớp whitelist và khả dụng (Property 18)
    - **Property 18: IssuerSelector chỉ chọn issuer khớp whitelist và khả dụng**
    - Dùng `hypothesis`, sinh danh sách `IssuerBank[]` + `default_issuer_id` ngẫu nhiên
    - **Validates: Requirements 6.2, 6.3**

- [x] 19. QrRenderer
  - [x] 19.1 Implement `payments/ideal/qr_renderer.py` — `QrRenderer.render_png(deeplink, job_id, output_dir)` (thư viện `qrcode`, ảnh thuần không overlay)
    - Raise `QrRenderError` khi lỗi encode/I/O
    - _Requirements: 7.1, 7.2, 7.6_
  - [x] 19.2 Property test QR PNG round-trip encode/decode bảo toàn nội dung deeplink (Property 20)
    - **Property 20: QR PNG round-trip encode/decode bảo toàn nội dung deeplink**
    - Dùng `hypothesis`, sinh chuỗi `deeplink` độ dài biến thiên (ngắn → rất dài, vượt giới hạn encode QR), decode lại bằng thư viện đọc QR
    - **Validates: Requirements 7.1, 7.2, 7.6**

- [x] 20. IdealFlowHandler — orchestrator và đăng ký registry
  - [x] 20.1 Implement `payments/ideal/flow.py` — `IdealFlowHandler` implement `PaymentFlowHandler` (orchestrate 12 bước Requirement 1–7, kiểm tra `cancellation_token` trước mỗi bước, bắt `IdealFlowError` subclass tại boundary duy nhất, ghi file QR PNG + lưu path vào bản ghi Job)
    - Chỉ chuyển `qr_ready` khi CẢ ghi file PNG VÀ lưu path đều thành công
    - _Requirements: 1.9, 2.8, 3.7, 4.10, 5.9, 6.1, 7.3, 7.7, 7.8, 13.4_
  - [x] 20.2 Property test IdealJob chỉ đạt qr_ready khi cả 2 điều kiện ghi file và lưu path đều thành công (Property 21)
    - **Property 21: IdealJob chỉ đạt qr_ready khi cả 2 điều kiện ghi file và lưu path đều thành công**
    - Dùng `hypothesis`, sinh tổ hợp (ghi file OK/fail) × (lưu path OK/fail) qua mock
    - **Validates: Requirements 7.3**
  - [x] 20.3 Implement `payments/ideal/__init__.py` — `register_namespace("ideal", {...})` vào `SettingsRepository` và `register_handler("ideal", IdealFlowHandler())` vào `JobManager` khi import (side-effect duy nhất giữa 2 tầng)
    - _Requirements: 6.1, 6.4, 6.5, 6.6, 6.7, 13.4, 13.5, 13.6_

- [x] 21. Checkpoint — Ensure all tests pass (payments/ideal/)
  - Ensure all tests pass, ask the user if questions arise.

## Phase 3: `api/`

- [x] 22. Pydantic schemas và dependencies
  - [x] 22.1 Implement `api/schemas.py` — Pydantic request/response models cho toàn bộ route ở bảng API (jobs, settings, session-cache)
    - _Requirements: 8.1, 11.3_
  - [x] 22.2 Implement `api/deps.py` — wiring `core.auth.require_auth_token` + dependency injection cho repo/job_manager/proxy_pool/session_cache
    - _Requirements: 14.7_

- [x] 23. Routes — jobs
  - [x] 23.1 Implement `api/routes_jobs.py` — `POST /api/jobs`, `GET /api/jobs`, `GET /api/jobs/{job_id}`, `DELETE /api/jobs/{job_id}`, `GET /api/jobs/{job_id}/qr.png`
    - `qr.png` trả binary `image/png` trực tiếp, KHÔNG base64 trong JSON; trả lỗi rõ ràng nếu job chưa `qr_ready`/không tồn tại
    - _Requirements: 7.4, 7.5, 8.1, 8.2, 8.6, 8.7, 12.3_
  - [x] 23.2 Property test API lấy QR chỉ trả ảnh hợp lệ khi job ở đúng trạng thái qr_ready (Property 22)
    - **Property 22: API lấy QR chỉ trả ảnh hợp lệ khi job ở đúng trạng thái qr_ready**
    - Dùng `hypothesis`, sinh `job_id` ở trạng thái bất kỳ thuộc `Job_Status` hoặc không tồn tại
    - **Validates: Requirements 7.5**
  - [x] 23.3 Unit test `GET /api/jobs/{id}/qr.png` trả `content-type: image/png`, body binary hợp lệ
    - _Requirements: 7.4_

- [x] 24. Routes — settings và session-cache
  - [x] 24.1 Implement `api/routes_settings.py` — `GET /api/settings`, `PUT /api/settings/{key}`, `POST /api/settings/bulk`
    - _Requirements: 6.5, 6.6, 6.7, 11.2, 11.3, 11.4_
  - [x] 24.2 Implement `api/routes_session_cache.py` — `DELETE /api/session-cache/{account_key}`, `DELETE /api/session-cache`
    - _Requirements: 10.8, 10.9_

- [x] 25. Routes — events (SSE)
  - [x] 25.1 Implement `api/routes_events.py` — `GET /api/events/stream` broadcast `job_status`/`job_log` tới mọi client
    - _Requirements: 8.8, 12.5_

- [x] 26. App factory và startup wiring
  - [x] 26.1 Implement `backend/app/main.py` — FastAPI app factory, import side-effect `app.payments.ideal`, đăng ký routers, startup hook (`apply_settings` cho `ProxyPool`/`AccountSessionCache`, gọi `validate_startup_security`)
    - _Requirements: 9.8, 11.1, 13.7, 14.6_
  - [x] 26.2 Unit test startup đọc toàn bộ config từ SQLite, không đọc file JSON/YAML nào khác
    - _Requirements: 11.1_

- [x] 27. Checkpoint — Ensure all tests pass (api/)
  - Ensure all tests pass, ask the user if questions arise.

## Phase 4: Frontend (Vue 3 + Vite)

- [x] 28. Composables
  - [x] 28.1 Implement `frontend/src/composables/useAuthToken.ts` — đọc/ghi `web.auth_token` cho request header (KHÔNG dùng localStorage cho config)
    - _Requirements: 11.5, 14.7_
  - [x] 28.2 Implement `frontend/src/composables/useSettingsStore.ts` (Pinia) — cache Settings hiện tại, gọi `PUT`/`POST`, commit optimistic update chỉ SAU khi API xác nhận thành công
    - _Requirements: 11.5, 12.7_
  - [x] 28.3 Implement `frontend/src/composables/useJobsStore.ts` (Pinia) — `Map<job_id, JobViewModel>`, actions tạo/stop/hide job
    - _Requirements: 8.1, 8.7, 12.3, 12.8_
  - [x] 28.4 Implement `frontend/src/composables/useSse.ts` — kết nối `GET /api/events/stream`, dispatch event vào `useJobsStore`
    - _Requirements: 8.8, 12.5_

- [x] 29. Components — job list/input/detail
  - [x] 29.1 Implement `frontend/src/components/JobInputPanel.vue` — textarea nhiều dòng (tối đa 500 dòng), nút "Tạo job", hiển thị `skipped` lines kèm lý do
    - _Requirements: 8.1, 8.2, 12.1_
  - [x] 29.2 Implement `frontend/src/components/JobList.vue` + `JobListItem.vue` — danh sách compact (account đã mask, `Job_Status` badge, `updated_at`)
    - _Requirements: 12.3, 12.8_
  - [x] 29.3 Implement `frontend/src/components/JobDetailPanel.vue` — log viewer (scroll riêng) + `<img>` QR (`min 240×240` mobile), cho phép mở nhiều panel đồng thời
    - _Requirements: 12.3, 12.6_

- [x] 30. Components — settings
  - [x] 30.1 Implement `frontend/src/components/SettingsAccordion.vue` + `ProxyListEditor.vue` — panel collapsible mặc định thu gọn
    - _Requirements: 12.2_
  - [x] 30.2 Implement `frontend/src/components/IssuerSelect.vue` — dropdown mã→tên thân thiện (`resolveIssuerDisplayName`), bảng ánh xạ tĩnh trong code, gửi mã kỹ thuật khi lưu
    - _Requirements: 6.8, 6.9_
  - [x] 30.3 Property test frontend hiển thị tên issuer thân thiện với fallback về mã kỹ thuật (Property 19)
    - **Property 19: Frontend hiển thị tên issuer thân thiện với fallback về mã kỹ thuật**
    - Dùng `fast-check` trong `vitest`, sinh mã `id` ngẫu nhiên (có/không trong bảng ánh xạ)
    - **Validates: Requirements 6.8, 6.9**

- [x] 31. App layout
  - [x] 31.1 Implement `frontend/src/App.vue` — layout responsive (breakpoint 1024px/768px), input/button `min-height/width: 44px`, wiring toàn bộ component + store
    - _Requirements: 12.1, 12.4, 12.9_

- [x] 32. Checkpoint — Ensure all tests pass (frontend)
  - Ensure all tests pass, ask the user if questions arise.

## Phase 5: Integration, kiểm tra kiến trúc và bảo mật

- [x] 33. Integration test end-to-end
  - [x] 33.1 Integration test full flow `IdealFlowHandler.run()` (login→checkout→stripe→approve→initiate→QR) với mock 3 domain (`chatgpt.com`/`api.stripe.com`/`pay.ideal.nl`) qua `respx`
    - _Requirements: 1.5, 1.6, 2.1, 2.3, 3.1, 3.2, 4.1, 4.3, 4.7, 5.1, 5.4, 6.2, 7.1, 7.2_
  - [x] 33.2 Integration test SSE phát event trong vòng 2 giây kể từ khi `Job_Status`/log thay đổi
    - _Requirements: 8.8, 12.5_

- [x] 34. Kiểm tra kiến trúc (static check)
  - [x] 34.1 Static/architecture check — AST scan `core/` không có `import` trỏ tới `payments.ideal.*` trong CI
    - _Requirements: 9.8, 13.1, 13.2, 13.3, 13.4, 13.5, 13.6, 13.7_
  - [x] 34.2 Lint rule — Frontend không gọi `localStorage.setItem` cho key thuộc runtime config
    - _Requirements: 11.5_

- [x] 35. Unit test bổ sung theo Requirement chưa cover ở implementation task
  - [x] 35.1 Unit test Fail-fast không retry khi Stripe reject do thiếu 3 token JS-runtime
    - _Requirements: 3.3_
  - [x] 35.2 Unit test log entries chứa đầy đủ field bắt buộc (request đang gọi, số lần thử, mã lỗi HTTP) ở mỗi bước Stripe/approve/refresh/redirect/initiate
    - Đồng thời assert: khi IdealJob chuyển `error`, log ghi đủ 3 phần (bước xảy ra lỗi, mã lỗi HTTP nếu có, mô tả nguyên nhân cụ thể — không dùng thông báo chung mơ hồ) và các job khác đang `running` không bị dừng theo
    - _Requirements: 1.9, 2.8, 3.7, 4.10, 5.9, 14.2_
  - [x] 35.3 Unit test Backend_Service KHÔNG gọi `POST api.stripe.com/v1/consumers/sessions/lookup` trong 1 lượt flow mock
    - _Requirements: 2.7_
  - [x] 35.4 Unit test Backend_Service KHÔNG gọi thêm request nào sau khi job đạt `qr_ready`
    - _Requirements: 7.7_
  - [x] 35.5 Unit test field thời điểm hết hạn của IdealJob = "không xác định" khi HAR chưa xác nhận TTL
    - _Requirements: 7.8_
  - [x] 35.6 Unit test whitelist `ideal.known_issuers` khởi tạo đúng tối thiểu 11 mã liệt kê ở Requirement 6.4
    - _Requirements: 6.4_
  - [x] 35.7 Unit test ẩn job khỏi UI không xoá log/dữ liệu backend (`GET` job detail vẫn đầy đủ sau "hide")
    - _Requirements: 8.7_
  - [x] 35.8 Component/snapshot test Single_Screen_UI hiển thị đủ 4 khu vực chính, accordion Settings mặc định thu gọn, responsive breakpoint 1024px/768px, kích thước QR ≥ 240×240 mobile, kích thước chạm ≥ 44×44
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.7, 12.8, 12.9_

- [x] 36. Smoke test startup
  - [x] 36.1 Smoke test khởi động app thật (SQLite file tạm) với 2-3 tổ hợp cấu hình `bind_host`/`web.auth_token` cụ thể, assert khởi động thành công/thất bại đúng theo Property 42
    - _Requirements: 14.5, 14.6_

- [x] 37. Final checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Phase 6: Debug CLI (`app/cli/`) — Requirement 15

- [x] 38. Refactor bootstrap dùng chung cho main.py + CLI
  - [x] 38.1 Tạo `backend/app/bootstrap.py` — `BootstrappedServices` dataclass + `bootstrap_services(db_path, bind_host, session_cache_dir, qr_output_dir, *, validate_startup)`. Chuyển các bước init `DbEngine`/`SettingsRepository`/`SseBroadcaster`/`ProxyPool`/`AccountSessionCache`/`JobManager` + `register_ideal_namespace` + hydrate `apply_settings` + `register_ideal_handler` từ lifespan startup của `app/main.py` sang hàm này (validate_startup toggle `validate_startup_security`).
    - Giữ nguyên public interface `create_app()` + module-level `app` của `main.py`, chỉ refactor phần lifespan startup body gọi vào `bootstrap_services(..., validate_startup=True)` rồi tự thêm bước `deps.configure_services(...)` riêng cho tầng HTTP.
    - _Requirements: 13.7, 14.6, 15.1, 15.3_
  - [x] 38.2 Update `app/main.py` lifespan startup: thay body init/register cũ bằng call `await bootstrap_services(..., validate_startup=True)`; state expose ra `fastapi_app.state.*` lấy từ `BootstrappedServices`; giữ nguyên các assertion + behavior đã có (Requirement 26.1).
    - _Requirements: 9.8, 11.1, 13.7, 14.6_

- [x] 39. CLI package skeleton + entry points
  - [x] 39.1 Tạo cấu trúc `backend/app/cli/{__init__.py, __main__.py, main.py, bootstrap.py, formatters.py, sse_consumer.py, commands/__init__.py}` (file skeleton rỗng ngoại trừ `__main__.py` gọi `asyncio.run(main(sys.argv[1:]))`).
    - _Requirements: 15.1, 15.9_
  - [x] 39.2 Bổ sung `[project.scripts]` trong `backend/pyproject.toml`: `ideal-qr = "app.cli.main:sync_entry"`. Cài lại package (editable install trong `.venv`) để entry point khả dụng.
    - _Requirements: 15.1_
  - [x] 39.3 Implement `app/cli/bootstrap.py::bootstrap_cli(db_path_override)` — wrapper mỏng gọi `app.bootstrap.bootstrap_services(..., validate_startup=False)` với path resolve theo priority `db_path_override` (từ `--db-path` argparse) → env `IDEAL_QR_TOOL_DB_PATH` → default `backend/runtime/ideal_qr_tool.db`.
    - _Requirements: 15.1, 15.3, 15.4_

- [x] 40. Formatters + SSE consumer
  - [x] 40.1 Implement `app/cli/formatters.py` — `EventFormatter` Protocol, `TextFormatter` (log format `[{iso_ts}] [{job_id}] [{level}] {message}`), `JsonFormatter` (JSONL). Hỗ trợ format cho: single event, settings map, batch summary rows.
    - _Requirements: 15.6_
  - [x] 40.2 Implement `app/cli/sse_consumer.py::CliSseConsumer` — subscribe `SseBroadcaster.register_client()`, task nền đọc queue → filter theo `job_ids` set → format qua formatter → `print(..., flush=True)`. Method `start(job_ids)` và `stop()` (hủy task + unregister queue).
    - _Requirements: 15.5, 15.10_

- [x] 41. Sub-commands
  - [x] 41.1 Implement `app/cli/commands/run.py` — `run <account_line>` submit batch với 1 dòng, start `CliSseConsumer` filter theo `job_id` mới tạo, poll trạng thái đến terminal state, exit code 0 (qr_ready) / 2 (error/stopped). SIGINT handler → `job_manager.stop(job_id)` → exit 130.
    - _Requirements: 15.2, 15.5, 15.7, 15.8_
  - [x] 41.2 Implement `app/cli/commands/run_batch.py` — `run-batch <file>`, đọc UTF-8 mỗi dòng 1 account, submit toàn bộ, tracking N `job_id`, đợi tất cả đạt terminal state, in bảng tổng kết (rows: `job_id`, `status`, `artifact_path`, `error_code`). Exit code 0 nếu TẤT CẢ qr_ready, ngược lại 2.
    - _Requirements: 15.2, 15.5, 15.7_
  - [x] 41.3 Implement `app/cli/commands/settings_cmd.py` — 3 sub-command `get [<key>] [--prefix]`, `set <key> <value>`, `dump`. Với `set`: parse `value` theo `TypeConstraint` của key (int/number/bool/string parse literal; list_str/list_object json.loads); bắt `SettingsValidationError` → in `key`/`reason` → exit 1.
    - _Requirements: 15.2, 11.3, 11.4_
  - [x] 41.4 Bổ sung helper `SettingsRepository.get_constraint(key) -> TypeConstraint | None` (public, không mở internal state) để `settings_cmd.py` biết type parse — thêm 1 method vào `core/settings_store.py`.
    - _Requirements: 15.2, 11.3_
  - [x] 41.5 Implement `app/cli/commands/session_cache_cmd.py` — `session-cache clear [<account_key>] [--all]`, dùng argparse `mutually_exclusive_group` để cấm cả 2 tham số cùng lúc; gọi `session_cache.clear(...)` hoặc `clear_all()`.
    - _Requirements: 15.2, 10.8, 10.9_

- [x] 42. CLI main dispatcher
  - [x] 42.1 Implement `app/cli/main.py::main(argv)` — argparse root (`--format`, `--db-path` global flag), subparsers cho 4 command nhóm (`run`, `run-batch`, `settings`, `session-cache`), dispatch tới handler tương ứng. `sync_entry()` wrapper `asyncio.run(main(sys.argv[1:]))`.
    - _Requirements: 15.2, 15.6, 15.7_
  - [x] 42.2 SIGINT hook: cài `asyncio.get_event_loop().add_signal_handler(SIGINT, ...)` cho `run`/`run-batch`, propagate cancel tới tất cả job đang chạy (`job_manager.stop(job_id)` cho mỗi id trong batch) trước khi exit 130.
    - _Requirements: 15.7_

- [x] 43. CLI smoke test
  - [x] 43.1 Smoke test `python -m app.cli settings dump` chạy được với DB tạm (`tmp_path`), trả JSON hợp lệ, exit 0. `settings set web.auth_token "abc"` → exit 0; `settings set ideal.max_concurrent "not-a-number"` → exit 1 với message chứa `key=ideal.max_concurrent`.
    - _Requirements: 15.2, 15.7_
  - [x] 43.2 Smoke test CLI KHÔNG mở HTTP socket (assert bằng subprocess + `lsof`/`ss` hoặc kiểm import path không load `fastapi.applications` — cách thứ 2 gọn hơn: assert `sys.modules` không chứa `fastapi.applications` sau khi CLI khởi tạo).
    - _Requirements: 15.9_

- [x] 44. Checkpoint CLI — Ensure all tests pass
  - Ensure all CLI tests pass, ask the user if questions arise.

## Notes

- Task đánh dấu `*` là optional (test-related), có thể bỏ qua để MVP nhanh hơn — KHÔNG bao gồm task top-level.
- Mọi task tham chiếu Requirement cụ thể (granular sub-clause) để dễ truy vết.
- 14/14 Requirement và 43/43 Correctness Property trong design.md đều được ít nhất 1 task tham chiếu (đã tự kiểm tra chéo).
- Checkpoint đặt sau mỗi Phase để validate incremental trước khi sang phase kế tiếp.
- Property test dùng `hypothesis` (Python, `max_examples=100`) cho toàn bộ property backend; dùng `fast-check` (TypeScript, trong `vitest`) riêng cho Property 19 (frontend).
- `payments/ideal/__init__.py` (task 20.3) là điểm tích hợp DUY NHẤT giữa `core/` và `payments/ideal/` ngoài interface `PaymentFlowHandler` — mọi thay đổi cần sửa `core/` để `payments/ideal/` hoạt động là vi phạm Payment_Module_Boundary (Requirement 13.7), cần thiết kế lại interface trước khi merge.
- File `stripe_client.py` và `chatgpt_client.py` được implement qua nhiều task (15.1/15.4, 16.1/16.3/16.7) do mỗi task phụ trách 1 nhóm method độc lập trong cùng class — các task này nằm ở wave khác nhau trong Task Dependency Graph để tránh xung đột ghi file đồng thời.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "2.1"] },
    { "id": 1, "tasks": ["3.1", "3.2", "4.1", "6.1", "8.1", "8.2", "9.3"] },
    { "id": 2, "tasks": ["4.2", "5.1", "6.2", "9.4"] },
    { "id": 3, "tasks": ["5.2", "5.3", "5.4", "5.5", "6.3", "7.1", "9.1"] },
    { "id": 4, "tasks": ["6.4", "6.5", "6.6", "6.7", "6.8", "7.2", "7.3", "7.4", "7.5", "7.6", "7.7", "8.3", "9.2"] },
    { "id": 5, "tasks": ["8.4", "8.5", "8.6", "8.7"] },
    { "id": 6, "tasks": ["11.1"] },
    { "id": 7, "tasks": ["12.1"] },
    { "id": 8, "tasks": ["12.2", "13.1", "14.1", "15.1", "16.1", "17.1", "18.1", "19.1"] },
    { "id": 9, "tasks": ["13.2", "14.2", "14.3", "15.2", "15.3", "15.4", "16.2", "16.3", "17.2", "17.3", "18.2", "19.2"] },
    { "id": 10, "tasks": ["15.5", "15.6", "16.4", "16.5", "16.6", "16.7"] },
    { "id": 11, "tasks": ["16.8", "16.9", "20.1"] },
    { "id": 12, "tasks": ["20.2", "20.3"] },
    { "id": 13, "tasks": ["22.1", "22.2"] },
    { "id": 14, "tasks": ["23.1", "24.1", "24.2", "25.1"] },
    { "id": 15, "tasks": ["23.2", "23.3", "26.1"] },
    { "id": 16, "tasks": ["26.2"] },
    { "id": 17, "tasks": ["28.1", "28.2", "28.3"] },
    { "id": 18, "tasks": ["28.4"] },
    { "id": 19, "tasks": ["29.1", "29.2", "30.1", "30.2"] },
    { "id": 20, "tasks": ["29.3", "30.3"] },
    { "id": 21, "tasks": ["31.1"] },
    { "id": 22, "tasks": ["33.1", "33.2", "34.1", "34.2", "35.1", "35.2", "35.3", "35.4", "35.5", "35.6", "35.7", "35.8", "36.1"] },
    { "id": 23, "tasks": ["38.1"] },
    { "id": 24, "tasks": ["38.2", "39.1", "41.4"] },
    { "id": 25, "tasks": ["39.2", "39.3", "40.1", "40.2"] },
    { "id": 26, "tasks": ["41.1", "41.2", "41.3", "41.5"] },
    { "id": 27, "tasks": ["42.1", "42.2"] },
    { "id": 28, "tasks": ["43.1", "43.2"] }
  ]
}
```
