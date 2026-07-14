# Thiết kế kỹ thuật — iDEAL QR Tool

## Overview

iDEAL QR Tool là **project mới hoàn toàn**, đặt tại `ideal_qr_tool/` ở root workspace, tách biệt vật lý 100% khỏi `gpt_signup_hybrid` — không import, không dùng chung `venv`, không dùng chung SQLite. Mục tiêu: tự động chạy pure-HTTP flow (đăng nhập ChatGPT → checkout NL/EUR → Stripe init/elements/confirm → approve/redirect → initiate transaction pay.ideal.nl → chọn issuer → vẽ QR PNG) cho nhiều account song song, và hiển thị kết quả trên 1 màn hình Vue duy nhất.

Ngăn xếp công nghệ:

- **Backend**: Python 3.11+, FastAPI (async), `httpx` (async HTTP client) cho toàn bộ request pure-HTTP, `qrcode` + `Pillow` để vẽ QR PNG, SQLite (qua `sqlite3`/`aiosqlite`) làm Settings Store, `sse-starlette` (hoặc response `text/event-stream` viết tay) cho kênh SSE.
- **Frontend**: Vue 3 (Composition API) + Vite, không dùng UI framework nặng (giữ bundle nhỏ, phù hợp Single_Screen_UI), state quản lý bằng Pinia store.
- **Không có file config JSON/YAML nào khác** ngoài `pyproject.toml`/`package.json` (tooling, không phải runtime config nghiệp vụ). Mọi runtime config nghiệp vụ nằm trong bảng `settings` của SQLite riêng của tool (không đụng `data.db` của `gpt_signup_hybrid`).

### Quyết định kiến trúc chính

1. **Payment_Module_Boundary triệt để qua interface `PaymentFlowHandler`** (Requirement 13). `core/` không import bất kỳ module nào trong `payments/ideal/`; ngược lại `payments/ideal/` import `core/` và tự đăng ký (`register`) vào `Job_Manager` tại thời điểm `import` package (side-effect có kiểm soát, tương tự pattern plugin registry). Điều này cho phép thêm `payments/sepa/` sau này chỉ bằng cách thêm package mới, không sửa `core/`.

2. **`httpx.AsyncClient` thay vì `curl_cffi`**. Lý do: toàn bộ flow là request tới REST API JSON thuần (chatgpt.com backend-api, api.stripe.com, pay.ideal.nl) — không có Cloudflare/TLS-fingerprint challenge nghiêm ngặt như trang HTML render. `httpx` hỗ trợ native `async`, connection pooling, proxy per-request (khớp nhu cầu ProxyLease đổi theo từng job), và cấu hình timeout/retry rõ ràng — phù hợp Job_Manager concurrency mô hình async. `curl_cffi` chỉ cần thiết khi phải giả TLS fingerprint của browser thật để qua bot-detection tầng TLS; nếu quá trình implement phát hiện chatgpt.com/Stripe chặn theo JA3 fingerprint, đây là điểm cần đổi lại (ghi chú rủi ro, không chặn thiết kế).

3. **Job_Manager là generic scheduler, không biết `Job_Status` cụ thể của payment nào**. `Job_Manager` chỉ thấy `PaymentFlowHandler.run(job) -> JobResult`; `JobResult.status` là 1 trong enum `Job_Status` chung (`pending/running/qr_ready/error/stopped`) định nghĩa ở `core/`. Tên trạng thái `qr_ready` tuy có vẻ đặc thù iDEAL nhưng được định nghĩa ở `core/` như 1 trạng thái "thành công, có artifact hiển thị" — đây là compromise được chấp nhận vì Requirement 8/13 đều dùng chung enum `Job_Status`, và tên `qr_ready` mô tả đúng ý nghĩa chung "artifact đã sẵn sàng" cho mọi payment method dùng QR trong tương lai (khác `succeeded` là tên trung lập hơn — nhưng requirements đã cố định thuật ngữ `qr_ready`).

4. **ProxyPool + AccountSessionCache là service `core/` dùng chung, viết mới**. Không import code UPI cũ, nhưng giữ pattern lease-based + template `{SID}` đã proven.

5. **SSE một chiều đơn giản** (không cần multiplexer phức tạp như `unified-sse-mux` vì chỉ có 1 loại event stream: job status/log). 1 endpoint `GET /api/events/stream` broadcast toàn bộ event tới mọi client đang kết nối (tool chạy single-operator, không cần scope theo user).

6. **QR PNG lưu file, không base64 trong JSON** (Requirement 7.4) — endpoint riêng trả `image/png` binary, giảm tải payload SSE/API JSON.

## Architecture

### Cấu trúc thư mục

```
ideal_qr_tool/
  backend/
    app/
      core/
        __init__.py
        settings_store.py      # SettingsRepository (SQLite) — R11
        proxy_pool.py           # ProxyPool — R9
        proxy_format.py         # materialize {SID} template — R9.7
        job_manager.py          # Job_Manager generic — R8, R13
        payment_flow.py         # interface PaymentFlowHandler + Job/JobResult/Job_Status — R13
        session_cache.py        # AccountSessionCache (core, generic theo account key) — R10
        sse.py                  # SSE broadcaster — R8.8
        auth.py                 # middleware xác thực web.auth_token — R14
        db.py                   # DB engine (sqlite3 connection factory, schema init)
        redaction.py            # Sensitive_Data_Redaction helper — R14.8
        errors.py               # exception hierarchy chung (base cho IdealFlowError)
      payments/
        __init__.py             # registry chung (danh sách handler đã đăng ký)
        ideal/
          __init__.py           # register IdealFlowHandler với Job_Manager khi import
          flow.py                # IdealFlowHandler implement PaymentFlowHandler — R1-R7
          chatgpt_client.py      # login pure-HTTP + checkout + approve — R1, R4
          stripe_client.py       # init/elements/confirm/refresh — R2, R3, R4
          transaction_client.py  # initiate pay.ideal.nl + parse issuer — R5
          issuer_selector.py     # chọn issuer theo Settings — R6
          profile_generator.py   # IdealProfileGenerator (NL locale) — R3.1
          qr_renderer.py         # vẽ QR PNG từ deeplink — R7
          device_profile.py      # chọn/luân phiên DeviceProfile — R5.1-R5.3
          models.py              # CheckoutSession, StripePaymentPageInit, ...
          errors.py              # IdealFlowError + subclass theo bước
      api/
        __init__.py
        routes_jobs.py           # POST /jobs, GET /jobs, DELETE /jobs/{id}, GET /jobs/{id}/qr.png
        routes_settings.py       # GET/PUT /settings, /settings/bulk
        routes_session_cache.py  # DELETE /session-cache/{account_key}, DELETE /session-cache
        routes_events.py         # GET /events/stream (SSE)
        schemas.py                # Pydantic request/response models
        deps.py                   # FastAPI dependencies (auth, repo injection)
      main.py                    # FastAPI app factory, startup: apply_settings, fail-fast bind check
    pyproject.toml
    runtime/                     # (gitignored) SQLite file, QR PNG, session cache file
    tests/
      unit/
      property/
      integration/
  frontend/
    src/
      components/
        JobInputPanel.vue
        JobList.vue
        JobListItem.vue
        JobDetailPanel.vue
        SettingsAccordion.vue
        IssuerSelect.vue
        ProxyListEditor.vue
      composables/
        useJobsStore.ts         # Pinia store — jobs, actions
        useSettingsStore.ts      # Pinia store — settings cache + save
        useSse.ts                 # kết nối SSE, dispatch vào store
        useAuthToken.ts           # đọc/ghi web.auth_token cho request header
      App.vue
      main.ts
    package.json
    vite.config.ts
  README.md
```

Ranh giới `Payment_Module_Boundary` (Requirement 13): `core/` không có `import` nào trỏ tới `payments.ideal.*`. `payments/ideal/__init__.py` là nơi DUY NHẤT gọi `core.job_manager.register_handler("ideal", IdealFlowHandler())`. `main.py` chỉ cần `import app.payments.ideal` (side-effect registration) trước khi start server — đây là điểm tích hợp duy nhất giữa 2 tầng ngoài interface `PaymentFlowHandler`.

### Component diagram

```mermaid
flowchart TB
    subgraph FE["Frontend (Vue 3 + Vite)"]
        App["App.vue"]
        JIP["JobInputPanel"]
        JL["JobList (compact)"]
        JDP["JobDetailPanel<br/>(log + QR image)"]
        SA["SettingsAccordion"]
        JobsStore["useJobsStore (Pinia)"]
        SettingsStore["useSettingsStore (Pinia)"]
        SseComposable["useSse"]
    end

    subgraph API["api/ (FastAPI routes)"]
        RJ["routes_jobs"]
        RS["routes_settings"]
        RC["routes_session_cache"]
        RE["routes_events (SSE)"]
        Auth["auth middleware<br/>(web.auth_token)"]
    end

    subgraph Core["core/"]
        JM["Job_Manager<br/>(generic queue + concurrency)"]
        PFH["PaymentFlowHandler<br/>(interface)"]
        SS["Settings_Store<br/>(SQLite)"]
        PP["ProxyPool"]
        ASC["AccountSessionCache"]
        SSE["SSE broadcaster"]
    end

    subgraph Payments["payments/ideal/"]
        IFH["IdealFlowHandler<br/>implements PaymentFlowHandler"]
        CGC["ChatgptClient"]
        STC["StripeClient"]
        TXC["TransactionClient"]
        ISS["IssuerSelector"]
        PG["IdealProfileGenerator"]
        QR["QrRenderer"]
    end

    subgraph External["External services"]
        ChatGPT[("chatgpt.com<br/>backend-api")]
        Stripe[("api.stripe.com")]
        Ideal[("pay.ideal.nl")]
    end

    App --> JIP & JL & JDP & SA
    JIP --> JobsStore
    JL --> JobsStore
    JDP --> JobsStore
    SA --> SettingsStore
    JobsStore --> RJ
    JobsStore --> SseComposable
    SettingsStore --> RS
    SseComposable --> RE

    RJ --> Auth --> JM
    RS --> Auth --> SS
    RC --> Auth --> ASC
    RE --> Auth --> SSE

    JM -- "chỉ qua interface" --> PFH
    IFH -. "implements" .-> PFH
    JM --> PP
    JM --> SSE
    IFH --> CGC & STC & TXC & ISS & PG & QR
    CGC --> ASC
    CGC & STC & TXC --> PP
    IFH --> SS

    CGC --> ChatGPT
    STC --> Stripe
    TXC --> Ideal
```

### Sequence — Toàn bộ flow 1 IdealJob (Requirement 1–7)

