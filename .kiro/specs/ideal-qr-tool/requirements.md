# Requirements Document

_iDEAL QR Tool_

## Introduction

**iDEAL QR Tool** là một project **hoàn toàn độc lập, mới tinh**, đặt tại thư mục con `ideal_qr_tool/` ở root workspace hiện tại, KHÔNG phải một tab/module trong Web UI của `gpt_signup_hybrid`, KHÔNG import bất kỳ dòng code nào từ project đó. Project có cấu trúc chuẩn Python (FastAPI, backend riêng, venv riêng) + Vue 3/Vite (frontend riêng, `package.json` riêng), và cơ sở dữ liệu SQLite riêng biệt (settings + cache) cho tool.

Mục tiêu nghiệp vụ: tự động lấy **mã QR thanh toán iDEAL (Hà Lan)** cho luồng checkout ChatGPT Plus (billing country `NL`, currency `EUR`), theo cơ chế **pure-HTTP** (không mở browser thật, không cần render HTML/JS của trang thanh toán) — lấy cảm hứng về kiến trúc/pattern từ module "UPI QR tool" đã có trong `gpt_signup_hybrid` (ví dụ: `ProxyPool`, `UpiSessionCache`, `_render_qr_png`) nhưng **viết mới hoàn toàn**, không dùng chung code, và tối ưu hơn về UX: gói toàn bộ thao tác vào **1 màn hình duy nhất**.

Khác với flow UPI, tool này:

- KHÔNG cần user chọn bank/VPA ở bước xác nhận thanh toán Stripe (`payment_method_data[type]=ideal` không có sub-field chọn ngân hàng ở giai đoạn đó).
- Bank issuer (ngân hàng phát hành) chỉ xuất hiện SAU khi initiate transaction trên `pay.ideal.nl`, dưới dạng danh sách `supportedIssuers[]` — tool tự chọn 1 issuer theo cấu hình Settings Store (không hardcode), lấy `deeplink` tương ứng và tự vẽ QR PNG từ chuỗi đó.
- KHÔNG cần theo dõi (poll/track) kết quả thanh toán sau khi đã hiển thị QR — tool dừng lại ở bước tạo và hiển thị QR cho user tự quét bằng app ngân hàng.

Tool hỗ trợ chạy **nhiều job/account song song** (concurrency có thể cấu hình), dùng **Proxy Pool xoay vòng** (round-robin/least-used, mỗi job thuê 1 proxy), và **cache cookie/session theo account** (TTL, revalidate) để tránh phải đăng nhập lại liên tục, giảm rủi ro bị chặn.

Kiến trúc tuân thủ SOLID, module hoá theo domain: logic đặc thù iDEAL nằm trong package riêng (`payments/ideal/`), tách biệt khỏi phần core/orchestration dùng chung (Settings Store, Proxy Pool, Job Manager tổng quát), để dễ mở rộng thêm phương thức thanh toán khác trong tương lai mà không phải sửa core.

Toàn bộ luồng nghiệp vụ tham chiếu trong tài liệu này được phân tích từ HAR log thực tế (`web_record_20260704-000744_manual`). Một số chi tiết Stripe/iDEAL-side (ví dụ TTL hết hạn giao dịch, cấu trúc chữ ký `sig`, 3 token JS-runtime của Stripe) chưa được xác nhận đầy đủ từ HAR — các điểm này được đánh dấu rõ trong Acceptance Criteria tương ứng là rủi ro cần validate khi implement, không đặt số liệu bịa đặt.

## Glossary

- **iDEAL_QR_Tool**: hệ thống tổng thể được mô tả trong tài liệu này — bao gồm Backend_Service (FastAPI) và Frontend_App (Vue 3/Vite), độc lập hoàn toàn với `gpt_signup_hybrid`.
- **Backend_Service**: ứng dụng FastAPI (async) cung cấp API cho Frontend_App, thực hiện toàn bộ pure-HTTP flow lấy QR iDEAL.
- **Frontend_App**: ứng dụng Vue 3 + Vite, giao diện 1 màn hình duy nhất (Single_Screen_UI).
- **Settings_Store**: bảng SQLite là nguồn cấu hình runtime duy nhất (single source of truth) của toàn hệ thống, thay thế hoàn toàn việc dùng file JSON/YAML config hoặc `localStorage` cho config. Key có format `namespace.field` (dot-separated, lowercase). Namespace: `ideal.*` (cấu hình đặc thù domain iDEAL), `proxy.*` (cấu hình ProxyPool dùng chung core), `session_cache.*` (cấu hình AccountSessionCache dùng chung core), `web.*` (cấu hình tầng API/HTTP dùng chung core, ví dụ auth token nội bộ). Bảng đầy đủ các key whitelist nằm ở Requirement 11.7.
- **IssuerBank**: 1 phần tử trong `IdealTransactionInitiate.supportedIssuers[]`, đại diện 1 ngân hàng Hà Lan hỗ trợ thanh toán iDEAL. Cấu trúc: `{id: string (mã ngân hàng, ví dụ "ASNBNL21", "RABONL2U", "ABNANL2A", "KNABNL2H", "BITSNL2A", "RBRBNL21", "BUNQNL2A", "TRIONL2U", "FVLBNL22", "NTSBDEB1", "REVOLT21", ...), deeplinkType: string, deeplink: string (URL chứa payloadUri + sig), availabilityStatus: string}`.
- **CheckoutSession**: kết quả bước tạo checkout session ChatGPT Plus — `{checkout_session_id, publishable_key, processor_entity, client_secret, status, payment_status, requires_manual_approval}`. Với luồng iDEAL, `processor_entity` có giá trị `openai_ie` (khác `openai_llc` của luồng UPI/India).
- **StripePaymentPageInit**: kết quả bước gọi `payment_pages/{id}/init` của Stripe — `{init_checksum, config_id}`.
- **StripeElementsSession**: kết quả bước gọi `elements/sessions` của Stripe với `deferred_intent[payment_method_types][]=ideal` — chứa `session_id` (elements session id) dùng cho các bước tiếp theo.
- **BillingAddress**: thông tin địa chỉ + định danh cá nhân bắt buộc trước khi confirm — `{name, email, address: {country, line1, line2, city, postal_code, state}}`. `email` SHALL lấy từ account đã đăng nhập (Requirement 1); các field còn lại sinh bởi IdealProfileGenerator (Requirement 3).
- **IdealProfileGenerator**: thành phần thuộc `payments/ideal/`, tự sinh `name` + `address` hợp lệ theo locale Hà Lan (`country_code=NL`) cho mỗi IdealJob, viết mới hoàn toàn (lấy cảm hứng cấu trúc từ `random_india_profile` của UPI, không dùng chung code).
- **IdealTransactionInitiate**: kết quả bước initiate transaction trên `pay.ideal.nl` — `{view, amount, creditorName, supportedIssuers: IssuerBank[]}`.
- **DeviceProfile**: 1 bộ giá trị `deviceInfo` gửi kèm request `initiate` — `{language, timeZone, screenWidth, screenHeight, screenAvailableWidth, screenAvailableHeight, colorDepth}`, với `language`/`timeZone` PHẢI nhất quán locale Hà Lan (`nl-NL` / `Europe/Amsterdam`). Danh sách DeviceProfile hợp lệ lưu tại Settings_Store key `ideal.device_profiles`.
- **ProxyPool**: thành phần core dùng chung, quản lý danh sách proxy (raw line hoặc template có placeholder `{SID}`), cấp phát (acquire) và trả lại (release) theo chiến lược round-robin hoặc least-used lease-based, có khả năng `mark_dead`/`mark_alive` cho từng proxy. Cấu hình (danh sách proxy, chiến lược, giới hạn lease, ngưỡng dead) lưu trong Settings_Store, KHÔNG lưu file JSON riêng.
- **ProxyLease**: 1 lượt 1 IdealJob thuê 1 proxy từ ProxyPool trong suốt thời gian job chạy, được trả lại (release) khi job kết thúc (thành công, lỗi, hoặc bị dừng).
- **Direct_Mode**: chế độ ProxyPool không cấp ProxyLease (mọi request đi trực tiếp, không qua proxy) — là hành vi HỢP LỆ khi Settings_Store `proxy.list` rỗng, KHÁC với trường hợp lỗi "hết proxy khả dụng" (khi `proxy.list` có phần tử nhưng toàn bộ đã `mark_dead` hoặc đã lease hết theo `proxy.max_leases_per_proxy`).
- **AccountSessionCache**: thành phần cache cookie + access_token của 1 account ChatGPT theo định danh account, có TTL và cơ chế revalidate bằng cách gọi lại `/api/auth/session`. Cấu hình (TTL, on/off) lưu trong Settings_Store (namespace `session_cache.*`); dữ liệu cache thực tế (cookie/token) lưu dưới dạng file cache riêng trong thư mục dữ liệu runtime của Backend_Service (tách biệt vật lý khỏi Settings_Store SQLite), tên file suy ra từ hash định danh account (KHÔNG dùng email dạng plain text làm tên file, tránh lộ PII qua tên file) — đây là data cache theo scope hẹp, không phải cấu hình hệ thống nên không vi phạm nguyên tắc "không file config riêng".
- **IdealJob**: 1 lượt xử lý toàn bộ flow cho 1 account, có trạng thái thuộc `Job_Status` (`pending`, `running`, `qr_ready`, `error`, `stopped`), log realtime theo từng bước, đường dẫn ảnh QR (khi đã sinh), và thời điểm hết hạn ước lượng của QR/giao dịch (nếu xác định được từ response Stripe/iDEAL — nếu HAR không xác nhận rõ TTL, giá trị này SHALL được đánh dấu "không xác định" thay vì suy đoán). Mỗi IdealJob có định danh duy nhất toàn hệ thống (`job_id`).
- **Job_Status**: tập trạng thái hợp lệ của IdealJob — `pending` (đã tạo, chưa chạy), `running` (đang thực hiện các bước pure-HTTP), `qr_ready` (đã sinh QR PNG, hiển thị cho user), `error` (dừng do lỗi không phục hồi được ở 1 bước), `stopped` (user chủ động dừng job trước khi hoàn tất).
- **Job_Manager**: thành phần thuộc `core/`, quản lý hàng đợi IdealJob nói chung qua interface `PaymentFlowHandler` (không biết cụ thể payment method nào) — điều tiết concurrency (`ideal.max_concurrent`), chuyển `pending → running → (qr_ready|error|stopped)`, và phát log/trạng thái ra Frontend_App qua kênh realtime.
- **PaymentFlowHandler**: interface trừu tượng định nghĩa trong `core/`, nhận 1 Job và trả về JobResult (trạng thái kết thúc thuộc Job_Status). Mỗi payment module (ví dụ `payments/ideal/`) implement interface này và tự đăng ký với Job_Manager theo loại payment method, để `core/` không cần biết trước danh sách payment method cụ thể.
- **Single_Screen_UI**: yêu cầu giao diện Frontend_App — toàn bộ thao tác (nhập account/job mới, xem danh sách job realtime, xem QR, chỉnh cấu hình Settings) nằm trên **1 view duy nhất**, không có điều hướng sang tab/trang khác, responsive tốt trên cả desktop và mobile.
- **Payment_Module_Boundary**: ranh giới kiến trúc giữa package `payments/ideal/` (chứa toàn bộ logic đặc thù iDEAL: checkout, Stripe, issuer, render QR) và phần `core/` (Settings_Store, ProxyPool, Job_Manager, PaymentFlowHandler, DB engine) — core KHÔNG được chứa logic đặc thù của bất kỳ payment method cụ thể nào, để cho phép thêm payment method khác (ví dụ `payments/upi/`, `payments/sepa/`...) trong tương lai mà không sửa core.
- **Fail_Fast_Policy**: nguyên tắc xử lý lỗi — khi 1 bước pure-HTTP trả về response không đúng kỳ vọng (thiếu field bắt buộc, HTTP status lỗi 4xx, mismatch dữ liệu), Backend_Service SHALL dừng ngay bước đó, ghi log rõ nguyên nhân, và chuyển IdealJob sang `error` — KHÔNG dùng giá trị mặc định che lỗi, KHÔNG catch-all silent để job tiếp tục chạy với dữ liệu không hợp lệ. Riêng lỗi mạng/timeout/HTTP 5xx ở các request Stripe (Requirement 2) được retry có giới hạn trước khi áp dụng Fail_Fast_Policy.
- **Sensitive_Data_Redaction**: nguyên tắc log — mọi giá trị thuộc nhóm nhạy cảm (password, cookie, access_token, proxy credential, `sig`, API auth token) SHALL được mask/redact trước khi ghi log hoặc phát qua kênh realtime, KHÔNG bao giờ log giá trị thô.
- **Debug_CLI**: tầng CLI thuộc `backend/app/cli/`, phục vụ debug/test cục bộ. Debug_CLI dùng chung 100% các singleton core (`SettingsRepository`, `ProxyPool`, `AccountSessionCache`, `JobManager`, `SseBroadcaster`) và `IdealFlowHandler` với Backend_Service — bootstrap theo cùng thứ tự trong `main.py`, KHÔNG copy logic, KHÔNG mở HTTP socket, KHÔNG qua auth middleware (Requirement 14.7 chỉ áp dụng cho tầng HTTP). Chi tiết acceptance criteria ở Requirement 15.

