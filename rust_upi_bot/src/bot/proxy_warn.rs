//! Throttle in-memory cho thông báo "user đang bị cap slot theo số proxy"
//! (F5). Không persist — restart bot sẽ gửi lại 1 lần cho user đầu tiên bị
//! cap sau restart, hành vi chấp nhận được.
//!
//! Chính sách: mỗi user chỉ nhận CẢNH BÁO này 1 lần / TTL (24h). Trong TTL
//! đó nếu vẫn bị cap thì bot im lặng — user đã biết. Sau TTL nếu vẫn bị cap
//! → cảnh báo lại (rất có thể user vẫn chưa nạp thêm proxy).
//!
//! Singleton process-wide qua [`PROXY_WARN`] — dùng chung với dashboard/
//! preflight card, không cần plumbing qua handler.

use once_cell::sync::Lazy;
use std::collections::HashMap;
use std::sync::Mutex;
use std::time::{Duration, Instant};

/// TTL 24h — 1 user chỉ nhận cảnh báo 1 lần/ngày.
pub const WARN_TTL: Duration = Duration::from_secs(24 * 60 * 60);

/// Singleton cache toàn process. Dùng `std::sync::Mutex` (không phải Tokio)
/// vì mọi thao tác cực nhanh (HashMap lookup), không await gì bên trong lock
/// → không cần async-lock.
pub static PROXY_WARN: Lazy<ProxyWarnCache> = Lazy::new(ProxyWarnCache::new);

pub struct ProxyWarnCache {
    last_notified: Mutex<HashMap<i64, Instant>>,
}

impl ProxyWarnCache {
    fn new() -> Self {
        Self {
            last_notified: Mutex::new(HashMap::new()),
        }
    }

    /// Trả `true` nếu user CHƯA được thông báo trong `WARN_TTL` — đồng thời
    /// đánh dấu đã thông báo (idempotent-safe: 2 caller cùng lúc chỉ 1 true).
    /// Poison recovery: nếu lock bị poisoned (thread crash trong lock cực
    /// hiếm), coi như không notify (fail-safe im lặng).
    pub fn should_notify(&self, user_id: i64) -> bool {
        let mut g = match self.last_notified.lock() {
            Ok(g) => g,
            Err(_) => return false,
        };
        let now = Instant::now();
        match g.get(&user_id) {
            Some(&at) if now.duration_since(at) < WARN_TTL => false,
            _ => {
                g.insert(user_id, now);
                true
            }
        }
    }

    /// Maintenance — dọn entry cũ hơn TTL để tránh leak với hàng nghìn user.
    /// Gọi định kỳ trong background task (main.rs vacuum tick 10 phút).
    #[allow(dead_code)]
    pub fn vacuum(&self) {
        let mut g = match self.last_notified.lock() {
            Ok(g) => g,
            Err(_) => return,
        };
        let now = Instant::now();
        g.retain(|_, at| now.duration_since(*at) < WARN_TTL);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn first_call_notifies_second_within_ttl_does_not() {
        let cache = ProxyWarnCache::new();
        assert!(cache.should_notify(42));
        assert!(!cache.should_notify(42));
        // User khác không bị ảnh hưởng.
        assert!(cache.should_notify(99));
    }
}