```mermaid
sequenceDiagram
    autonumber
    participant JM as Job_Manager
    participant IFH as IdealFlowHandler
    participant ASC as AccountSessionCache
    participant CGC as ChatgptClient
    participant STC as StripeClient
    participant PG as IdealProfileGenerator
    participant TXC as TransactionClient
    participant ISS as IssuerSelector
    participant QR as QrRenderer
    participant PP as ProxyPool

    JM->>PP: acquire_lease(job_id)
    PP-->>JM: ProxyLease (hoặc Direct_Mode)
    JM->>IFH: run(job, lease)
    IFH->>ASC: get(account_key)
    alt cache hit + revalidate OK
        ASC-->>IFH: SessionBundle
    else cache miss/invalid
        IFH->>CGC: login(email, password, totp_secret)
        CGC-->>IFH: SessionBundle
        IFH->>ASC: save(account_key, SessionBundle)
    end
    IFH->>CGC: create_checkout(session, billing=NL/EUR)
    CGC-->>IFH: CheckoutSession
    IFH->>STC: init(checkout_session_id, publishable_key)
    STC-->>IFH: StripePaymentPageInit
    IFH->>STC: elements_sessions(deferred_intent=ideal)
    STC-->>IFH: StripeElementsSession
    IFH->>PG: generate(country_code=NL, email)
    PG-->>IFH: BillingAddress
    IFH->>STC: confirm(checkout_session_id, payment_method_data=ideal, BillingAddress)
    STC-->>IFH: ConfirmResult
    IFH->>CGC: approve(checkout_session_id, processor_entity)
    CGC-->>IFH: {result: approved}
    IFH->>STC: refresh_poll(checkout_session_id)
    loop tới khi có redirect_to_url hoặc hết ideal.refresh_poll_max_attempts
        STC-->>IFH: payment_page (chưa có redirect)
    end
    STC-->>IFH: redirect_to_url
    IFH->>STC: follow_redirect_302(redirect_to_url)
    STC-->>IFH: {encoded_tx_url, sig}
    IFH->>TXC: initiate(encoded_tx_url, sig, DeviceProfile)
    TXC-->>IFH: IdealTransactionInitiate (supportedIssuers[])
    IFH->>ISS: select(supportedIssuers, ideal.default_issuer)
    ISS-->>IFH: IssuerBank
    IFH->>QR: render_png(issuer.deeplink, job_id)
    QR-->>IFH: file_path
    IFH-->>JM: JobResult(status=qr_ready, qr_path)
    JM->>PP: release_lease(lease)
```

### State diagram — Job_Status (Requirement 8)

```mermaid
stateDiagram-v2
    [*] --> pending: tạo IdealJob (dòng account hợp lệ)
    pending --> running: Job_Manager cấp slot<br/>(< ideal.max_concurrent)
    running --> qr_ready: IdealFlowHandler trả JobResult thành công
    running --> error: Fail_Fast_Policy tại bất kỳ bước<br/>(R1-R7, R14)
    pending --> stopped: user stop khi còn pending
    running --> stopped: user stop khi đang running<br/>(release ProxyLease ngay)
    qr_ready --> [*]: terminal (ẩn khỏi UI theo yêu cầu, log giữ nguyên)
    error --> [*]: terminal
    stopped --> [*]: terminal
```

## Components and Interfaces

### `core/payment_flow.py` — interface `PaymentFlowHandler`

Interface trung tâm đảm bảo Payment_Module_Boundary (Requirement 13.3, 13.4). `core/` chỉ biết shape này, không biết `payments/ideal/` tồn tại.

```python
# core/payment_flow.py
from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
from typing import Protocol, Any


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    QR_READY = "qr_ready"
    ERROR = "error"
    STOPPED = "stopped"


@dataclass(frozen=True)
class Job:
    """Đơn vị công việc generic — payment_method là key registry, KHÔNG phải class cụ thể."""
    job_id: str
    payment_method: str          # ví dụ "ideal" — dùng để Job_Manager tra registry
    account_line: str            # raw input dòng account (email|password|totp_secret hoặc email|access_token)
    created_at: float
    cancellation_token: "CancellationToken"


@dataclass(frozen=True)
class JobResult:
    status: JobStatus
    artifact_path: str | None = None   # ví dụ đường dẫn QR PNG khi status=QR_READY
    error_code: str | None = None      # ví dụ "invalid_credential", "stripe_confirm_rejected"
    error_message: str | None = None   # đã qua Sensitive_Data_Redaction


class CancellationToken(Protocol):
    def is_cancelled(self) -> bool: ...
    def cancel(self) -> None: ...


class PaymentFlowHandler(Protocol):
    """Mỗi payment module implement interface này và tự đăng ký với Job_Manager.
    Job_Manager KHÔNG import bất kỳ implementation cụ thể nào."""

    async def run(self, job: Job, proxy_lease: "ProxyLease | None") -> JobResult:
        """Thực thi toàn bộ flow cho 1 job. PHẢI tôn trọng cancellation_token
        (kiểm tra định kỳ, dừng sớm và trả JobResult(status=STOPPED) nếu bị cancel)."""
        ...

    def parse_account_line(self, line: str) -> "ParsedAccount | AccountLineError":
        """Parse 1 dòng input thành account hợp lệ cho payment method này,
        hoặc trả lỗi lý do cụ thể (Requirement 8.2). KHÔNG raise exception cho lỗi format —
        trả error object để Job_Manager tổng hợp danh sách dòng bị bỏ qua."""
        ...
```

### `core/job_manager.py` — Job_Manager

```python
# core/job_manager.py
class JobManager:
    """Quản lý hàng đợi Job generic theo PaymentFlowHandler đã đăng ký.
    KHÔNG biết chi tiết payment method — chỉ tra registry theo Job.payment_method."""

    def __init__(self, settings: SettingsStore, proxy_pool: ProxyPool, sse: SseBroadcaster) -> None: ...

    def register_handler(self, payment_method: str, handler: PaymentFlowHandler) -> None:
        """Gọi bởi payments/<method>/__init__.py khi import. Raise nếu đã đăng ký trùng key."""

    async def submit_batch(self, payment_method: str, lines: list[str]) -> BatchSubmitResult:
        """R8.1, R8.2: parse mỗi dòng qua handler.parse_account_line, tạo Job cho dòng hợp lệ
        theo đúng thứ tự, trả về (created_job_ids, skipped_lines_with_reason)."""

    async def _scheduler_loop(self) -> None:
        """Vòng lặp nền: khi có slot trống (running_count < ideal.max_concurrent),
        lấy 1 job pending theo thứ tự tạo, acquire ProxyLease, gọi handler.run(),
        cập nhật Job_Status, phát SSE, release lease khi kết thúc (R8.4, R8.5, R9.5)."""

    async def stop(self, job_id: str) -> None:
        """R8.6: set cancellation_token, nếu job đang pending chuyển thẳng sang stopped;
        nếu running, tín hiệu cancel cho handler và release lease khi handler thoát."""

    def get_settings_snapshot_for_new_jobs(self) -> dict:
        """R11.2: mỗi job mới đọc snapshot Settings tại thời điểm TẠO job (không retroactive)."""
```

Concurrency control: `_scheduler_loop` dùng `asyncio.Semaphore(current_max_concurrent)` được rebuild khi `ideal.max_concurrent` đổi (Settings write-through gọi `job_manager.update_max_concurrent(new_value)`); job đang `running` không bị ảnh hưởng khi limit giảm (chỉ chặn job mới nhận slot).

### `core/proxy_pool.py` — ProxyPool

```python
# core/proxy_pool.py
@dataclass
class ProxyLease:
    proxy_id: str
    materialized_url: str          # placeholder {SID} đã thay bằng session id cụ thể
    leased_at: float


class ProxyPool:
    """R9. Lease-based, round_robin | least_used. Direct_Mode khi proxy.list rỗng."""

    def __init__(self, settings: SettingsStore) -> None: ...

    def apply_settings(self, snapshot: dict) -> None:
        """Đọc proxy.list, proxy.rotation_mode, proxy.max_leases_per_proxy, proxy.dead_threshold."""

    async def acquire(self, job_id: str) -> ProxyLease | None:
        """None = Direct_Mode hợp lệ (R9.2). Raise ProxyExhaustedError nếu list không rỗng
        nhưng không còn proxy khả dụng (R9.4) — Job_Manager bắt lỗi này và Fail_Fast job."""

    def release(self, lease: ProxyLease | None) -> None:
        """R9.5. No-op nếu lease None (Direct_Mode)."""

    def mark_dead(self, proxy_id: str) -> None:
        """R9.6: gọi khi ghi nhận lỗi kết nối liên tiếp đạt proxy.dead_threshold."""

    def mark_alive(self, proxy_id: str) -> None:
        """Thủ công qua Frontend_App."""

    def _materialize(self, template: str) -> str:
        """R9.7: thay {SID} bằng session id ngẫu nhiên/uuid cho lease này."""
```

`proxy_format.py` chỉ chứa hàm thuần `materialize_template(template: str, sid: str) -> str` (không phụ thuộc state), dễ test độc lập bằng property test.

### `core/settings_store.py` — SettingsRepository

Tương tự pattern đã dùng ở `unified-settings-store` của `gpt_signup_hybrid` (whitelist + type constraint), nhưng viết mới cho SQLite riêng của tool, và namespace whitelist bị chặn theo Payment_Module_Boundary (Requirement 13.6): chỉ `core/` được đăng ký key `proxy.*`, `session_cache.*`, `web.*`; `payments/ideal/__init__.py` đăng ký thêm key `ideal.*` vào cùng registry qua API `settings_store.register_namespace("ideal", {...type constraints...})` — `core/settings_store.py` không hardcode danh sách key `ideal.*`.

```python
# core/settings_store.py
class SettingsRepository:
    def __init__(self, engine: DbEngine) -> None: ...

    def register_namespace(self, namespace: str, key_constraints: dict[str, TypeConstraint]) -> None:
        """Gọi bởi core (proxy/session_cache/web) và bởi payments/ideal/__init__.py khi import.
        Raise nếu namespace đã đăng ký (tránh 2 module tranh nhau 1 namespace)."""

    def get(self, key: str) -> Any | None: ...
    def set(self, key: str, value: Any) -> None:
        """Validate whitelist + type constraint (R11.3, R11.4) trước khi ghi. Raise SettingsValidationError."""
    def bulk_get(self, keys: list[str]) -> dict[str, Any]: ...
    def bulk_set(self, items: dict[str, Any]) -> None: ...
    def list(self, prefix: str | None = None) -> dict[str, Any]: ...
```

`TypeConstraint` là dataclass thuần (`type: Literal["int","number","bool","string","list_str","list_object"]`, `min`, `max`, `enum`, `item_schema`) — dùng để validate generic, không cần biết ý nghĩa nghiệp vụ của key.

### `core/session_cache.py` — AccountSessionCache