## Requirements

---

### Requirement 1: Đăng nhập ChatGPT pure-HTTP và tạo Checkout Session NL/EUR

**User Story:** Là user vận hành tool, tôi muốn Backend_Service đăng nhập ChatGPT bằng pure-HTTP và tạo checkout session với billing NL/EUR, để bắt đầu luồng lấy QR iDEAL mà không cần mở browser thật.

#### Acceptance Criteria

1. WHEN user khởi tạo 1 IdealJob, THE Backend_Service SHALL nhận input account theo 1 trong 2 định dạng: `email|password|totp_secret` (đăng nhập bằng credential, `totp_secret` có thể rỗng nếu account không bật MFA) hoặc `email|access_token` (dùng access token có sẵn, bỏ qua bước đăng nhập password).
2. IF AccountSessionCache có bản ghi hợp lệ (chưa hết TTL) cho account đó, THEN THE Backend_Service SHALL tái sử dụng cookie/access_token đã cache thay vì đăng nhập lại bằng password.
3. IF AccountSessionCache không có bản ghi hợp lệ cho account đó VÀ input là định dạng `email|password|totp_secret`, THEN THE Backend_Service SHALL thực hiện đăng nhập pure-HTTP mới; WHEN đăng nhập thành công, THE Backend_Service SHALL lưu kết quả (cookie + access_token) vào AccountSessionCache.
4. WHEN đăng nhập pure-HTTP thất bại, THE Backend_Service SHALL phân loại nguyên nhân thành 1 trong các nhóm: `invalid_credential` (sai email/password), `mfa_required` (cần TOTP nhưng `totp_secret` rỗng hoặc sai), `account_locked` (tài khoản bị khoá/disable phía ChatGPT), `network_error` (lỗi kết nối/timeout không xác định được nguyên nhân phía account); THE Backend_Service SHALL chuyển IdealJob sang `error` kèm nhóm nguyên nhân này trong log, và SHALL NOT tạo checkout session.
5. WHEN có session hợp lệ (từ cache hoặc đăng nhập mới), THE Backend_Service SHALL gọi `POST chatgpt.com/backend-api/payments/checkout` với `billing_details={"country":"NL","currency":"EUR"}` và `plan_name=chatgptplusplan`.
6. WHEN request checkout trả về HTTP thành công, THE Backend_Service SHALL parse response thành CheckoutSession.
7. IF response checkout thiếu 1 trong các field bắt buộc của CheckoutSession (`checkout_session_id`, `publishable_key`, `processor_entity`), THEN THE Backend_Service SHALL áp dụng Fail_Fast_Policy, chuyển IdealJob sang `error`, và ghi log rõ field bị thiếu.
8. IF `processor_entity` nhận được khác giá trị `openai_ie` mong đợi, THEN THE Backend_Service SHALL vẫn tiếp tục flow với giá trị `processor_entity` thực tế nhận được (dùng cho request `approve` ở Requirement 4), đồng thời ghi log mức warning nêu rõ giá trị khác biệt — KHÔNG coi đây là lỗi fatal, vì `processor_entity` có thể thay đổi theo cấu hình phía OpenAI mà không ảnh hưởng tính đúng đắn của flow miễn là được truyền nhất quán ở bước sau.
9. THE Backend_Service SHALL áp dụng Sensitive_Data_Redaction cho `password`, `totp_secret`, cookie, và access_token khi ghi log realtime cho IdealJob tại mỗi bước của Requirement này (bắt đầu đăng nhập, dùng cache hay đăng nhập mới, kết quả tạo checkout session).

---

### Requirement 2: Khởi tạo Stripe Payment Page cho phương thức iDEAL

**User Story:** Là user vận hành tool, tôi muốn Backend_Service khởi tạo payment page của Stripe và elements session hỗ trợ iDEAL, để chuẩn bị dữ liệu cần thiết cho bước xác nhận thanh toán.

#### Acceptance Criteria