```python
# core/session_cache.py
class AccountSessionCache:
    """R10. Generic theo account_key (string, do payment module tự định nghĩa cách sinh —
    ví dụ IdealFlowHandler dùng sha256(email) làm account_key, KHÔNG dùng email plain-text)."""

    def __init__(self, settings: SettingsStore, cache_dir: Path) -> None: ...

    def apply_settings(self, snapshot: dict) -> None:
        """session_cache.enabled, session_cache.ttl_hours."""

    def get(self, account_key: str) -> CachedSession | None:
        """None nếu disabled, không tồn tại, hoặc đã hết TTL (R10.3)."""

    def save(self, account_key: str, payload: dict) -> None:
        """Ghi file cache_dir/{account_key}.json. Lỗi I/O → log warning, KHÔNG raise (R10.7)."""

    def clear(self, account_key: str) -> None:
        """Idempotent — không lỗi nếu không tồn tại (R10.8)."""

    def clear_all(self) -> None:
        """R10.9."""
```

`CachedSession` chỉ lưu payload generic (`dict`) — `payments/ideal/chatgpt_client.py` tự định nghĩa nội dung (cookie, access_token) và tự gọi revalidate (`GET /api/auth/session`) trước khi coi cache hợp lệ theo Requirement 10.4 — logic revalidate cụ thể HTTP nằm ở `payments/ideal/`, không ở `core/` (giữ boundary: `core/` chỉ biết TTL + lưu/đọc file, không biết cách revalidate của từng payment method).

### `payments/ideal/flow.py` — IdealFlowHandler

```python
# payments/ideal/flow.py
class IdealFlowHandler:
    """Implements core.payment_flow.PaymentFlowHandler. Toàn bộ orchestration R1-R7."""

    def __init__(
        self,
        settings: SettingsStore,
        session_cache: AccountSessionCache,
        logger_factory: Callable[[str], JobLogger],
    ) -> None: ...

    def parse_account_line(self, line: str) -> ParsedAccount | AccountLineError:
        """email|password|totp_secret HOẶC email|access_token (R1.1). totp_secret có thể rỗng."""

    async def run(self, job: Job, proxy_lease: ProxyLease | None) -> JobResult:
        """
        1. resolve_session(job.account_line)         -> SessionBundle   (R1.1-1.4, R10)
        2. chatgpt_client.create_checkout(...)         -> CheckoutSession (R1.5-1.9)
        3. stripe_client.init(...)                     -> StripePaymentPageInit (R2.1-2.2)
        4. stripe_client.elements_sessions(...)         -> StripeElementsSession (R2.3-2.6)
        5. profile_generator.generate(email)            -> BillingAddress (R3.1)
        6. stripe_client.confirm(...)                   -> ConfirmResult (R3.2-3.6)
        7. chatgpt_client.approve(...)                   -> ApproveResult (R4.1-4.2)
        8. stripe_client.refresh_poll(...)               -> redirect_to_url (R4.3-4.6)
        9. stripe_client.follow_redirect(...)             -> (encoded_tx_url, sig) (R4.7-4.9)
        10. transaction_client.initiate(...)               -> IdealTransactionInitiate (R5)
        11. issuer_selector.select(...)                     -> IssuerBank (R6)
        12. qr_renderer.render_png(...)                      -> qr_path (R7)
        Mỗi bước: kiểm tra cancellation_token trước khi gọi; bắt IdealFlowError subclass
        tương ứng bước đó -> trả JobResult(status=ERROR, error_code=..., error_message=redacted)
        """
```

### `payments/ideal/chatgpt_client.py` — ChatgptClient

```python
class ChatgptClient:
    def __init__(self, http_client: httpx.AsyncClient, logger: JobLogger) -> None: ...

    async def login(self, email: str, password: str, totp_secret: str | None) -> SessionBundle:
        """R1.3, R1.4. Raise LoginError(reason=invalid_credential|mfa_required|account_locked|network_error)."""

    async def revalidate(self, session: SessionBundle) -> bool:
        """GET /api/auth/session — R10.4."""

    async def create_checkout(self, session: SessionBundle) -> CheckoutSession:
        """POST backend-api/payments/checkout, billing NL/EUR (R1.5-1.9)."""

    async def approve(self, checkout_session_id: str, processor_entity: str) -> ApproveResult:
        """R4.1-4.2. Gọi đúng 1 lần, KHÔNG tự retry."""
```

### `payments/ideal/stripe_client.py` — StripeClient

```python
class StripeClient:
    def __init__(self, http_client: httpx.AsyncClient, settings: SettingsStore, logger: JobLogger) -> None: ...

    async def init(self, checkout_session_id: str, publishable_key: str) -> StripePaymentPageInit:
        """R2.1-2.2, retry theo ideal.stripe_max_retry_attempts / backoff (R2.6)."""

    async def elements_sessions(self, session_id_ctx: str) -> StripeElementsSession:
        """R2.3-2.6."""

    async def confirm(self, checkout_session_id: str, billing: BillingAddress) -> ConfirmResult:
        """R3.2-3.6. Tính js_checksum/rv_timestamp nội bộ, passive_captcha_token rỗng mặc định."""

    async def refresh_poll(self, checkout_session_id: str) -> str:
        """R4.3-4.6. Trả redirect_to_url hoặc raise RefreshPollExhaustedError."""

    async def follow_redirect(self, redirect_to_url: str) -> tuple[str, str]:
        """R4.7-4.9. Tự đọc 302 + Location, KHÔNG dùng client tự follow redirect (follow_redirects=False)
        để kiểm soát chính xác từng hop và validate status/Location (R4.8)."""
```

### `payments/ideal/transaction_client.py`, `issuer_selector.py`, `qr_renderer.py`

```python
class TransactionClient:
    async def initiate(self, encoded_tx_url: str, sig: str, device_profile: DeviceProfile) -> IdealTransactionInitiate:
        """R5.1, R5.4-5.8. Validate view == INITIAL_VIEW, supportedIssuers non-empty."""


class IssuerSelector:
    def select(self, issuers: list[IssuerBank], default_issuer_id: str) -> IssuerBank:
        """R6.2-6.3. Raise IssuerNotAvailableError kèm danh sách id khả dụng nếu không khớp."""


class QrRenderer:
    def render_png(self, deeplink: str, job_id: str, output_dir: Path) -> Path:
        """R7.1-7.2, R7.6. Dùng thư viện qrcode, ảnh thuần không overlay, tên file theo job_id."""
```

### `payments/ideal/device_profile.py`

```python
class DeviceProfileAllocator:
    def __init__(self, settings: SettingsStore) -> None: ...

    def validate_profile(self, profile: dict) -> None:
        """R5.2: language/timeZone phải khớp nl-NL/Europe/Amsterdam — chạy khi user lưu
        ideal.device_profiles qua Settings API, KHÔNG chạy lại mỗi lần pick."""

    def pick_for_job(self, job_id: str) -> DeviceProfile:
        """R5.3: luân phiên/ngẫu nhiên giữa các job, cố định cho vòng đời của 1 job (job gọi 1 lần, cache trong scope IdealFlowHandler.run)."""
```

### API layer (`api/`)

| Route | Method | Mô tả | Requirement |
|---|---|---|---|
| `/api/jobs` | POST | Nhận textarea nhiều dòng account, trả `{created_job_ids, skipped: [{line, reason}]}` | 8.1, 8.2 |
| `/api/jobs` | GET | Danh sách job (compact fields) | 12.3 |
| `/api/jobs/{job_id}` | GET | Chi tiết 1 job (log đầy đủ) | 12.3 |
| `/api/jobs/{job_id}` | DELETE | Stop job (pending hoặc running) | 8.6 |
| `/api/jobs/{job_id}/qr.png` | GET | Trả binary PNG; 404/409 rõ ràng nếu job chưa `qr_ready` | 7.4, 7.5 |
| `/api/settings` | GET | `?prefix=` optional | 11 |
| `/api/settings/{key}` | PUT | Ghi 1 key, validate whitelist+type | 11.3, 11.4 |
| `/api/settings/bulk` | POST | Ghi nhiều key 1 transaction | 11.2 |
| `/api/session-cache/{account_key}` | DELETE | Idempotent clear 1 account | 10.8 |
| `/api/session-cache` | DELETE | Clear all | 10.9 |
| `/api/events/stream` | GET | SSE stream `job_status`, `job_log` events | 8.8, 12.5 |

Toàn bộ route (trừ health-check nếu có) đi qua `deps.require_auth_token` — đọc header `X-Auth-Token`, so khớp `web.auth_token` (Requirement 14.7).

### Frontend component tree

```
App.vue
├── JobInputPanel.vue        (textarea nhiều dòng, nút "Tạo job", hiển thị skipped lines)
├── JobList.vue               (compact list, click → mở JobDetailPanel)
│    └── JobListItem.vue      (masked account, Job_Status badge, updated_at)
├── JobDetailPanel.vue        (có thể mở nhiều panel đồng thời — R12.3)
│    ├── log viewer (scroll riêng)
│    └── QR <img :src="/api/jobs/{id}/qr.png">  (min 240×240 trên mobile — R12.6)
└── SettingsAccordion.vue     (collapsible, mặc định thu gọn — R12.2)
     ├── IssuerSelect.vue      (dropdown mã→tên thân thiện, bảng ánh xạ tĩnh — R6.8, R6.9)
     └── ProxyListEditor.vue
```

State: `useJobsStore` (Pinia) giữ `Map<job_id, JobViewModel>`, cập nhật qua `useSse` khi nhận event `job_status`/`job_log`; `useSettingsStore` giữ cache Settings hiện tại, gọi PUT/POST khi user chỉnh và rollback UI nếu API trả lỗi (Requirement 12.7 — "giữ nguyên giá trị hiển thị trước đó" nghĩa là store chỉ commit optimistic update SAU khi API xác nhận thành công, không revert phức tạp).

Responsive: breakpoint CSS `@media (min-width: 1024px)` cho layout nhiều cột (JobList | JobDetailPanel side-by-side), `@media (max-width: 767px)` xếp dọc, input/button `min-height: 44px; min-width: 44px` toàn cục (Requirement 12.9).

## Data Models

### SQLite schema (Settings Store)

```sql
CREATE TABLE IF NOT EXISTS settings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    value TEXT,                       -- JSON-encoded
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_settings_key ON settings(key);
```

Không có bảng job/audit trong SQLite theo yêu cầu hiện tại của requirements (IdealJob là in-memory + log file theo `job_id`, không có Requirement nào yêu cầu persist job qua restart) — nếu tương lai cần audit trail bền vững, đây là điểm mở rộng (thêm bảng `jobs`/`audit_log`), KHÔNG thuộc scope 14 requirements hiện tại.

### Whitelist key đầy đủ (Requirement 11.7)

| Key | Type | Range/Default | Namespace owner |
|---|---|---|---|
| `ideal.default_issuer` | string | thuộc `ideal.known_issuers` | payments/ideal |
| `ideal.known_issuers` | list-of-string | ≥ 11 mã khởi tạo | payments/ideal |
| `ideal.max_concurrent` | int | [1,50], default 5 | payments/ideal |
| `ideal.refresh_poll_max_attempts` | int | ≥ 1 | payments/ideal |
| `ideal.refresh_poll_delay_seconds` | number | > 0 | payments/ideal |
| `ideal.stripe_request_timeout_seconds` | number | > 0, default 30 | payments/ideal |
| `ideal.stripe_max_retry_attempts` | int | ≥ 1, default 3 | payments/ideal |
| `ideal.stripe_retry_backoff_seconds` | number | > 0, default 0.5 | payments/ideal |
| `ideal.device_profiles` | list-of-object | mỗi object khớp DeviceProfile, locale NL | payments/ideal |
| `proxy.list` | list-of-string | có thể rỗng | core |
| `proxy.rotation_mode` | string enum | `round_robin` \| `least_used` | core |
| `proxy.max_leases_per_proxy` | int | ≥ 1, default 1 | core |
| `proxy.dead_threshold` | int | ≥ 1, default 3 | core |
| `session_cache.enabled` | bool | default true | core |
| `session_cache.ttl_hours` | int | [1,720], default 24 | core |
| `web.auth_token` | string | non-empty | core |

Ghi chú: `ideal.max_concurrent` đặt namespace `ideal.*` theo đúng dot-prefix nhưng về ý nghĩa vận hành là "concurrency của Job_Manager cho payment method iDEAL" — vì hệ thống hiện chỉ có 1 payment method, key này được đăng ký bởi `payments/ideal/__init__.py` (đúng Payment_Module_Boundary 13.6) nhưng Job_Manager đọc giá trị này qua callback generic `handler.get_max_concurrent_key() -> str` thay vì hardcode tên key — giữ `core/` không biết chuỗi `"ideal.max_concurrent"` cụ thể.

### Domain models (`payments/ideal/models.py`)

```python
@dataclass(frozen=True)
class ParsedAccount:
    email: str
    password: str | None
    totp_secret: str | None
    access_token: str | None

@dataclass(frozen=True)
class SessionBundle:
    cookies: dict[str, str]
    access_token: str
    email: str

@dataclass(frozen=True)
class CheckoutSession:
    checkout_session_id: str
    publishable_key: str
    processor_entity: str
    client_secret: str
    status: str
    payment_status: str
    requires_manual_approval: bool

@dataclass(frozen=True)
class StripePaymentPageInit:
    init_checksum: str
    config_id: str

@dataclass(frozen=True)
class StripeElementsSession:
    session_id: str

@dataclass(frozen=True)
class BillingAddress:
    name: str
    email: str
    address_country: str
    address_line1: str
    address_line2: str | None
    address_city: str
    address_postal_code: str
    address_state: str | None

@dataclass(frozen=True)
class DeviceProfile:
    language: str
    time_zone: str
    screen_width: int
    screen_height: int
    screen_available_width: int
    screen_available_height: int
    color_depth: int

@dataclass(frozen=True)
class IssuerBank:
    id: str
    deeplink_type: str
    deeplink: str
    availability_status: str

@dataclass(frozen=True)
class IdealTransactionInitiate:
    view: str
    amount: str
    creditor_name: str
    supported_issuers: list[IssuerBank]
```

### JobViewModel (Frontend, TypeScript)

```typescript
interface JobViewModel {
  jobId: string;
  maskedAccount: string;       // ví dụ "j***@example.com"
  status: "pending" | "running" | "qr_ready" | "error" | "stopped";
  updatedAt: string;            // ISO timestamp
  logs: LogEntry[];             // chỉ tải đầy đủ khi mở JobDetailPanel
  errorCode?: string;
  errorMessage?: string;
}

interface LogEntry {
  ts: string;
  level: "info" | "warning" | "error";
  message: string;               // đã redact phía backend
}
```

## Correctness Properties

*A property là 1 đặc điểm/hành vi phải luôn đúng trên mọi lần thực thi hợp lệ của hệ thống — nói cách khác, một khẳng định hình thức về việc hệ thống PHẢI làm gì. Property là cầu nối giữa spec dạng ngôn ngữ tự nhiên (EARS) và các đảm bảo đúng đắn có thể kiểm chứng bằng máy (property-based testing).*

Sau khi phân tích prework toàn bộ 14 Requirement, các property "field bắt buộc thiếu → Fail_Fast", "redaction", "TTL cache round-trip", "Settings whitelist/type", "approve at-most-once" đã được hợp nhất giữa nhiều acceptance criteria trùng ý nghĩa để tránh dư thừa (chi tiết lý do gộp nằm ở phần Property Reflection trong prework).

### Property 1: Parse account line nhận diện đúng 2 định dạng
*Với mọi* dòng input hợp lệ theo định dạng `email|password|totp_secret` (totp_secret có thể rỗng) hoặc `email|access_token`, `parse_account_line` luôn trả về `ParsedAccount` với đúng loại được nhận diện và các field trích xuất khớp chính xác với input gốc (không cắt xén, không đổi thứ tự).
**Validates: Requirements 1.1**

### Property 2: Phân loại nguyên nhân đăng nhập thất bại
*Với mọi* response lỗi đăng nhập giả lập thuộc 1 trong 4 nhóm nguyên nhân (`invalid_credential`, `mfa_required`, `account_locked`, `network_error`), hàm phân loại luôn trả về đúng nhóm tương ứng, và job luôn chuyển sang `error` kèm nhóm đó trong log — không có response lỗi nào bị phân loại sai nhóm hoặc bị bỏ sót.
**Validates: Requirements 1.4**

### Property 3: Response bắt buộc thiếu field → Fail_Fast (tham số hoá theo model)
*Với mọi* response giả lập của 1 trong các bước `checkout` (CheckoutSession), `init` (StripePaymentPageInit), `elements/sessions` (StripeElementsSession), `initiate` (IdealTransactionInitiate) mà thiếu ít nhất 1 field bắt buộc của model tương ứng, Backend_Service luôn áp dụng Fail_Fast_Policy, luôn chuyển IdealJob sang `error`, và log luôn định danh chính xác (đúng) tên field bị thiếu — không có trường hợp thiếu field nào lọt qua mà job vẫn tiếp tục.
**Validates: Requirements 1.7, 2.2, 2.4, 5.6**

### Property 4: processor_entity khác giá trị mong đợi không làm fail flow
*Với mọi* giá trị `processor_entity` non-empty bất kỳ (bao gồm giá trị khác `openai_ie`), flow luôn tiếp tục sang bước `approve` (không chuyển `error` chỉ vì lý do này) và giá trị `processor_entity` được truyền nguyên vẹn (identity) tới request `approve`.
**Validates: Requirements 1.8**

### Property 5: Sensitive_Data_Redaction bao trùm mọi trường nhạy cảm
*Với mọi* chuỗi log/message chứa 1 hoặc nhiều giá trị thuộc nhóm nhạy cảm (`password`, `totp_secret`, cookie, `access_token`, proxy credential, `sig`, `web.auth_token`, token JS-runtime) được chèn ngẫu nhiên vào vị trí bất kỳ, hàm redact luôn trả về chuỗi output KHÔNG còn chứa giá trị thô của bất kỳ trường nhạy cảm nào trong số đó.
**Validates: Requirements 1.9, 3.6, 4.9, 14.8**

### Property 6: Stripe request retry-with-backoff có giới hạn, không retry lỗi validate/4xx
*Với mọi* chuỗi kết quả giả lập cho request `init` hoặc `elements/sessions` (mỗi phần tử là timeout/5xx hoặc thành công hoặc lỗi 4xx), số lần gọi thực tế của hàm retry luôn bằng `min(vị_trí_thành_công_đầu_tiên, ideal.stripe_max_retry_attempts)` khi lỗi thuộc nhóm timeout/5xx, và luôn bằng đúng 1 lần (không retry) khi gặp lỗi 4xx hoặc lỗi validate field — không có trường hợp vượt quá số lần tối đa hoặc retry nhầm lỗi không được phép retry.
**Validates: Requirements 2.6**

### Property 7: IdealProfileGenerator luôn sinh BillingAddress hợp lệ theo locale NL
*Với mọi* email hợp lệ, `IdealProfileGenerator.generate(email)` luôn trả về `BillingAddress` có `address_country == "NL"`, `email` khớp chính xác input, và mọi field bắt buộc còn lại (`name`, `address_line1`, `address_city`, `address_postal_code`) đều non-empty và đúng định dạng NL (postal code dạng 4 số + 2 chữ hoa).
**Validates: Requirements 3.1**

### Property 8: Request confirm luôn chứa đầy đủ BillingAddress + type=ideal
*Với mọi* `BillingAddress` hợp lệ (sinh ngẫu nhiên), request `confirm` được xây dựng luôn chứa `payment_method_data[type]=ideal` và toàn bộ field của `BillingAddress` đó, không thiếu field, không chèn thêm field chọn ngân hàng/VPA nào.
**Validates: Requirements 3.2**

### Property 9: Lỗi validate địa chỉ từ Stripe luôn dẫn tới Fail_Fast kèm đúng field bị từ chối
*Với mọi* response lỗi validate địa chỉ giả lập (chứa 1 field bị Stripe từ chối ngẫu nhiên trong số các field của `BillingAddress`), Backend_Service luôn áp dụng Fail_Fast_Policy, chuyển IdealJob sang `error`, và log luôn định danh chính xác tên field bị từ chối đó.
**Validates: Requirements 3.4**

### Property 10: Response confirm không hợp lệ luôn dẫn tới Fail_Fast
*Với mọi* response `confirm` giả lập là HTTP lỗi HOẶC HTTP thành công nhưng thiếu trạng thái xác nhận hợp lệ, Backend_Service luôn áp dụng Fail_Fast_Policy và chuyển IdealJob sang `error`.
**Validates: Requirements 3.5**

### Property 11: Approve được gọi tối đa 1 lần cho mỗi lượt thử
*Với mọi* response `approve` giả lập (bao gồm cả nhóm thành công `{result:"approved"}` và nhóm lỗi: lỗi kết nối/timeout, HTTP 4xx/5xx, hoặc HTTP 200 nhưng thiếu `result=approved`), số lần request `approve` thực tế được gửi trong 1 lượt thử luôn bằng đúng 1 — không có trường hợp nào (thành công hoặc lỗi) khiến Backend_Service tự động gọi lại `approve`.
**Validates: Requirements 4.1, 4.2**

### Property 12: Refresh poll dừng đúng khi có redirect hoặc hết số lần tối đa
*Với mọi* chuỗi response `refresh` giả lập (redirect_to_url xuất hiện ở lượt thứ k, với k có thể lớn hơn `ideal.refresh_poll_max_attempts` nghĩa là không bao giờ xuất hiện trong giới hạn), số lượt gọi refresh thực tế luôn bằng `min(k, ideal.refresh_poll_max_attempts)`; nếu `k <= ideal.refresh_poll_max_attempts` thì Backend_Service trích xuất đúng `redirect_to_url` và dừng poll ngay, ngược lại luôn chuyển IdealJob sang `error`.
**Validates: Requirements 4.3, 4.4, 4.5, 4.6**