1. WHEN CheckoutSession đã được tạo thành công, THE Backend_Service SHALL gọi `POST api.stripe.com/v1/payment_pages/{checkout_session_id}/init` với timeout tối đa `ideal.stripe_request_timeout_seconds` giây (kiểu số, cấu hình qua Settings_Store, mặc định 30 giây) để lấy StripePaymentPageInit.
2. IF response `init` thiếu `init_checksum` hoặc `config_id`, THEN THE Backend_Service SHALL áp dụng Fail_Fast_Policy và chuyển IdealJob sang `error`.
3. WHEN StripePaymentPageInit đã có, THE Backend_Service SHALL gọi `GET api.stripe.com/v1/elements/sessions` với tham số `deferred_intent[payment_method_types][]=ideal` và timeout tối đa `ideal.stripe_request_timeout_seconds` giây (cùng cấu hình với tiêu chí 1) để lấy StripeElementsSession.
4. IF response `elements/sessions` không chứa `session_id` hợp lệ, THEN THE Backend_Service SHALL áp dụng Fail_Fast_Policy và chuyển IdealJob sang `error`.
5. THE Backend_Service SHALL truyền đúng `publishable_key` và `checkout_session_id` lấy từ CheckoutSession vào các request `init` và `elements/sessions` của bước này, KHÔNG hardcode giá trị cố định.
6. IF request `init` HOẶC request `elements/sessions` (KHÔNG áp dụng cho bất kỳ request nào khác của Backend_Service) thất bại do lỗi mạng/timeout (không nhận được HTTP response) hoặc trả về HTTP status từ 500 đến 599, THEN THE Backend_Service SHALL retry CHÍNH request đó (init retry lại init, elements/sessions retry lại elements/sessions) theo cơ chế backoff tuyến tính, với số lần thử tối đa `ideal.stripe_max_retry_attempts` (kiểu số nguyên dương, cấu hình qua Settings_Store, mặc định 3 lần thử bao gồm lần đầu) và khoảng chờ giữa các lần thử bằng `ideal.stripe_retry_backoff_seconds × số lần đã thử` (kiểu số, cấu hình qua Settings_Store, mặc định 0.5 giây cho hệ số gốc). IF vẫn thất bại sau khi đạt số lần thử tối đa, THEN THE Backend_Service SHALL áp dụng Fail_Fast_Policy và chuyển IdealJob sang `error`. Lỗi validate dữ liệu (field thiếu như ở tiêu chí 2, 4) hoặc HTTP status 4xx SHALL KHÔNG được retry — áp dụng Fail_Fast_Policy ngay theo tiêu chí tương ứng.
7. THE Backend_Service SHALL KHÔNG gọi request `POST api.stripe.com/v1/consumers/sessions/lookup` trong luồng của Requirement này — endpoint này thuộc bước tuỳ chọn Stripe Link/consumer sign-in, có thể bỏ qua an toàn (không ảnh hưởng tới `init`/`elements/sessions`/bước confirm kế tiếp) theo quan sát luồng pure-HTTP tương tự (UPI) trên cùng nền Stripe.
8. THE Backend_Service SHALL ghi log realtime cho IdealJob ở mỗi request Stripe của Requirement này, gồm: request nào đang gọi (`init` hoặc `elements/sessions`), số lần đã thử (kể cả retry), mã lỗi HTTP nếu request thất bại, và kết quả cuối cùng (thành công hoặc `error`).

---

### Requirement 3: Điền địa chỉ thanh toán và xác nhận phương thức iDEAL

**User Story:** Là user vận hành tool, tôi muốn Backend_Service tự động điền địa chỉ thanh toán và xác nhận phương thức thanh toán là iDEAL, để hoàn tất bước xác nhận trên Stripe mà không cần chọn ngân hàng ở giai đoạn này.

#### Acceptance Criteria

1. WHEN StripeElementsSession đã sẵn sàng, THE Backend_Service SHALL dùng IdealProfileGenerator để sinh `name` + `address` hợp lệ theo locale Hà Lan (`country_code=NL`), và dùng email của account đã đăng nhập (Requirement 1) làm field `email`, tạo thành BillingAddress đầy đủ.
2. WHEN BillingAddress đã sẵn sàng, THE Backend_Service SHALL gọi `POST api.stripe.com/v1/payment_pages/{checkout_session_id}/confirm` với `payment_method_data[type]=ideal` và toàn bộ BillingAddress trong CÙNG 1 request duy nhất (không chia thành nhiều request field-by-field như quan sát trong HAR gốc), miễn là dữ liệu tương đương được Stripe chấp nhận. KHÔNG gửi bất kỳ field chọn ngân hàng/VPA nào ở request này.
3. WHERE Stripe yêu cầu 3 token JS-runtime (`js_checksum`, `rv_timestamp`, `passive_captcha_token`) tương tự luồng UPI đã quan sát trước đó — HAR log iDEAL hiện tại CHƯA xác nhận rõ liệu các token này có bắt buộc cho `confirm` với `type=ideal` hay không. THE Backend_Service SHALL tính `js_checksum`/`rv_timestamp` bằng cơ chế nội bộ viết mới (không dùng chung code UPI) và gửi `passive_captcha_token` rỗng theo mặc định. IF Stripe reject request `confirm` do thiếu/sai 1 trong 3 token này, THEN THE Backend_Service SHALL áp dụng Fail_Fast_Policy ngay (KHÔNG tự động thử tính lại token hoặc retry), chuyển IdealJob sang `error`, và ghi log rõ đây là giới hạn đã biết (known limitation) cần bổ sung cơ chế tính token khi implement thực tế — KHÔNG coi là lỗi thiết kế của Requirement này.
4. IF Stripe trả lỗi validate địa chỉ hoặc thông tin cá nhân (ví dụ field thiếu hoặc sai định dạng theo yêu cầu Stripe), THEN THE Backend_Service SHALL áp dụng Fail_Fast_Policy, chuyển IdealJob sang `error`, và ghi log rõ field bị Stripe từ chối. Fail_Fast_Policy ở tiêu chí này CHỈ áp dụng cho lỗi validate địa chỉ do Stripe trả về; các nguyên nhân khác (lỗi mạng, timeout, lỗi xử lý nội bộ) được xử lý theo tiêu chí 5 và nguyên tắc chung ở Requirement 14.
5. IF request `confirm` trả về HTTP lỗi hoặc payload không chứa trạng thái xác nhận hợp lệ, THEN THE Backend_Service SHALL áp dụng Fail_Fast_Policy và chuyển IdealJob sang `error`.
6. THE Backend_Service SHALL áp dụng Sensitive_Data_Redaction cho mọi token JS-runtime khi ghi log.
7. THE Backend_Service SHALL ghi log realtime cho IdealJob khi bắt đầu sinh BillingAddress (kèm `name`/`city`/`postal_code` — KHÔNG log toàn bộ payload nhạy cảm) và khi nhận kết quả `confirm`.

---

### Requirement 4: Approve Checkout và theo dõi redirect tới giao dịch iDEAL

**User Story:** Là user vận hành tool, tôi muốn Backend_Service tự động approve checkout và tự follow redirect để lấy URL giao dịch trên `pay.ideal.nl`, để không cần mở browser thật ở bước này.

#### Acceptance Criteria