### Property 13: Follow redirect chỉ chấp nhận đúng 302 + Location hợp lệ
*Với mọi* response redirect giả lập (status HTTP ngẫu nhiên, có hoặc không có header `Location`), hàm `follow_redirect` chỉ trả về thành công (trích xuất được `encoded_tx_url`/`sig`) khi status đúng là 302 VÀ có header `Location` hợp lệ; mọi tổ hợp khác đều luôn áp dụng Fail_Fast_Policy và chuyển `error`.
**Validates: Requirements 4.7, 4.8**

### Property 14: `sig` được truyền nguyên vẹn tới bước initiate transaction
*Với mọi* chuỗi `sig` ngẫu nhiên (bao gồm ký tự đặc biệt, độ dài khác nhau), giá trị `sig` được đưa vào request `initiate` của Requirement 5 luôn bằng chính xác (identity, không parse/biến đổi) chuỗi đã trích xuất ở Requirement 4.
**Validates: Requirements 4.9**

### Property 15: DeviceProfile cố định trong vòng đời 1 job
*Với mọi* `job_id` và danh sách `ideal.device_profiles` hợp lệ (≥ 1 phần tử), gọi `pick_for_job(job_id)` nhiều lần liên tiếp cho CÙNG `job_id` luôn trả về CÙNG 1 DeviceProfile; DeviceProfile trả về luôn thuộc danh sách đã cấu hình.
**Validates: Requirements 5.1, 5.3**

### Property 16: Validate DeviceProfile locale NL tại thời điểm lưu
*Với mọi* DeviceProfile ngẫu nhiên, `validate_profile` luôn chấp nhận khi (`language == "nl-NL"` VÀ `time_zone == "Europe/Amsterdam"`), và luôn từ chối (raise lỗi) khi 1 trong 2 field đó khác giá trị locale NL — không có trường hợp locale sai lọt qua hoặc locale đúng bị từ chối.
**Validates: Requirements 5.2**

### Property 17: Transaction initiate response được validate view và issuer đầy đủ
*Với mọi* response `initiate` giả lập, Backend_Service chỉ tiếp tục xử lý `supportedIssuers[]` khi `view == "INITIAL_VIEW"` VÀ danh sách `supportedIssuers[]` non-empty; nếu `view != "INITIAL_VIEW"` HOẶC danh sách rỗng/thiếu, Backend_Service luôn áp dụng Fail_Fast_Policy và chuyển `error`; khi hợp lệ, mỗi phần tử `supportedIssuers[]` luôn được parse thành `IssuerBank` với đầy đủ 4 field (`id`, `deeplinkType`, `deeplink`, `availabilityStatus`) khớp đúng dữ liệu gốc.
**Validates: Requirements 5.4, 5.5, 5.6, 5.7**

### Property 18: IssuerSelector chỉ chọn issuer khớp whitelist và khả dụng
*Với mọi* danh sách `IssuerBank[]` và giá trị `default_issuer_id` ngẫu nhiên, `IssuerSelector.select` trả về đúng `IssuerBank` khi tồn tại 1 phần tử có `id == default_issuer_id` VÀ `availabilityStatus` khả dụng; trong mọi trường hợp khác (không khớp `id`, hoặc khớp nhưng không khả dụng), hàm luôn raise lỗi kèm danh sách đầy đủ và chính xác các `id` có `availabilityStatus` khả dụng trong danh sách đầu vào.
**Validates: Requirements 6.2, 6.3**

### Property 19: Frontend hiển thị tên issuer thân thiện với fallback về mã kỹ thuật
*Với mọi* mã `id` bất kỳ, hàm map hiển thị (`resolveIssuerDisplayName`) luôn trả về tên thân thiện khi `id` có trong bảng ánh xạ tĩnh, và luôn trả về chính `id` đó (không rỗng, không lỗi) khi `id` không có trong bảng ánh xạ.
**Validates: Requirements 6.8, 6.9**

### Property 20: QR PNG round-trip encode/decode bảo toàn nội dung deeplink
*Với mọi* chuỗi `deeplink` hợp lệ (bao gồm chuỗi rất dài gần/vượt giới hạn dung lượng QR), `render_png(deeplink)` rồi decode lại ảnh PNG bằng thư viện đọc QR luôn cho ra đúng chuỗi `deeplink` ban đầu; nếu `deeplink` vượt quá khả năng encode của QR, hàm luôn raise lỗi tường minh (không tạo ảnh sai/rỗng).
**Validates: Requirements 7.1, 7.2, 7.6**

### Property 21: IdealJob chỉ đạt qr_ready khi cả 2 điều kiện ghi file và lưu path đều thành công
*Với mọi* tổ hợp kết quả giả lập của (ghi file PNG thành công/thất bại) × (lưu đường dẫn vào bản ghi Job thành công/thất bại), IdealJob đạt `qr_ready` khi và chỉ khi CẢ HAI đều thành công; bất kỳ tổ hợp còn lại nào đều luôn chuyển `error`, không có trạng thái trung gian không xác định.
**Validates: Requirements 7.3**

### Property 22: API lấy QR chỉ trả ảnh hợp lệ khi job ở đúng trạng thái qr_ready
*Với mọi* `job_id` ở trạng thái bất kỳ thuộc `Job_Status` hoặc không tồn tại, endpoint lấy QR trả về ảnh PNG hợp lệ khi và chỉ khi trạng thái là `qr_ready`; mọi trạng thái khác (`pending`, `running`, `error`, `stopped`) hoặc `job_id` không tồn tại đều luôn trả lỗi rõ ràng (không trả file rỗng hoặc ảnh placeholder ngầm định).
**Validates: Requirements 7.5**

### Property 23: Xử lý batch dòng account bảo toàn tổng số và thứ tự
*Với mọi* danh sách dòng input (0 đến 500 dòng, trộn lẫn dòng hợp lệ/không hợp lệ ngẫu nhiên), tổng (số IdealJob được tạo + số dòng bị bỏ qua) luôn bằng đúng tổng số dòng input; thứ tự `job_id` được tạo (theo thời điểm tạo) luôn khớp đúng thứ tự xuất hiện của các dòng hợp lệ trong input; mọi dòng bị bỏ qua đều có lý do non-empty.
**Validates: Requirements 8.1, 8.2**

### Property 24: Job_Manager giữ đúng bất biến concurrency và tự bổ sung job khi có slot trống
*Với mọi* chuỗi sự kiện ngẫu nhiên (tạo job mới, job running kết thúc) áp dụng lên Job_Manager với `ideal.max_concurrent = M` cố định, tại MỌI thời điểm số IdealJob ở trạng thái `running` luôn `<= M`; và mỗi khi 1 job running kết thúc trong khi còn job `pending`, Job_Manager luôn chuyển đúng 1 job `pending` kế tiếp (theo thứ tự tạo) sang `running` nếu còn slot trống.
**Validates: Requirements 8.4, 8.5**

### Property 25: Stop job luôn chuyển stopped và giải phóng lease nếu có
*Với mọi* IdealJob ở trạng thái `pending` hoặc `running` (có hoặc không có ProxyLease đã cấp), sau khi gọi `stop`, trạng thái luôn là `stopped`, và nếu job đó có ProxyLease đã cấp thì lease đó luôn được release (số lease đang hoạt động của ProxyPool giảm đúng 1, không rò rỉ).
**Validates: Requirements 8.6**

### Property 26: ProxyPool vận hành Direct_Mode hợp lệ khi danh sách rỗng
*Với mọi* số lần gọi `acquire` liên tiếp khi `proxy.list` rỗng, hàm luôn trả về `None` (Direct_Mode) và KHÔNG BAO GIỜ raise lỗi.
**Validates: Requirements 9.2**

### Property 27: ProxyPool tôn trọng giới hạn lease đồng thời trên mỗi proxy
*Với mọi* danh sách proxy non-empty và `proxy.max_leases_per_proxy = L`, tại MỌI thời điểm số ProxyLease đang active của CÙNG 1 proxy luôn `<= L`; với chiến lược `round_robin`, N lượt `acquire` liên tiếp (không release) khi N ≤ tổng slot khả dụng luôn phân bổ theo đúng thứ tự cyclic của danh sách proxy.
**Validates: Requirements 9.3**

### Property 28: ProxyPool áp dụng Fail_Fast ngay khi hết proxy khả dụng
*Với mọi* trạng thái ProxyPool mà `proxy.list` non-empty nhưng mọi proxy đều đã `mark_dead` hoặc đã đạt `proxy.max_leases_per_proxy`, gọi `acquire` luôn raise `ProxyExhaustedError` ngay lập tức (không block/chờ), khác biệt rõ với trường hợp Direct_Mode (Property 26).
**Validates: Requirements 9.4**

### Property 29: Release lease khôi phục đúng trạng thái pool trước khi acquire
*Với mọi* trạng thái ProxyPool hợp lệ, gọi `acquire` rồi `release` ngay lập tức trên lease vừa nhận luôn khôi phục số lease active của proxy đó về đúng giá trị trước khi acquire (round-trip).
**Validates: Requirements 9.5**

### Property 30: mark_dead/mark_alive round-trip loại và khôi phục proxy khỏi vòng xoay
*Với mọi* proxy và số lỗi liên tiếp `N` ngẫu nhiên, proxy chỉ bị `mark_dead` khi `N >= proxy.dead_threshold`; sau khi `mark_dead`, proxy đó không bao giờ được `acquire` trả về cho tới khi `mark_alive` được gọi, sau đó lại khả dụng như bình thường.
**Validates: Requirements 9.6**

### Property 31: Materialize template {SID} không làm đổi phần còn lại của chuỗi
*Với mọi* chuỗi template chứa placeholder `{SID}` ở vị trí bất kỳ, kết quả `materialize_template` luôn KHÔNG còn chứa literal `"{SID}"`, và toàn bộ phần ký tự còn lại của template (trước và sau placeholder) giữ nguyên không đổi so với input.
**Validates: Requirements 9.7**

### Property 32: AccountSessionCache round-trip theo TTL
*Với mọi* `account_key` và payload session hợp lệ, sau khi `save` tại thời điểm T: gọi `get` tại thời điểm T' với `T' - T < session_cache.ttl_hours` luôn trả về đúng payload đã lưu (cache hit); gọi `get` tại thời điểm T' với `T' - T >= session_cache.ttl_hours` luôn trả về `None` (cache miss/hết hạn).
**Validates: Requirements 1.2, 10.2, 10.3, 10.5**

### Property 33: Revalidate thất bại luôn loại bỏ bản ghi cache
*Với mọi* kết quả `revalidate` giả lập (true/false) khi tái sử dụng 1 bản ghi cache còn trong TTL, nếu `revalidate` trả `false` thì bản ghi đó luôn bị loại bỏ (lần `get` kế tiếp trả `None`); nếu trả `true` thì bản ghi vẫn còn hợp lệ.
**Validates: Requirements 10.4**

### Property 34: session_cache.enabled=false khiến cache luôn bị bỏ qua
*Với mọi* `account_key` và payload bất kỳ khi `session_cache.enabled = false`, `get` luôn trả về `None` (bất kể đã từng `save` trước đó hay chưa) và `save` không tạo ra thay đổi trạng thái cache nào có thể quan sát được ở lần `get` kế tiếp khi `enabled` được bật lại mà không có `save` mới.
**Validates: Requirements 10.6**

### Property 35: Lỗi I/O khi ghi cache không bao giờ raise ra ngoài
*Với mọi* lỗi I/O giả lập xảy ra trong quá trình `save`, hàm `save` luôn hoàn thành mà KHÔNG raise exception ra ngoài (job flow tiếp tục bình thường) — lỗi chỉ được ghi log mức warning.
**Validates: Requirements 10.7**

### Property 36: Clear cache 1 account là idempotent
*Với mọi* `account_key` (có hoặc không có bản ghi cache tồn tại), gọi `clear` 2 lần liên tiếp đều không raise lỗi, và sau lần `clear` đầu tiên, `get` cho `account_key` đó luôn trả về `None`.
**Validates: Requirements 10.8**

### Property 37: Clear all xoá toàn bộ bản ghi cache
*Với mọi* tập hợp `account_key` đã từng được `save` trước đó, sau khi gọi `clear_all`, `get` cho MỌI `account_key` trong tập hợp đó đều luôn trả về `None`.
**Validates: Requirements 10.9**

### Property 38: Settings Store validate đúng theo whitelist + type constraint cho toàn bộ key (Requirement 11.7)
*Với mọi* key thuộc whitelist (Requirement 11.7) và giá trị ngẫu nhiên: `set(key, value)` luôn thành công và `get(key)` trả về đúng `value` khi `value` khớp type/range đã định nghĩa cho key đó; `set(key, value)` luôn raise lỗi validate (chứa tên key, kiểu/phạm vi mong đợi, giá trị bị từ chối) và giá trị hiện có trong store luôn giữ nguyên KHÔNG đổi khi `value` không khớp type/range.
**Validates: Requirements 2.5, 6.5, 6.6, 8.3, 8.9, 9.1, 10.1, 11.3**

### Property 39: Settings Store từ chối key ngoài whitelist
*Với mọi* chuỗi `key` bất kỳ KHÔNG thuộc whitelist (Requirement 11.7), cả `get(key)` và `set(key, value)` đều luôn raise lỗi "key không hợp lệ", và KHÔNG có key mới nào được tạo ra ngoài whitelist sau lệnh gọi đó.
**Validates: Requirements 11.4**

### Property 40: Settings Store persistence round-trip qua restart
*Với mọi* tập hợp cặp (key, value) hợp lệ thuộc whitelist, sau khi `set` toàn bộ rồi đóng và mở lại `SettingsRepository` trên CÙNG file SQLite (mô phỏng restart), `get` mỗi key luôn trả về đúng giá trị đã ghi lần cuối trước khi restart.
**Validates: Requirements 11.6**

### Property 41: Job mới không bị ảnh hưởng retroactive bởi thay đổi Settings sau khi đã tạo
*Với mọi* thay đổi giá trị `key` xảy ra SAU thời điểm 1 IdealJob được tạo (snapshot đã chụp), snapshot cấu hình gắn với Job đó luôn giữ nguyên giá trị cũ (không đổi theo giá trị mới), trong khi Job được tạo SAU thời điểm thay đổi luôn nhận đúng giá trị mới.
**Validates: Requirements 11.2**

### Property 42: Chính sách bảo mật khởi động theo bind host và auth token
*Với mọi* tổ hợp `(bind_host, web.auth_token)` ngẫu nhiên: nếu `bind_host` không phải loopback (`127.0.0.1`/`localhost`) VÀ `web.auth_token` rỗng/thiếu, hàm kiểm tra khởi động luôn từ chối start (raise lỗi fail-fast); nếu `bind_host` là loopback VÀ token rỗng, hàm luôn cho phép start nhưng luôn kèm cờ/log cảnh báo; nếu token non-empty, hàm luôn cho phép start bất kể `bind_host`.
**Validates: Requirements 14.5, 14.6**

### Property 43: Auth middleware chỉ cho qua khi header khớp chính xác web.auth_token
*Với mọi* giá trị `web.auth_token` cố định T và header xác thực ngẫu nhiên (bao gồm rỗng, sai, đúng), middleware chỉ gọi tới handler nghiệp vụ khi header bằng chính xác T; mọi giá trị header khác T đều luôn bị từ chối trước khi handler nghiệp vụ được gọi.
**Validates: Requirements 14.7**

## Error Handling

### Exception hierarchy

Toàn bộ lỗi trong `payments/ideal/` kế thừa từ 1 base chung để đảm bảo mọi lỗi mang `error_code` xác định (Fail_Fast_Policy — Requirement 14.1-14.4: không catch-all silent, không giá trị mặc định che lỗi):

```python
# payments/ideal/errors.py
class IdealFlowError(Exception):
    """Base cho mọi lỗi trong luồng iDEAL. LUÔN mang error_code non-empty."""
    def __init__(self, error_code: str, message: str, *, step: str) -> None:
        self.error_code = error_code
        self.step = step            # ví dụ "login", "checkout", "stripe_init", "confirm", "approve", ...
        super().__init__(message)


class LoginError(IdealFlowError):
    """R1.4. error_code ∈ {invalid_credential, mfa_required, account_locked, network_error}."""


class RequiredFieldMissingError(IdealFlowError):
    """R1.7, R2.2, R2.4, R5.6. Mang thêm `missing_fields: list[str]`."""
    def __init__(self, model_name: str, missing_fields: list[str], *, step: str) -> None:
        self.missing_fields = missing_fields
        super().__init__("required_field_missing", f"{model_name} thiếu field: {missing_fields}", step=step)


class StripeRetryExhaustedError(IdealFlowError):
    """R2.6: hết ideal.stripe_max_retry_attempts vẫn lỗi mạng/5xx."""


class AddressValidationRejectedError(IdealFlowError):
    """R3.4. Mang `rejected_field: str`."""


class ConfirmInvalidResponseError(IdealFlowError):
    """R3.5."""


class ApproveFailedError(IdealFlowError):
    """R4.2. KHÔNG có cơ chế retry gắn kèm — caller (IdealFlowHandler) KHÔNG BAO GIỜ gọi lại approve
    sau khi bắt exception này."""


class RefreshPollExhaustedError(IdealFlowError):
    """R4.6: hết ideal.refresh_poll_max_attempts vẫn không thấy redirect_to_url."""


class RedirectValidationError(IdealFlowError):
    """R4.8: status khác 302 hoặc thiếu Location."""


class InvalidTransactionViewError(IdealFlowError):
    """R5.5: view khác INITIAL_VIEW. Mang `actual_view: str`."""


class NoIssuerAvailableError(IdealFlowError):
    """R5.6, R6.3. Mang `available_issuer_ids: list[str]` (rỗng cho R5.6, non-empty liệt kê cho R6.3)."""


class QrRenderError(IdealFlowError):
    """R7.6: lỗi encode/I/O khi vẽ QR."""


class ProxyExhaustedError(Exception):
    """core/proxy_pool.py — R9.4. KHÔNG kế thừa IdealFlowError vì thuộc core, dùng chung mọi payment method."""


class SettingsValidationError(Exception):
    """core/settings_store.py — R11.3, R11.4. Mang key, expected_type_or_range, rejected_value."""
```

`IdealFlowHandler.run()` bắt MỌI subclass `IdealFlowError` (KHÔNG bắt `Exception` trần) tại boundary duy nhất ở cuối method, map sang `JobResult(status=ERROR, error_code=e.error_code, error_message=redact(str(e)))`. Exception không thuộc `IdealFlowError` (bug thực sự, không phải lỗi domain đã lường trước) được để propagate lên `Job_Manager`, nơi nó bị log mức `critical` kèm traceback đầy đủ (KHÔNG redact traceback nội bộ dev — chỉ redact log realtime phát ra Frontend) và job chuyển `error` với `error_code="internal_error"`.

### Fail_Fast_Policy — quy tắc áp dụng xuyên suốt

| Loại lỗi | Hành vi | Requirement |
|---|---|---|
| Response thiếu field bắt buộc | Raise `RequiredFieldMissingError` ngay, KHÔNG retry, KHÔNG suy diễn giá trị mặc định | 1.7, 2.2, 2.4, 5.6, 14.4 |
| HTTP 4xx / lỗi validate | Raise ngay, KHÔNG retry | 2.6, 3.4 |
| HTTP 5xx / timeout (chỉ `init`, `elements/sessions`) | Retry tuyến tính có giới hạn (`ideal.stripe_max_retry_attempts`), hết giới hạn mới raise | 2.6 |
| `approve` lỗi ở bất kỳ dạng nào | Raise ngay, KHÔNG BAO GIỜ tự gọi lại `approve` | 4.2 |
| Refresh poll không thấy redirect | Retry có giới hạn (`ideal.refresh_poll_max_attempts`), hết giới hạn mới raise | 4.5, 4.6 |
| Redirect không đúng 302/thiếu Location | Raise ngay | 4.8 |
| `view != INITIAL_VIEW` hoặc issuer rỗng | Raise ngay | 5.5, 5.6 |
| Issuer không khớp whitelist/không khả dụng | Raise ngay kèm danh sách khả dụng | 6.3 |
| Lỗi vẽ QR (encode/I/O) | Raise ngay | 7.6 |
| Lỗi I/O ghi AccountSessionCache | KHÔNG raise — chỉ log warning, job tiếp tục | 10.7 (ngoại lệ DUY NHẤT của Fail_Fast_Policy) |
| Proxy hết khả dụng | Raise `ProxyExhaustedError` ngay, KHÔNG chờ | 9.4 |
| Settings ghi sai type/range/key lạ | Raise `SettingsValidationError`, giữ giá trị cũ | 11.3, 11.4 |
| Thiếu `web.auth_token` khi bind non-loopback | Raise ngay tại startup, từ chối chạy | 14.6 |

### Sensitive_Data_Redaction — implement

`core/redaction.py` cung cấp 1 hàm thuần duy nhất, dùng ở MỌI điểm ghi log/SSE trong toàn hệ thống (không có điểm log nào bypass hàm này):

```python
# core/redaction.py
_SENSITIVE_FIELD_NAMES = frozenset([
    "password", "totp_secret", "cookie", "access_token",
    "proxy_credential", "sig", "web.auth_token",
    "js_checksum", "rv_timestamp", "passive_captcha_token",
])

def redact_dict(payload: dict) -> dict:
    """Trả bản copy: mọi key khớp _SENSITIVE_FIELD_NAMES (case-insensitive) → value = '***REDACTED***'."""

def redact_message(message: str, known_secrets: list[str]) -> str:
    """Thay literal occurrence của mọi giá trị trong known_secrets (nếu non-empty) bằng '***REDACTED***'.
    Dùng khi secret đã biết giá trị cụ thể tại thời điểm log (ví dụ log tại chỗ có biến password)."""
```