1. WHEN `confirm` (Requirement 3) thành công, THE Backend_Service SHALL gọi `POST chatgpt.com/backend-api/payments/checkout/approve` đúng 1 lần cho lượt thử này, và SHALL xác nhận response có HTTP status 200 với payload chứa `{"result":"approved"}`.
2. IF request `approve` gặp lỗi kết nối/timeout, hoặc trả về HTTP status thuộc nhóm lỗi tường minh (4xx hoặc 5xx), hoặc trả về HTTP 200 nhưng payload không chứa `result=approved`, THEN THE Backend_Service SHALL áp dụng Fail_Fast_Policy và chuyển IdealJob sang `error` ngay lập tức, KHÔNG tự động gọi lại `approve` — vì tính idempotent của endpoint này chưa được xác nhận đầy đủ từ HAR, gọi lại có rủi ro approve trùng lặp cho cùng giao dịch. HTTP status thành công khác 200 (ví dụ 201, 204) chưa được quan sát trong HAR cho endpoint này — nếu xảy ra, THE Backend_Service SHALL parse payload theo cùng tiêu chí `result=approved` ở trên (không tự động coi là lỗi chỉ vì khác 200), miễn là có payload hợp lệ.
3. WHEN `approve` thành công, THE Backend_Service SHALL gọi `GET api.stripe.com/v1/payment_pages/{checkout_session_id}` để refresh dữ liệu payment page, tính là lượt thử thứ nhất trong tối đa `ideal.refresh_poll_max_attempts` lượt (Settings_Store, số nguyên dương).
4. WHEN response refresh (ở bất kỳ lượt thử nào) chứa `setup_intent.next_action.redirect_to_url.url`, THE Backend_Service SHALL trích xuất URL đó (dạng `https://pm-redirects.stripe.com/authorize/{acct}/sa_nonce_{...}`) làm điểm bắt đầu bước redirect và SHALL dừng việc thử lại refresh.
5. WHILE response refresh chưa chứa `setup_intent.next_action.redirect_to_url.url` VÀ số lượt thử hiện tại còn nhỏ hơn `ideal.refresh_poll_max_attempts`, THE Backend_Service SHALL chờ khoảng thời gian cấu hình qua `ideal.refresh_poll_delay_seconds` (Settings_Store, số nguyên dương, đơn vị giây) rồi gọi lại `GET api.stripe.com/v1/payment_pages/{checkout_session_id}` (dự phòng trường hợp Stripe xử lý bất đồng bộ, dù HAR quan sát cho thấy 1 lần refresh là đủ trong điều kiện thông thường).
6. IF đã thực hiện đủ `ideal.refresh_poll_max_attempts` lượt thử refresh mà response vẫn không chứa `setup_intent.next_action.redirect_to_url.url`, THEN THE Backend_Service SHALL áp dụng Fail_Fast_Policy và chuyển IdealJob sang `error`.
7. WHEN Backend_Service gọi GET tới URL redirect ở tiêu chí 4, THE Backend_Service SHALL tự đọc HTTP status 302 và header `Location`, tự follow redirect bằng pure-HTTP (KHÔNG load HTML/JS của trang đích), để lấy URL dạng `https://pay.ideal.nl/transactions/{encoded_tx_url}?sig={sig}`.
8. IF response redirect không phải HTTP 302 hoặc thiếu header `Location`, THEN THE Backend_Service SHALL áp dụng Fail_Fast_Policy và chuyển IdealJob sang `error`.
9. THE Backend_Service SHALL lưu lại `encoded_tx_url` và `sig` trích xuất được để dùng cho Requirement 5. Định dạng chính xác của `sig` chưa được xác nhận đầy đủ từ HAR — THE Backend_Service SHALL truyền `sig` nguyên vẹn (không parse/biến đổi nội dung) sang bước kế tiếp, và SHALL áp dụng Sensitive_Data_Redaction khi log giá trị này.
10. THE Backend_Service SHALL ghi log realtime cho IdealJob tại mỗi bước approve/refresh (bao gồm số thứ tự lượt thử refresh)/redirect của Requirement này.

---

### Requirement 5: Khởi tạo giao dịch iDEAL và lấy danh sách Issuer Bank

**User Story:** Là user vận hành tool, tôi muốn Backend_Service khởi tạo giao dịch trên `pay.ideal.nl` và lấy danh sách ngân hàng phát hành hỗ trợ, để có dữ liệu cần thiết cho bước sinh QR.

#### Acceptance Criteria

1. WHEN Backend_Service đã có `encoded_tx_url` và `sig` (Requirement 4), THE Backend_Service SHALL chọn 1 DeviceProfile từ danh sách `ideal.device_profiles` (Settings_Store) cố định cho toàn bộ vòng đời của IdealJob này (không đổi DeviceProfile giữa các request cùng job), và gọi `POST pay.ideal.nl/api/v1/transactions/{encoded_tx_url}/initiate` với body `{"deviceInfo": <DeviceProfile>, "httpReferrer": "https://chatgpt.com/"}`.
2. THE Backend_Service SHALL validate mỗi DeviceProfile trong `ideal.device_profiles` có `language` và `timeZone` khớp locale Hà Lan (`nl-NL` / `Europe/Amsterdam`) trước khi cho phép lưu vào Settings_Store — nhất quán với billing country `NL` đã xác lập ở Requirement 1, tránh tín hiệu bất thường dễ bị hệ thống anti-fraud phát hiện.
3. WHEN nhiều IdealJob chạy song song, THE Backend_Service SHALL phân bổ DeviceProfile luân phiên hoặc ngẫu nhiên giữa các job khác nhau (trong phạm vi danh sách `ideal.device_profiles`), để tránh nhiều job cùng dùng fingerprint giống nhau.
4. WHEN request `initiate` trả về thành công (HTTP 2xx), THE Backend_Service SHALL parse response thành IdealTransactionInitiate, gồm `view`, `amount`, `creditorName`, và `supportedIssuers[]`.
5. IF giá trị `view` nhận được khác `"INITIAL_VIEW"`, THEN THE Backend_Service SHALL áp dụng Fail_Fast_Policy, chuyển IdealJob sang `error`, và ghi log giá trị `view` thực tế nhận được — vì giá trị khác `INITIAL_VIEW` cho thấy giao dịch đang ở trạng thái khác (đã hết hạn, đã xử lý...) mà việc tiếp tục lấy `supportedIssuers[]` là không an toàn.
6. WHEN request `initiate` đã trả về thành công (HTTP 2xx, sau tiêu chí 4) VÀ response thiếu `supportedIssuers[]` hoặc `supportedIssuers[]` là danh sách rỗng, THEN THE Backend_Service SHALL áp dụng Fail_Fast_Policy, chuyển IdealJob sang `error`, và ghi log rõ nguyên nhân (không có issuer khả dụng). Việc kiểm tra này CHỈ áp dụng sau khi đã nhận response thành công — response lỗi HTTP được xử lý riêng theo tiêu chí 8.
7. THE Backend_Service SHALL parse mỗi phần tử `supportedIssuers[]` thành IssuerBank với đầy đủ field `id`, `deeplinkType`, `deeplink`, `availabilityStatus`.
8. IF request `initiate` trả về HTTP lỗi, THEN THE Backend_Service SHALL áp dụng Fail_Fast_Policy và chuyển IdealJob sang `error` với mã lỗi HTTP tương ứng.
9. THE Backend_Service SHALL ghi log realtime cho IdealJob số lượng IssuerBank nhận được và số tiền (`amount`)/`creditorName` của giao dịch.

---

### Requirement 6: Chọn Issuer Bank mặc định theo Settings Store

**User Story:** Là user vận hành tool, tôi muốn cấu hình ngân hàng phát hành mặc định qua Settings Store, để không phải hardcode 1 bank cố định và có thể đổi cấu hình bất cứ lúc nào.

#### Acceptance Criteria

1. THE Settings_Store SHALL cung cấp key `ideal.default_issuer` kiểu string, lưu mã IssuerBank (`id`) mặc định dùng làm căn cứ chọn IssuerBank khi Backend_Service xử lý `supportedIssuers[]` (tiêu chí 2).
2. WHEN Backend_Service nhận được `supportedIssuers[]` (Requirement 5) và giá trị `ideal.default_issuer` khớp với `id` của 1 IssuerBank có `availabilityStatus` khả dụng trong danh sách đó, THE Backend_Service SHALL chọn IssuerBank đó cho bước sinh QR (Requirement 7).
3. IF `ideal.default_issuer` không khớp với `id` của bất kỳ IssuerBank nào trong `supportedIssuers[]`, hoặc IssuerBank khớp có `availabilityStatus` không khả dụng, THEN THE Backend_Service SHALL áp dụng Fail_Fast_Policy, chuyển IdealJob sang `error`, và SHALL ghi log liệt kê đầy đủ `id` của các IssuerBank có `availabilityStatus` khả dụng trong `supportedIssuers[]` để user cập nhật cấu hình.
4. THE Settings_Store SHALL cung cấp key `ideal.known_issuers` kiểu list-of-string, lưu whitelist mã IssuerBank hợp lệ (giá trị khởi tạo gồm tối thiểu `ASNBNL21`, `RABONL2U`, `ABNANL2A`, `KNABNL2H`, `BITSNL2A`, `RBRBNL21`, `BUNQNL2A`, `TRIONL2U`, `FVLBNL22`, `NTSBDEB1`, `REVOLT21`), là nguồn duy nhất dùng để validate giá trị `ideal.default_issuer` ở tiêu chí 5 và 6.
5. WHEN user cập nhật giá trị `ideal.default_issuer` qua Frontend_App, THE Backend_Service SHALL validate giá trị mới thuộc whitelist `ideal.known_issuers` (tiêu chí 4) trước khi ghi vào Settings_Store.
6. IF giá trị `ideal.default_issuer` do user cung cấp không thuộc whitelist `ideal.known_issuers`, THEN THE Backend_Service SHALL từ chối lưu, trả lỗi validate liệt kê các mã hợp lệ hiện có trong whitelist, và SHALL NOT ghi giá trị không hợp lệ vào Settings_Store.
7. THE Settings_Store SHALL cho phép user cập nhật (thêm/xoá phần tử) whitelist `ideal.known_issuers` qua Frontend_App mà không cần sửa code, để khi `pay.ideal.nl` bổ sung ngân hàng mới, whitelist validate ở tiêu chí 5 và 6 phản ánh đúng danh sách mở rộng.
8. WHEN Frontend_App hiển thị dropdown chọn `ideal.default_issuer`, THE Frontend_App SHALL hiển thị tên ngân hàng thân thiện (ví dụ "ASN Bank", "Rabobank", "ABN AMRO") cho mỗi mã trong whitelist `ideal.known_issuers`, dựa trên 1 bảng ánh xạ tĩnh mã kỹ thuật (`id`) → tên hiển thị được định nghĩa trong code Frontend_App (không lưu trong Settings_Store); giá trị gửi lên Backend_Service khi lưu SHALL luôn là mã kỹ thuật (`id`), không phải tên hiển thị.
9. IF 1 mã IssuerBank trong whitelist `ideal.known_issuers` chưa có ánh xạ tên hiển thị tương ứng trong bảng ánh xạ tĩnh của Frontend_App (ví dụ ngân hàng mới vừa được user thêm vào whitelist), THEN THE Frontend_App SHALL hiển thị nguyên mã kỹ thuật (`id`) đó làm giá trị hiển thị thay thế trong dropdown, không để trống hoặc gây lỗi UI.

---

### Requirement 7: Tự sinh mã QR PNG từ Deeplink của Issuer đã chọn

**User Story:** Là user vận hành tool, tôi muốn tool tự vẽ mã QR từ deeplink của ngân hàng đã chọn, để quét bằng app ngân hàng mà không cần mở trình duyệt hoặc chọn bank trên UI.

#### Acceptance Criteria

1. WHEN IssuerBank đã được chọn (Requirement 6), THE Backend_Service SHALL lấy chuỗi `deeplink` của IssuerBank đó làm nội dung để sinh mã QR.
2. WHEN sinh mã QR, THE Backend_Service SHALL tự vẽ ảnh QR PNG **thuần** (không overlay thêm bất kỳ text/watermark nào lên ảnh) từ chuỗi `deeplink` bằng thư viện QR nội bộ của project (không phụ thuộc code UPI cũ), KHÔNG mở browser thật, KHÔNG cần user chọn bank trên Frontend_App.
3. THE Backend_Service SHALL chỉ chuyển `Job_Status` sang `qr_ready` khi CẢ HAI điều kiện đều thoả: (a) ảnh QR PNG đã được ghi thành công vào thư mục dữ liệu runtime riêng của Backend_Service (ngoài version control), với tên file dựa trên `job_id` (định danh duy nhất toàn hệ thống của IdealJob) để đảm bảo KHÔNG đụng tên giữa các job chạy song song, VÀ (b) đường dẫn ảnh đã được lưu thành công vào bản ghi IdealJob; nếu bất kỳ điều kiện nào thất bại, THE Backend_Service SHALL áp dụng Fail_Fast_Policy và chuyển IdealJob sang `error`.
4. THE Backend_Service SHALL cung cấp 1 API endpoint trả trực tiếp nội dung binary PNG theo `job_id` cho Frontend_App render `<img>`, KHÔNG encode base64 trong JSON response.
5. IF Frontend_App gọi API lấy ảnh QR cho 1 `job_id` mà IdealJob chưa đạt `qr_ready` hoặc không tồn tại, THEN THE Backend_Service SHALL trả lỗi rõ ràng (không trả file rỗng hoặc ảnh placeholder ngầm định) để Frontend_App phân biệt được với trường hợp thành công.
6. IF thư viện QR raise lỗi tường minh trong quá trình vẽ ảnh (ví dụ lỗi encode dữ liệu quá dài, lỗi I/O khi ghi file), THEN THE Backend_Service SHALL áp dụng Fail_Fast_Policy và chuyển IdealJob sang `error`; trường hợp `deeplink` rỗng đã được chặn từ bước chọn IssuerBank (Requirement 6) nên KHÔNG cần xử lý riêng ở tiêu chí này.
7. THE Backend_Service SHALL KHÔNG poll hoặc theo dõi trạng thái thanh toán sau khi IdealJob đạt `qr_ready` — nhiệm vụ của Backend_Service kết thúc ở việc hiển thị QR cho user.
8. WHERE HAR log không xác nhận rõ thời điểm hết hạn (TTL) của giao dịch/QR iDEAL, THE Backend_Service SHALL ghi nhận trường thời điểm hết hạn của IdealJob là "không xác định" (KHÔNG gán giá trị số mặc định tự suy đoán), và SHALL cho phép override qua Settings_Store khi giá trị này được xác nhận trong quá trình implement/kiểm thử thực tế.

---

### Requirement 8: Quản lý nhiều Job/Account song song

**User Story:** Là user vận hành tool, tôi muốn chạy nhiều job cho nhiều account cùng lúc, để tăng thông lượng lấy QR mà không phải chờ tuần tự.

#### Acceptance Criteria

1. THE Frontend_App SHALL cho phép user nhập nhiều account cùng lúc qua 1 ô nhập nhiều dòng (textarea), mỗi dòng theo định dạng `email|password|totp_secret` hoặc `email|access_token` (Requirement 1.1), tối đa 500 dòng cho 1 lần gửi; THE Backend_Service SHALL tạo 1 IdealJob cho mỗi dòng hợp lệ, theo đúng thứ tự dòng xuất hiện = thứ tự tạo job.
2. IF 1 hoặc nhiều dòng trong danh sách account không khớp định dạng hợp lệ nào ở tiêu chí 1, THEN THE Backend_Service SHALL LUÔN bỏ qua các dòng đó (KHÔNG tạo IdealJob cho dòng lỗi), vẫn tạo IdealJob cho các dòng hợp lệ còn lại (kể cả khi số dòng hợp lệ bằng 0 — trường hợp này Backend_Service SHALL trả về 0 job được tạo, KHÔNG coi là lỗi request), và LUÔN trả về cho Frontend_App danh sách đầy đủ các dòng bị bỏ qua kèm lý do cụ thể (ví dụ "thiếu ký tự phân tách `|`", "thiếu email").
3. THE Settings_Store SHALL cung cấp key `ideal.max_concurrent` kiểu số nguyên, giới hạn trong khoảng [1, 50], mặc định 5, quy định số lượng IdealJob tối đa được chạy đồng thời.
4. WHILE số IdealJob đang ở trạng thái `running` đạt giá trị `ideal.max_concurrent`, THE Job_Manager SHALL giữ các IdealJob mới ở trạng thái `pending` cho đến khi có job khác kết thúc (đạt `qr_ready`, `error`, hoặc `stopped`).
5. WHEN 1 IdealJob đang `running` kết thúc (bất kỳ trạng thái cuối), THE Job_Manager SHALL tự động lấy 1 IdealJob `pending` tiếp theo (theo thứ tự tạo) để chuyển sang `running`, nếu còn slot trống.
6. WHEN user yêu cầu dừng 1 IdealJob đang `running` hoặc `pending`, THE Backend_Service SHALL chuyển IdealJob đó sang `stopped` và giải phóng tài nguyên liên quan (bao gồm ProxyLease nếu đã cấp).
7. WHEN user yêu cầu ẩn 1 IdealJob đã kết thúc (`qr_ready`, `error`, hoặc `stopped`) khỏi danh sách hiển thị, THE Frontend_App SHALL không hiển thị job đó nữa trên Single_Screen_UI, nhưng THE Backend_Service SHALL KHÔNG xoá log/dữ liệu của job đó (giữ nguyên cho mục đích audit, nhất quán với Requirement 14).
8. THE Backend_Service SHALL phát trạng thái và log của toàn bộ IdealJob cho Frontend_App qua kênh realtime dạng Server-Sent Events (SSE) một chiều server→client; WHEN `Job_Status` của 1 IdealJob thay đổi hoặc có dòng log mới, THE Backend_Service SHALL đẩy sự kiện SSE tương ứng trong vòng 2 giây kể từ khi sự kiện xảy ra.
9. IF giá trị `ideal.max_concurrent` do user nhập không phải số nguyên trong khoảng [1, 50], THEN THE Backend_Service SHALL từ chối lưu vào Settings_Store và trả lỗi validate rõ ràng.

---

### Requirement 9: Proxy Pool xoay vòng cho mỗi Job

**User Story:** Là user vận hành tool, tôi muốn mỗi job dùng 1 proxy riêng lấy từ pool xoay vòng, để tránh nhiều job cùng lộ 1 địa chỉ IP.

#### Acceptance Criteria