`JobLogger` (dùng bởi mọi client trong `payments/ideal/`) bắt buộc gọi `redact_dict`/`redact_message` trước khi `emit()` — được enforce bằng code review + unit test kiểm `JobLogger.emit` luôn redact (không phải qua discipline của caller).

## Testing Strategy

### Nguyên tắc chung

- **Unit test**: ví dụ cụ thể, edge case, tích hợp giữa 2 component liền kề (dùng mock cho HTTP client).
- **Property test**: 43 property ở trên, mỗi property implement bằng ĐÚNG 1 test, chạy tối thiểu 100 iteration ngẫu nhiên (thư viện `hypothesis` cho Python, `fast-check` cho phần TypeScript ở Property 19).
- **Integration test**: mock toàn bộ server bên ngoài (chatgpt.com/api.stripe.com/pay.ideal.nl) bằng `respx` (mock cho `httpx`) hoặc 1 FastAPI app giả lập chạy local, chạy end-to-end 1 lượt flow IdealFlowHandler.run() với 1-3 kịch bản cố định.
- **Smoke test**: startup app thật (SQLite file tạm), assert app khởi động thành công/thất bại đúng theo Property 42 với 2-3 tổ hợp cấu hình cụ thể.

### Property test — công cụ và tag format

- Python: `hypothesis` (`@given(...)`, `settings(max_examples=100)`).
- TypeScript (Property 19 — Frontend): `fast-check` chạy trong `vitest`.
- Mỗi test tag bằng comment ngay trên hàm test:
  `# Feature: ideal-qr-tool, Property {number}: {property_text rút gọn}`

Ví dụ:

```python
# Feature: ideal-qr-tool, Property 31: Materialize template {SID} không làm đổi phần còn lại của chuỗi
@given(prefix=st.text(), suffix=st.text(), sid=st.uuids().map(str))
@settings(max_examples=100)
def test_materialize_template_preserves_surrounding_text(prefix, suffix, sid):
    template = f"{prefix}{{SID}}{suffix}"
    result = materialize_template(template, sid)
    assert "{SID}" not in result
    assert result == f"{prefix}{sid}{suffix}"
```

### Ánh xạ Property → Module cần test

| Property | Module | Kỹ thuật generator chính |
|---|---|---|
| 1 | `payments/ideal/flow.py::parse_account_line` | string composition từ email/password/totp hợp lệ |
| 2 | `payments/ideal/chatgpt_client.py::classify_login_error` | response dict theo 4 nhóm |
| 3 | `payments/ideal/models.py` (parse mỗi model) | dict ngẫu nhiên + xoá ngẫu nhiên 1 field bắt buộc |
| 4 | `payments/ideal/chatgpt_client.py` | string non-empty ngẫu nhiên cho processor_entity |
| 5 | `core/redaction.py` | string ngẫu nhiên chèn secret ngẫu nhiên |
| 6 | `payments/ideal/stripe_client.py::_bounded_retry` | chuỗi kết quả giả lập (list[Literal["timeout","5xx","4xx","ok"]]) |
| 7 | `payments/ideal/profile_generator.py` | email hợp lệ (RFC 5322 subset) |
| 8 | `payments/ideal/stripe_client.py::_build_confirm_request` | BillingAddress ngẫu nhiên |
| 9 | `payments/ideal/stripe_client.py::confirm` | response lỗi + field ngẫu nhiên |
| 10 | `payments/ideal/stripe_client.py::confirm` | response HTTP/payload ngẫu nhiên |
| 11 | `payments/ideal/chatgpt_client.py::approve` | response ngẫu nhiên (thành công/lỗi) + đếm call count qua mock |
| 12 | `payments/ideal/stripe_client.py::refresh_poll` | chuỗi response độ dài k ngẫu nhiên |
| 13 | `payments/ideal/stripe_client.py::follow_redirect` | (status, has_location) ngẫu nhiên |
| 14 | `payments/ideal/transaction_client.py::initiate` | chuỗi sig ngẫu nhiên (bao gồm ký tự đặc biệt) |
| 15 | `payments/ideal/device_profile.py::pick_for_job` | job_id + danh sách profile ngẫu nhiên |
| 16 | `payments/ideal/device_profile.py::validate_profile` | DeviceProfile ngẫu nhiên (locale đúng/sai) |
| 17 | `payments/ideal/transaction_client.py` | response initiate ngẫu nhiên (view + issuers) |
| 18 | `payments/ideal/issuer_selector.py::select` | list IssuerBank + default_issuer_id ngẫu nhiên |
| 19 | `frontend/src/composables (resolveIssuerDisplayName)` | mã id ngẫu nhiên (có/không trong bảng ánh xạ) |
| 20 | `payments/ideal/qr_renderer.py` | chuỗi deeplink độ dài biến thiên (ngắn → rất dài) |
| 21 | `payments/ideal/flow.py` (đoạn cuối run()) | tổ hợp (ghi file OK/fail) × (lưu path OK/fail) qua mock |
| 22 | `api/routes_jobs.py::get_qr` | job ở trạng thái ngẫu nhiên (bao gồm không tồn tại) |
| 23 | `core/job_manager.py::submit_batch` | danh sách dòng ngẫu nhiên (hợp lệ/không hợp lệ trộn) |
| 24 | `core/job_manager.py` (model-based/stateful test) | chuỗi sự kiện create/finish ngẫu nhiên |
| 25 | `core/job_manager.py::stop` + `core/proxy_pool.py` | job pending/running + lease ngẫu nhiên |
| 26 | `core/proxy_pool.py::acquire` | N lần gọi liên tiếp khi list rỗng |
| 27 | `core/proxy_pool.py::acquire` | danh sách proxy + max_leases_per_proxy ngẫu nhiên |
| 28 | `core/proxy_pool.py::acquire` | trạng thái pool toàn dead/toàn full ngẫu nhiên |
| 29 | `core/proxy_pool.py::acquire`/`release` | trạng thái pool ngẫu nhiên |
| 30 | `core/proxy_pool.py::mark_dead`/`mark_alive` | N lỗi liên tiếp ngẫu nhiên quanh dead_threshold |
| 31 | `core/proxy_format.py::materialize_template` | prefix/suffix/sid ngẫu nhiên |
| 32 | `core/session_cache.py` | account_key + payload + (T, T') ngẫu nhiên quanh ttl_hours |
| 33 | `core/session_cache.py` (revalidate hook) | boolean revalidate ngẫu nhiên |
| 34 | `core/session_cache.py` | account_key + payload ngẫu nhiên khi enabled=false |
| 35 | `core/session_cache.py::save` | lỗi I/O giả lập qua mock filesystem |
| 36 | `core/session_cache.py::clear` | account_key ngẫu nhiên (tồn tại/không) |
| 37 | `core/session_cache.py::clear_all` | tập account_key ngẫu nhiên |
| 38 | `core/settings_store.py` | mọi key thuộc bảng 11.7 × giá trị hợp lệ/không hợp lệ ngẫu nhiên theo constraint |
| 39 | `core/settings_store.py` | chuỗi key ngẫu nhiên không thuộc whitelist |
| 40 | `core/settings_store.py` | set → đóng engine → mở engine mới trên cùng file → get |
| 41 | `core/job_manager.py` + `core/settings_store.py` | thay đổi settings xen giữa 2 lần tạo job |
| 42 | `core/main.py::validate_startup_security` | (bind_host, auth_token) ngẫu nhiên |
| 43 | `core/auth.py::require_auth_token` | header ngẫu nhiên (rỗng/sai/đúng) |

### Unit test / edge case / integration (không PBT)

| Nhóm | Nội dung | Requirement |
|---|---|---|
| Unit | Fail-fast không retry khi Stripe reject do thiếu 3 token JS-runtime | 3.3 |
| Unit | Log entries chứa field bắt buộc (request đang gọi, số lần thử, mã lỗi HTTP) | 2.8, 4.10, 5.9 |
| Unit | Backend_Service KHÔNG gọi `consumers/sessions/lookup` trong 1 lượt flow mock | 2.7 |
| Unit | Backend_Service KHÔNG gọi thêm request nào sau khi job đạt `qr_ready` | 7.7 |
| Unit | Field thời điểm hết hạn = "không xác định" khi HAR chưa xác nhận TTL | 7.8 |
| Unit | Whitelist `ideal.known_issuers` khởi tạo đúng ≥ 11 mã liệt kê ở R6.4 | 6.4 |
| Unit | API `GET /api/jobs/{id}/qr.png` trả `content-type: image/png`, body binary hợp lệ | 7.4 |
| Unit | Ẩn job khỏi UI không xoá log/dữ liệu backend (GET job detail vẫn đầy đủ sau "hide") | 8.7 |
| Unit | Startup đọc toàn bộ config từ SQLite, không đọc file JSON/YAML nào khác | 11.1 |
| Unit | Bảng whitelist 16 key đúng type/range như Requirement 11.7 | 11.7 |
| Integration | SSE phát event trong vòng 2 giây kể từ khi `Job_Status`/log thay đổi (đo latency thực tế, ngưỡng chấp nhận) | 8.8, 12.5 |
| Integration | End-to-end 1 job full flow (login→checkout→stripe→approve→initiate→QR) với mock server 3 domain | toàn bộ R1-R7 |
| Static/architecture check | `core/` không có `import` trỏ tới `payments.ideal.*` (AST scan trong CI) | 9.8, 13.1-13.7 |
| Static/architecture check | Frontend không gọi `localStorage.setItem` cho key runtime config (lint rule) | 11.5 |
| Component/snapshot (UI) | Single_Screen_UI hiển thị đủ 4 khu vực chính; accordion Settings mặc định thu gọn; responsive breakpoint 1024px/768px; kích thước QR ≥ 240×240 mobile; kích thước chạm ≥ 44×44 | 12.1-12.9 |

### Ghi chú rủi ro cần validate khi implement (không chặn thiết kế)

- Requirement 3.3 (3 token JS-runtime Stripe): công thức tính `js_checksum`/`rv_timestamp` CHƯA xác nhận đầy đủ từ HAR — cần capture lại request `confirm` thật khi implement để xác nhận có bắt buộc hay không.
- Lựa chọn `httpx` thay `curl_cffi` (Overview, quyết định #2): nếu quá trình implement phát hiện chatgpt.com/Stripe chặn theo TLS/JA3 fingerprint, cần đổi `StripeClient`/`ChatgptClient` sang `curl_cffi` — interface `PaymentFlowHandler` không bị ảnh hưởng bởi thay đổi này (isolated trong `payments/ideal/`).
- TTL hết hạn giao dịch/QR (Requirement 7.8): giữ "không xác định" cho tới khi xác nhận được từ thực nghiệm, không suy đoán số liệu.

## Debug CLI (`app/cli/`) — Requirement 15

### Mục tiêu

CLI phục vụ debug/test cục bộ: chạy end-to-end flow, thao tác Settings, xoá session cache trực tiếp từ terminal — dùng chung 100% singleton của `core/` + `payments/ideal/` mà `main.py` đã dựng, KHÔNG mở HTTP socket, KHÔNG copy logic. Đây là điểm tích hợp thứ hai (sau `main.py`) giữa entry-point ngoài và stack core/payments — Payment_Module_Boundary (Requirement 13) vẫn được giữ vì CLI đi qua cùng interface `register_ideal_namespace` / `register_ideal_handler` / `JobManager` public API.

### Cấu trúc thư mục

```
backend/app/cli/
  __init__.py               # Không side-effect; giữ trống hoặc export public entry
  __main__.py               # Entry `python -m app.cli` → gọi cli.main()
  main.py                   # `main()` async orchestrator: parse args → dispatch command
  bootstrap.py              # Tái sử dụng logic wiring của app/main.py (DbEngine, Settings...
                            # ...ProxyPool, AccountSessionCache, JobManager, SseBroadcaster,
                            # register_ideal_namespace, register_ideal_handler, apply_settings).
                            # KHÔNG duplicate — tách hàm `bootstrap_services()` shared, gọi từ
                            # cả main.py lifespan và cli.
  commands/
    __init__.py
    run.py                  # sub-command `run <account_line>`
    run_batch.py            # sub-command `run-batch <file>`
    settings_cmd.py         # sub-command `settings get|set|dump`
    session_cache_cmd.py    # sub-command `session-cache clear`
  formatters.py             # text/json formatter cho log stream + kết quả tổng kết
  sse_consumer.py           # Adapter subscribe SseBroadcaster → yield event cho CLI in stdout
```

### Refactor nhỏ trên `main.py` (KHÔNG break interface public)

Trong task 26.1 hiện tại, `main.py` khởi tạo trực tiếp `DbEngine/SettingsRepository/...` bên trong `create_app()` và gọi `register_ideal_namespace`/`apply_settings`/`register_ideal_handler` trong lifespan. Để CLI tái sử dụng KHÔNG copy code, tách phần khởi tạo + register (mà không phụ thuộc FastAPI) sang 1 module dùng chung:

- Tạo `app/bootstrap.py` (module core-level, TÁCH BIỆT khỏi `app/main.py`):
  - `@dataclass BootstrappedServices`: gói `db_engine`, `settings`, `sse`, `proxy_pool`, `session_cache`, `job_manager`, `qr_output_dir`, `bind_host`.
  - `async def bootstrap_services(db_path, bind_host, session_cache_dir, qr_output_dir, *, validate_startup: bool) -> BootstrappedServices`:
    1. Khởi tạo `DbEngine`, `SettingsRepository`, `SseBroadcaster`, `ProxyPool`, `AccountSessionCache`, `JobManager`.
    2. `await engine.init_schema()`.
    3. Gọi `register_ideal_namespace(settings)` (side-effect duy nhất tới `payments/ideal/`).
    4. IF `validate_startup=True` (Backend_Service): gọi `validate_startup_security(bind_host, auth_token)` — Requirement 14.6. IF `validate_startup=False` (CLI local): SKIP — Requirement 15.4 bypass auth cho CLI, đồng thời không áp dụng chính sách bind-non-loopback (CLI không bind).
    5. Hydrate: `proxy_pool.apply_settings(await settings.list("proxy"))`, `session_cache.apply_settings(await settings.list("session_cache"))`.
    6. `register_ideal_handler(job_manager, settings, session_cache, qr_output_dir)`.
    7. Return `BootstrappedServices`.
- `app/main.py` refactor lifespan startup: gọi `bootstrap_services(..., validate_startup=True)` thay cho code thủ công hiện tại, rồi tự thêm bước `deps.configure_services(...)` (đây là bước riêng của tầng HTTP, KHÔNG thuộc bootstrap chung).
- `app/cli/bootstrap.py`: wrapper mỏng gọi `bootstrap_services(..., validate_startup=False)` với path do CLI resolve (env + `--db-path` override).

Việc tách này KHÔNG đổi public interface của `main.py` (route + `create_app()` + module-level `app` giữ nguyên) — chỉ chuyển 6-8 dòng khởi tạo/register sang `app/bootstrap.py`. Không cần re-test toàn bộ, chỉ cần smoke test `create_app()` load được (task 26.2 đã có).

### Command flow — sequence diagram

```mermaid
sequenceDiagram
    autonumber
    participant Term as Terminal (user)
    participant CLI as app.cli.main
    participant Boot as app.bootstrap
    participant JM as JobManager
    participant SSE as SseBroadcaster
    participant IFH as IdealFlowHandler

    Term->>CLI: ideal-qr run "email|pass|totp"
    CLI->>CLI: parse args, chọn command "run"
    CLI->>Boot: bootstrap_services(validate_startup=False)
    Boot->>JM: register_ideal_handler(...)
    Boot-->>CLI: BootstrappedServices
    CLI->>SSE: register_client() → queue
    par log stream
        loop while running
            SSE-->>CLI: event (job_status|job_log)
            CLI->>Term: format_and_print(event) (text/json)
        end
    and job execution
        CLI->>JM: submit_batch("ideal", [account_line])
        JM->>IFH: run(job, proxy_lease)
        IFH-->>JM: JobResult(status=QR_READY, artifact_path=...)
        JM->>SSE: broadcast job_status QR_READY
    end
    CLI->>Term: exit_code=0, print artifact_path
```

### Component interface

```python
# app/cli/bootstrap.py
from app.bootstrap import BootstrappedServices, bootstrap_services

async def bootstrap_cli(db_path_override: str | None) -> BootstrappedServices:
    """Bootstrap giống Backend_Service nhưng validate_startup=False (R15.4).

    `db_path_override`: giá trị của flag `--db-path` (None → dùng env
    `IDEAL_QR_TOOL_DB_PATH` như main.py).
    """
    ...


# app/cli/main.py
async def main(argv: list[str] | None = None) -> int:
    """Entry point async. Trả exit code theo Requirement 15.7."""
    ...


# app/cli/__main__.py — cho phép `python -m app.cli`
import asyncio
import sys
from app.cli.main import main

if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
```

### Formatters (`app/cli/formatters.py`)

```python
class EventFormatter(Protocol):
    def format_event(self, event_type: str, data: dict) -> str: ...
    def format_settings_map(self, settings: dict) -> str: ...
    def format_batch_summary(self, records: list[BatchSummaryRow]) -> str: ...

class TextFormatter:
    """Output human-readable. Log format: `[{iso_ts}] [{job_id}] [{level}] {message}`."""

class JsonFormatter:
    """Output JSONL. Mỗi dòng là 1 JSON object độc lập, ổn định cho pipe parse."""
```

### SSE consumer (`app/cli/sse_consumer.py`)

```python
class CliSseConsumer:
    """Adapter subscribe SseBroadcaster → in event ra stdout theo formatter chọn.

    - `start(job_ids: set[str])`: đăng ký queue với SseBroadcaster, chạy task nền
      đọc queue → filter theo `job_ids` (chỉ in event thuộc job CLI đang chạy,
      không nhiễu bởi job khác nếu chạy parallel với Backend_Service trên cùng
      DB) → format → print(flush=True) để không buffer.
    - `stop()`: hủy đăng ký queue, hủy task đọc.
    """
```

Filter theo `job_ids` quan trọng vì CLI có thể chạy trên DB đang được Backend_Service dùng cùng lúc — nếu không filter, log CLI in cả event của job do Frontend_App tạo → gây nhiễu output test.

### Sub-commands

#### `run <account_line>` — chi tiết

1. Tạo `SimpleCancellationToken` (từ `core.payment_flow`).
2. `job_manager.submit_batch("ideal", [account_line])` → `BatchSubmitResult`.
3. IF `skipped` non-empty (dòng account không hợp lệ): in reason, exit code 1.
4. `job_id = created_job_ids[0]`.
5. Attach SIGINT handler → `job_manager.stop(job_id)` + set token, exit code 130.
6. Start `CliSseConsumer` với `job_ids={job_id}`.
7. Đợi `JobManager` bơm event `job_status=qr_ready|error|stopped` cho job_id (dùng `asyncio.Event` hoặc poll `job_manager.get_job(job_id).status` với interval 100ms — chọn poll đơn giản hơn, không cần signal riêng).
8. Khi job đạt terminal state: dừng consumer, in kết quả cuối (`artifact_path` khi qr_ready hoặc `error_code`/`error_message` khi error).
9. Exit code: 0 nếu qr_ready, 2 nếu error/stopped.

#### `run-batch <path>` — chi tiết

Giống `run` nhưng submit N account, tracking N `job_id`, đợi tất cả đạt terminal state, in bảng tổng kết bằng `TextFormatter.format_batch_summary` hoặc JSON array. Exit code 0 nếu tất cả qr_ready, ngược lại 2.

#### `settings get|set|dump`

- `get`: đọc `settings.get(key)` hoặc `settings.list(prefix)`, format theo mode.
- `set`: parse `value` string:
  - Đọc `TypeConstraint` của key qua `settings.get_constraint(key)` (thêm helper public nhỏ vào `SettingsRepository` — chỉ trả `TypeConstraint` đã đăng ký, không expose internal state).
  - Nếu `type` ∈ {`int`, `number`, `bool`, `string`}: parse bằng literal Python thuần (`int()`/`float()`/parse `true|false`/nguyên chuỗi).
  - Nếu `type` ∈ {`list_str`, `list_object`}: `json.loads(value)`, assert `isinstance(list)`.
  - Gọi `settings.set(key, parsed_value)` → bắt `SettingsValidationError` → in `key`/`reason` → exit code 1.
- `dump`: `settings.list()` → `json.dumps(indent=2)` → stdout.

#### `session-cache clear`

- Nếu `--all`: `session_cache.clear_all()`.
- Nếu `<account_key>`: `session_cache.clear(account_key)` (idempotent, không lỗi kể cả khi key không tồn tại — R10.8).
- Không cho phép cả 2 tham số cùng lúc; argparse `mutually_exclusive_group` xử lý.

### Đăng ký console script

`backend/pyproject.toml` thêm section:

```toml
[project.scripts]
ideal-qr = "app.cli.main:sync_entry"
```

Với `sync_entry`:

```python
# app/cli/main.py
def sync_entry() -> None:
    """Sync wrapper cho `[project.scripts]` — pyproject.toml chỉ nhận sync callable."""
    import asyncio
    import sys
    sys.exit(asyncio.run(main(sys.argv[1:])))
```

### Testing (task riêng, không phải scope task này)

- Unit: test parser argparse cho từng sub-command; test formatter (text/json) với event giả.
- Integration: dùng `respx` mock 3 domain giống task 33.1, chạy `run` với account fake, verify exit code 0 + file QR tồn tại.
- Smoke: `settings set` sai type → exit code 1, `settings set` đúng type → exit code 0.