1. THE Settings_Store SHALL lưu danh sách proxy (raw line hoặc template chứa placeholder `{SID}`) tại key `proxy.list` (kiểu list-of-string) và chiến lược xoay vòng tại key `proxy.rotation_mode` (`round_robin` hoặc `least_used`), KHÔNG lưu ở file JSON riêng.
2. WHERE `proxy.list` rỗng (không có proxy nào được cấu hình), THE ProxyPool SHALL vận hành ở Direct_Mode — mọi IdealJob chạy trực tiếp không qua proxy, và đây SHALL được coi là hành vi hợp lệ, KHÔNG phải lỗi.
3. WHEN 1 IdealJob chuyển sang `running` VÀ `proxy.list` không rỗng, THE ProxyPool SHALL cấp 1 ProxyLease cho job đó theo chiến lược đã cấu hình (round-robin hoặc least-used), với giới hạn số lease đồng thời trên mỗi proxy quy định tại key `proxy.max_leases_per_proxy` (kiểu số nguyên dương, mặc định 1).
4. IF `proxy.list` không rỗng NHƯNG toàn bộ proxy trong danh sách đã bị `mark_dead` hoặc đã đạt giới hạn `proxy.max_leases_per_proxy` tại thời điểm 1 IdealJob cần cấp proxy — bao gồm cả trường hợp proxy cuối cùng còn khả dụng chuyển sang không khả dụng NGAY TRONG LÚC job đó đang chờ được cấp — THEN THE Backend_Service SHALL áp dụng Fail_Fast_Policy ngay lập tức đối với IdealJob đang chờ, chuyển sang `error` với thông báo rõ nguyên nhân "không còn proxy khả dụng" (khác với trường hợp Direct_Mode ở tiêu chí 2), KHÔNG giữ job ở trạng thái chờ vô hạn.
5. WHEN 1 IdealJob kết thúc (đạt `qr_ready`, `error`, hoặc `stopped`), THE ProxyPool SHALL nhận lại ProxyLease tương ứng (release) để proxy đó khả dụng cho job khác.
6. WHEN 1 proxy được ghi nhận lỗi kết nối liên tiếp đạt ngưỡng cấu hình tại key `proxy.dead_threshold` (kiểu số nguyên dương, mặc định 3), THE ProxyPool SHALL `mark_dead` proxy đó và loại khỏi vòng xoay cho đến khi được `mark_alive` lại (thủ công qua Frontend_App).
7. WHERE proxy dùng template chứa placeholder `{SID}`, THE ProxyPool SHALL materialize placeholder đó thành giá trị session cụ thể trước khi gán cho ProxyLease, đảm bảo mỗi lần lease có định danh session riêng khi cần.
8. THE ProxyPool SHALL là thành phần thuộc `core/`, KHÔNG chứa logic đặc thù iDEAL, để dùng lại được cho các payment module khác trong tương lai.

---

### Requirement 10: Cache Cookie/Session theo Account

**User Story:** Là user vận hành tool, tôi muốn cache cookie/session của mỗi account, để không phải đăng nhập lại liên tục và giảm rủi ro bị hệ thống ChatGPT nghi ngờ hoạt động bất thường.

#### Acceptance Criteria

1. THE Settings_Store SHALL cung cấp key `session_cache.ttl_hours` (kiểu số nguyên, khoảng [1, 720], mặc định 24) và `session_cache.enabled` (kiểu boolean, mặc định true) để cấu hình AccountSessionCache.
2. WHERE `session_cache.enabled` = true, WHEN Backend_Service cần session cho 1 account, THE Backend_Service SHALL kiểm tra AccountSessionCache trước khi thực hiện đăng nhập pure-HTTP mới.
3. WHILE bản ghi cache của 1 account chưa vượt `session_cache.ttl_hours` tính từ thời điểm lưu, THE Backend_Service SHALL coi bản ghi đó là còn hợp lệ để tái sử dụng.
4. WHEN bản ghi cache được tái sử dụng, THE Backend_Service SHALL revalidate bằng cách gọi `GET /api/auth/session` trước khi dùng cho các bước checkout; IF revalidate thất bại (session đã bị huỷ phía ChatGPT), THEN THE Backend_Service SHALL loại bỏ bản ghi cache đó và thực hiện đăng nhập pure-HTTP mới.
5. WHEN đăng nhập pure-HTTP mới thành công, THE Backend_Service SHALL ghi/cập nhật bản ghi AccountSessionCache cho account đó kèm thời điểm lưu.
6. WHERE `session_cache.enabled` = false, THE Backend_Service SHALL luôn thực hiện đăng nhập pure-HTTP mới cho mỗi IdealJob, KHÔNG đọc/ghi AccountSessionCache.
7. IF việc ghi file cache (tiêu chí 5) thất bại do lỗi I/O, THEN THE Backend_Service SHALL KHÔNG chuyển IdealJob sang `error` vì lý do này — chỉ ghi log mức warning và tiếp tục flow bình thường (job vẫn đăng nhập được, chỉ mất khả năng reuse ở lần chạy sau); nếu SAU đó job gặp lỗi khác không liên quan (ví dụ lỗi đăng nhập, lỗi checkout), THE Backend_Service SHALL vẫn xử lý lỗi đó theo Fail_Fast_Policy như bình thường — lỗi ghi cache KHÔNG che giấu hoặc miễn trừ job khỏi các lỗi khác xảy ra sau đó.
8. THE Backend_Service SHALL cung cấp API để xoá (clear) AccountSessionCache của 1 account cụ thể; IF account đó không có bản ghi cache tồn tại, THEN THE Backend_Service SHALL coi yêu cầu xoá là thành công (idempotent), KHÔNG trả lỗi.
9. THE Backend_Service SHALL cung cấp API để xoá toàn bộ AccountSessionCache (clear all) của mọi account, phục vụ vận hành khi cần ép toàn bộ job đăng nhập lại.

---

### Requirement 11: Settings Store SQLite làm nguồn cấu hình duy nhất

**User Story:** Là user vận hành tool, tôi muốn mọi cấu hình runtime được lưu trong SQLite Settings Store, để có 1 nguồn sự thật duy nhất, dễ audit và không rải rác trên nhiều file config.

#### Acceptance Criteria

1. THE Backend_Service SHALL đọc toàn bộ cấu hình runtime thuộc whitelist key (tiêu chí 7) từ Settings_Store tại thời điểm khởi động (startup), KHÔNG đọc từ file JSON/YAML config riêng.
2. WHEN user thay đổi 1 giá trị cấu hình qua Frontend_App, THE Backend_Service SHALL ghi giá trị mới vào Settings_Store theo cơ chế write-through ngay khi request xử lý xong, và áp dụng giá trị mới cho các IdealJob tạo SAU thời điểm đó (KHÔNG retroactive cho IdealJob đang `running`).
3. IF giá trị cấu hình do user cung cấp không khớp kiểu dữ liệu hoặc phạm vi hợp lệ đã định nghĩa cho key đó, THEN THE Backend_Service SHALL chính thức từ chối request ghi đó (trả lỗi, KHÔNG âm thầm bỏ qua), giữ nguyên giá trị cũ đang có hiệu lực trong Settings_Store, và trả lỗi validate cho Frontend_App gồm: tên key, kiểu/phạm vi mong đợi, và giá trị bị từ chối.
4. THE Backend_Service SHALL định nghĩa rõ danh sách whitelist các key hợp lệ cùng type constraint tương ứng (tiêu chí 7) trước khi cho phép đọc/ghi key đó. IF có yêu cầu đọc hoặc ghi 1 key không thuộc whitelist, THEN THE Backend_Service SHALL từ chối request đó và trả lỗi rõ ràng "key không hợp lệ", KHÔNG âm thầm bỏ qua hoặc tạo key mới ngoài whitelist.
5. THE Frontend_App SHALL KHÔNG sử dụng `localStorage` để lưu bất kỳ giá trị cấu hình runtime nào; `localStorage` CHỈ được dùng cho nội dung draft nhập tay tạm thời (ví dụ textarea nhập danh sách account) và không phải là nguồn sự thật cho cấu hình.
6. WHEN Backend_Service khởi động lại (restart), THE Backend_Service SHALL khôi phục toàn bộ cấu hình từ Settings_Store, và giá trị đọc lại SHALL khớp chính xác với giá trị đã ghi lần cuối trước khi restart.
7. THE Settings_Store SHALL whitelist tối thiểu các key sau, cùng type/range:

   | Key | Type | Range/Default |
   |---|---|---|
   | `ideal.default_issuer` | string | thuộc `ideal.known_issuers` |
   | `ideal.known_issuers` | list-of-string | tối thiểu 11 mã khởi tạo (Requirement 6.4) |
   | `ideal.max_concurrent` | int | [1, 50], default 5 |
   | `ideal.refresh_poll_max_attempts` | int | ≥ 1 |
   | `ideal.refresh_poll_delay_seconds` | number | > 0 |
   | `ideal.stripe_request_timeout_seconds` | number | > 0, default 30 |
   | `ideal.stripe_max_retry_attempts` | int | ≥ 1, default 3 |
   | `ideal.stripe_retry_backoff_seconds` | number | > 0, default 0.5 |
   | `ideal.device_profiles` | list-of-object | mỗi object khớp DeviceProfile, locale NL |
   | `proxy.list` | list-of-string | có thể rỗng (Direct_Mode) |
   | `proxy.rotation_mode` | string enum | `round_robin` \| `least_used`, default `round_robin` |
   | `proxy.max_leases_per_proxy` | int | ≥ 1, default 1 |
   | `proxy.dead_threshold` | int | ≥ 1, default 3 |
   | `session_cache.enabled` | bool | default true |
   | `session_cache.ttl_hours` | int | [1, 720], default 24 |
   | `web.auth_token` | string | non-empty (Requirement 14) |

---

### Requirement 12: Giao diện 1 màn hình duy nhất, responsive

**User Story:** Là user vận hành tool, tôi muốn toàn bộ thao tác (nhập account, theo dõi job, xem QR, cấu hình) nằm trên 1 màn hình, để không phải chuyển tab qua lại và dùng được thuận tiện trên cả điện thoại và máy tính.

#### Acceptance Criteria

1. THE Frontend_App SHALL hiển thị toàn bộ chức năng chính (nhập account/tạo job mới, danh sách IdealJob với `Job_Status` realtime, khu vực hiển thị QR của job đang chọn, khu vực cấu hình Settings_Store) trên Single_Screen_UI, KHÔNG có điều hướng sang route/tab khác cho các chức năng này.
2. THE Frontend_App SHALL hiển thị khu vực cấu hình Settings_Store dưới dạng panel dạng collapsible/accordion (mặc định thu gọn), để không chiếm diện tích màn hình chính khi không cần chỉnh cấu hình.
3. THE Frontend_App SHALL hiển thị danh sách IdealJob dạng compact theo mặc định (mỗi dòng: định danh account đã mask, `Job_Status`, thời điểm cập nhật gần nhất), và hiển thị đầy đủ log/QR chi tiết của 1 IdealJob khi user click chọn job đó; WHEN user chủ động chọn xem chi tiết nhiều IdealJob cùng lúc (ví dụ mở nhiều panel chi tiết), THE Frontend_App SHALL cho phép hiển thị đồng thời các panel chi tiết đó — mặc định compact chỉ nhằm tránh hiển thị TỰ ĐỘNG full chi tiết mọi job khi chưa có yêu cầu rõ ràng từ user, không giới hạn số lượng panel chi tiết user có thể chủ động mở.
4. WHEN kích thước viewport chuyển giữa desktop (≥ 1024px) và mobile (< 768px), THE Frontend_App SHALL tự điều chỉnh layout (ví dụ chuyển từ nhiều cột sang xếp dọc) sao cho các phần tử tương tác chính (nút, input, danh sách job) không bị che khuất; một số overflow cục bộ (ví dụ nội dung log dài cần scroll trong khung riêng) là chấp nhận được miễn là layout tổng thể vẫn thích ứng hợp lý và không phá vỡ khả năng sử dụng.
5. WHEN 1 IdealJob chuyển trạng thái (`Job_Status` thay đổi) hoặc có log mới, THE Frontend_App SHALL cập nhật hiển thị trong vòng 2 giây (nhất quán với Requirement 8.8) mà không yêu cầu user tải lại trang.
6. WHEN 1 IdealJob đạt `qr_ready`, THE Frontend_App SHALL hiển thị ảnh QR tương ứng ngay trên Single_Screen_UI, với kích thước hiển thị tối thiểu 240×240 pixel trên màn hình mobile để đảm bảo quét được bằng camera điện thoại.
7. WHEN user chỉnh 1 giá trị cấu hình trên khu vực Settings, THE Frontend_App SHALL gọi API ghi Settings_Store và hiển thị phản hồi thành công/thất bại ngay trên cùng màn hình; IF ghi thất bại, THEN THE Frontend_App SHALL giữ nguyên giá trị hiển thị trước đó (KHÔNG cập nhật UI theo giá trị bị từ chối).
8. THE Frontend_App SHALL hiển thị được đồng thời trạng thái tổng quan của toàn bộ IdealJob đang chạy song song (qua danh sách compact ở tiêu chí 3) mà không yêu cầu chuyển view.
9. THE Frontend_App SHALL đảm bảo mọi phần tử tương tác (nút, input, dropdown) có kích thước chạm tối thiểu 44×44 pixel trên viewport mobile, để không vỡ layout hoặc khó bấm.

---

### Requirement 13: Kiến trúc module hoá SOLID, dễ mở rộng payment method khác

**User Story:** Là dev duy trì tool, tôi muốn logic đặc thù iDEAL tách biệt khỏi phần core, để có thể thêm phương thức thanh toán khác trong tương lai mà không phải sửa lại phần lõi.

#### Acceptance Criteria

1. THE Backend_Service SHALL tổ chức code theo Payment_Module_Boundary: mọi logic đặc thù iDEAL (checkout, Stripe, issuer, IdealProfileGenerator, render QR) SHALL nằm trong package `payments/ideal/`.
2. THE Backend_Service SHALL tổ chức Job_Manager (quản lý hàng đợi, concurrency, chuyển `Job_Status`) trong package `core/`; Job_Manager SHALL NOT chứa logic đặc thù của bất kỳ payment method cụ thể nào.
3. THE Backend_Service SHALL định nghĩa interface `PaymentFlowHandler` trong `core/` — nhận 1 Job và trả về JobResult (trạng thái kết thúc thuộc Job_Status); Job_Manager SHALL chỉ tương tác với payment logic thông qua interface này, KHÔNG gọi trực tiếp hàm/class cụ thể của `payments/ideal/`.
4. THE `payments/ideal/` SHALL implement `PaymentFlowHandler` (chứa toàn bộ logic Requirement 1–7) và tự đăng ký (register) với Job_Manager theo loại payment method tương ứng, để `core/` KHÔNG cần hardcode danh sách payment method cụ thể.
5. WHEN cần thêm 1 payment method mới trong tương lai (ví dụ SEPA, UPI phiên bản mới), THE kiến trúc SHALL cho phép thêm 1 package `payments/<method>/` mới implement `PaymentFlowHandler` và tự đăng ký, mà KHÔNG cần sửa đổi `core/`.
6. THE Settings_Store SHALL chỉ cho phép các payment module định nghĩa key thuộc namespace riêng của module đó (ví dụ `ideal.*`), TRỪ các key thực sự dùng chung ở tầng core (`proxy.*`, `session_cache.*`, `web.*`).
7. IF 1 thay đổi trong `payments/ideal/` yêu cầu sửa đổi `core/` (bao gồm sửa Job_Manager hoặc interface `PaymentFlowHandler`) để hoạt động, THEN đó SHALL được xem là vi phạm Payment_Module_Boundary và cần thiết kế lại phần tiếp giáp (interface/abstraction) trước khi merge.

---

### Requirement 14: Xử lý lỗi, logging, bảo mật API nội bộ và nguyên tắc Fail-Fast

**User Story:** Là dev duy trì tool, tôi muốn mọi lỗi được xử lý theo nguyên tắc fail-fast, log không lộ dữ liệu nhạy cảm, và API nội bộ được xác thực, để dễ chẩn đoán sự cố mà không có hành vi che lỗi ngầm hoặc lộ dữ liệu/service không an toàn.

#### Acceptance Criteria

1. WHEN bất kỳ bước pure-HTTP nào trong luồng (Requirement 1–5) trả về response không đúng kỳ vọng, THE Backend_Service SHALL áp dụng Fail_Fast_Policy: dừng xử lý bước đó ngay, KHÔNG thử tiếp bước sau với dữ liệu không hợp lệ (trừ các retry có giới hạn đã quy định rõ ở Requirement 2.6 và Requirement 4.5).
2. WHEN IdealJob chuyển sang `error`, THE Backend_Service SHALL ghi log chứa: bước xảy ra lỗi, mã lỗi HTTP (nếu có), và mô tả nguyên nhân cụ thể (không dùng thông báo lỗi chung mơ hồ); việc ghi log này KHÔNG bắt buộc phải dừng tức thì các luồng xử lý khác không liên quan (ví dụ các IdealJob khác đang `running` song song) — mỗi IdealJob dừng độc lập theo Fail_Fast_Policy của chính nó (Requirement 14.1), không ảnh hưởng tới job khác.
3. THE Backend_Service SHALL KHÔNG bắt lỗi rộng (catch-all) rồi âm thầm bỏ qua để IdealJob tiếp tục chạy với dữ liệu không hợp lệ hoặc thiếu field bắt buộc.
4. THE Backend_Service SHALL KHÔNG sử dụng giá trị mặc định ngầm định (hardcoded fallback) cho các field bắt buộc còn thiếu trong response Stripe/ChatGPT/iDEAL — thiếu field bắt buộc SHALL luôn dẫn tới `error`, không suy diễn giá trị thay thế.
5. WHERE 1 giá trị cấu hình bảo mật/an toàn (bao gồm token xác thực API nội bộ tại key `web.auth_token`, xác thực proxy) chưa được cấu hình rõ ràng, THE Backend_Service SHALL mặc định ở trạng thái an toàn hơn (từ chối truy cập), yêu cầu user cấu hình rõ ràng qua Settings_Store, KHÔNG mặc định ở trạng thái kém an toàn hơn (ví dụ KHÔNG mặc định bỏ qua auth khi thiếu token).
6. WHEN Backend_Service khởi động và được cấu hình để lắng nghe trên địa chỉ mạng không phải loopback (bind ra ngoài `127.0.0.1`/`localhost`) MÀ `web.auth_token` chưa được cấu hình (rỗng hoặc thiếu), THE Backend_Service SHALL áp dụng Fail_Fast_Policy ngay tại thời điểm khởi động: từ chối start, ghi log rõ nguyên nhân, KHÔNG cho phép service chạy không xác thực khi có khả năng truy cập từ ngoài máy cục bộ. WHERE Backend_Service được cấu hình bind CHỈ trên loopback (`127.0.0.1`/`localhost`) VÀ `web.auth_token` chưa được cấu hình, THE Backend_Service SHALL cho phép khởi động (phục vụ phát triển/thử nghiệm cục bộ) nhưng SHALL ghi log mức warning nêu rõ API đang chạy không xác thực.
7. WHEN Frontend_App gọi bất kỳ API nào của Backend_Service, THE Backend_Service SHALL yêu cầu header xác thực chứa giá trị khớp `web.auth_token`; IF thiếu hoặc sai giá trị, THEN THE Backend_Service SHALL từ chối request với lỗi xác thực rõ ràng, KHÔNG thực thi logic nghiệp vụ của request đó.
8. THE Backend_Service SHALL áp dụng Sensitive_Data_Redaction cho mọi giá trị nhạy cảm (password, `totp_secret`, cookie, access_token, proxy credential, `sig`, `web.auth_token`) trước khi ghi vào log hoặc phát qua kênh realtime (SSE) — KHÔNG bao giờ ghi/log giá trị thô của các trường này.
---

### Requirement 15: CLI debug/test tool dùng chung logic core + payments/ideal

**User Story:** Là dev duy trì tool, tôi muốn có 1 CLI debug/test chạy trực tiếp từ terminal, dùng chung 100% logic của `core/` + `payments/ideal/` (không copy, không tách API), để tôi có thể verify flow end-to-end và thao tác Settings/session-cache nhanh mà không cần start FastAPI hay Frontend_App.

#### Acceptance Criteria

1. THE iDEAL_QR_Tool SHALL cung cấp 1 tầng CLI (Debug_CLI) đặt tại `backend/app/cli/`, expose qua entry point `python -m app.cli` VÀ console script `ideal-qr` (khai báo trong `pyproject.toml` `[project.scripts]`). Debug_CLI SHALL dùng cùng instance `SettingsRepository`, `ProxyPool`, `AccountSessionCache`, `JobManager`, `SseBroadcaster`, `IdealFlowHandler` với Backend_Service — KHÔNG copy/duplicate logic, KHÔNG có branch riêng "debug mode" trong core hoặc `payments/ideal/`.

2. THE Debug_CLI SHALL cung cấp tối thiểu 6 sub-command:
   - `run <account_line>` — chạy 1 IdealJob end-to-end cho 1 dòng account (`email|password|totp_secret` hoặc `email|access_token`), stream log realtime ra stdout, khi `qr_ready` in đường dẫn file QR PNG đã ghi.
   - `run-batch <path_to_file>` — đọc file (mỗi dòng 1 account, encoding UTF-8), tạo batch job đồng thời tôn trọng `ideal.max_concurrent` (Requirement 8.4), in bảng tổng kết cuối gồm `job_id`, `status`, `artifact_path` (nếu có), `error_code` (nếu có).
   - `settings get [<key>] [--prefix <namespace>]` — nếu truyền `<key>` cụ thể → in giá trị hiện tại; nếu truyền `--prefix` → in toàn bộ key trong namespace đó; nếu không truyền cả 2 → in toàn bộ Settings.
   - `settings set <key> <value>` — validate qua `SettingsRepository.set` (whitelist + type constraint, Requirement 11.3, 11.4), value SHALL được parse theo type constraint đã đăng ký của key (int/number/bool → parse literal; string → nguyên chuỗi; `list_str`/`list_object` → parse JSON). IF vi phạm whitelist/type, THEN THE Debug_CLI SHALL in message lỗi rõ nguyên nhân (`key` + `reason` từ `SettingsValidationError`) và exit code khác 0.
   - `settings dump` — dump toàn bộ Settings ra stdout dạng JSON (dùng cho snapshot/backup).
   - `session-cache clear [<account_key>] [--all]` — xoá cache của 1 `account_key` cụ thể; hoặc `--all` để xoá toàn bộ (Requirement 10.8, 10.9); KHÔNG cho phép chạy cả 2 tham số cùng lúc.

3. THE Debug_CLI SHALL bootstrap các singleton core theo đúng thứ tự đã định nghĩa trong `main.py` (Requirement 13.7): `DbEngine → SettingsRepository → ProxyPool/AccountSessionCache/SseBroadcaster/JobManager → register_ideal_namespace → apply_settings → register_ideal_handler`, để đảm bảo hành vi khớp Backend_Service — KHÔNG bypass validation Settings, KHÔNG bypass đăng ký handler. Path SQLite/cache mặc định dùng chung env var `IDEAL_QR_TOOL_DB_PATH` với Backend_Service; user có thể override qua `--db-path <path>` cấp command để chạy trên DB tạm không ảnh hưởng runtime chính.

4. THE Debug_CLI SHALL BỎ QUA hoàn toàn tầng HTTP auth (`web.auth_token`, Requirement 14.7) vì CLI chạy trong context local, KHÔNG đi qua FastAPI dependency `require_auth_token`. Yêu cầu auth ở Requirement 14.5/14.7 CHỈ áp dụng cho tầng HTTP; Debug_CLI truy cập trực tiếp core/payments trong cùng process nên KHÔNG cần token.

5. WHEN Debug_CLI chạy `run` hoặc `run-batch`, THE Debug_CLI SHALL subscribe vào `SseBroadcaster` (cùng broadcaster mà Backend_Service dùng) để nhận event `job_status`/`job_log` realtime, format thành dòng text và in ra stdout ngay khi nhận được (không buffer/không gom cuối) — đảm bảo hành vi log CLI khớp SSE stream mà Frontend_App nhận qua `GET /api/events/stream` (Requirement 8.8, 12.5).

6. THE Debug_CLI SHALL hỗ trợ 2 output mode qua flag `--format <text|json>` (default `text`):
   - `text` → dòng log human-readable format `[{iso_ts}] [{job_id}] [{level}] {message}`.
   - `json` → mỗi dòng là 1 JSON object độc lập (line-delimited JSON / JSONL) chứa toàn bộ field event gốc — dùng để test suite/script pipe đọc được và parse cấu trúc dữ liệu chính xác.
   Format áp dụng đồng nhất cho log realtime, kết quả command `settings get`/`settings dump`, và tổng kết `run-batch`.

7. THE Debug_CLI SHALL trả exit code phân loại rõ:
   - `0` — command hoàn tất bình thường; với `run` cụ thể là job đạt `qr_ready`, với `run-batch` là TẤT CẢ job đều `qr_ready`.
   - `1` — lỗi cấu hình (Settings validate fail, thiếu file input, tham số CLI sai).
   - `2` — lỗi runtime của flow (`run`/`run-batch` có ít nhất 1 job kết thúc `error` hoặc `stopped`).
   - `130` — user Ctrl+C (SIGINT); WHEN nhận SIGINT, THE Debug_CLI SHALL propagate cancel tới tất cả IdealJob đang chạy (`JobManager.stop`) trước khi exit, KHÔNG bỏ mặc handler dangling.

8. THE Debug_CLI SHALL áp dụng Sensitive_Data_Redaction (Requirement 14.8) cho mọi giá trị nhạy cảm khi in log/kết quả ra stdout — dùng chung `core/redaction.py` (Task 4.1), KHÔNG viết logic redact riêng ở tầng CLI.

9. THE Debug_CLI SHALL KHÔNG start FastAPI server, KHÔNG mở HTTP socket, KHÔNG thêm dependency mới ngoài stdlib (`argparse` cho parse tham số) — mọi thư viện đã dùng (`httpx`, `qrcode`, `aiosqlite`, `sse-starlette`) SHALL tái sử dụng nguyên vẹn nếu cần.

10. THE Debug_CLI SHALL tôn trọng đầy đủ Payment_Module_Boundary (Requirement 13): module `app/cli/` SHALL import từ `app.core.*` VÀ `app.payments.ideal` (qua cùng entry `register_ideal_namespace`/`register_ideal_handler` mà `main.py` dùng), KHÔNG import chi tiết internal của `payments/ideal/*` mà không thông qua interface `PaymentFlowHandler`/registry. Đây là điểm tích hợp thứ hai (sau `main.py`) — dev thêm payment method mới trong tương lai chỉ cần đăng ký vào registry, CLI tự support được.

