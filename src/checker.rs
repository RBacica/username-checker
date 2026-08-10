use crate::config::{Method, Platform};
use reqwest::blocking::Client;
use reqwest::header::{HeaderMap, HeaderValue, ACCEPT, ACCEPT_LANGUAGE, USER_AGENT};
use serde::Serialize;
use std::time::Duration;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "UPPERCASE")]
pub enum Status {
    Available,
    Taken,
    Unknown,
    Skipped,
}

impl Status {
    pub fn as_str(&self) -> &'static str {
        match self {
            Status::Available => "AVAILABLE",
            Status::Taken => "TAKEN",
            Status::Unknown => "UNKNOWN",
            Status::Skipped => "SKIPPED",
        }
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct CheckResult {
    pub platform: String,
    pub category: String,
    pub status: Status,
    pub url: String,
    pub http_status: Option<u16>,
    pub note: String,
}

/// Build the URL to probe for a username on a platform.
pub fn build_url(p: &Platform, username: &str) -> Option<String> {
    match p.method {
        Method::Http | Method::Json => p.url.as_ref().map(|u| u.replace("{username}", username)),
        Method::Rdap => p
            .tld
            .as_ref()
            .map(|t| format!("https://rdap.org/domain/{}.{}", username, t)),
    }
}

fn make_client() -> Client {
    let mut headers = HeaderMap::new();
    headers.insert(
        USER_AGENT,
        HeaderValue::from_static(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        ),
    );
    headers.insert(
        ACCEPT,
        HeaderValue::from_static("text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"),
    );
    headers.insert(ACCEPT_LANGUAGE, HeaderValue::from_static("en-US,en;q=0.9"));
    Client::builder()
        .default_headers(headers)
        .timeout(Duration::from_secs(20))
        .redirect(reqwest::redirect::Policy::limited(5))
        .build()
        .expect("failed to build HTTP client")
}

/// Classify an HTTP probe result into a status.
///
/// Rules, in order:
/// 1. A status in `available_status` (default [404]) -> Available
/// 2. 403/429 -> Unknown (bot-blocked / rate-limited: cannot confirm)
/// 3. 5xx -> Unknown
/// 4. Body markers: `available_markers` win first (some platforms return
///    200 for missing accounts, e.g. X); then `taken_markers`.
/// 5. 200 with no marker: `default_taken_on_200` decides — true -> Taken,
///    false -> Unknown (JS-shell platforms lie with 200).
pub fn classify_http(status: u16, body: &str, p: &Platform) -> Status {
    if p.available_status.contains(&status) {
        return Status::Available;
    }
    match status {
        403 | 429 => Status::Unknown,
        s if s >= 500 => Status::Unknown,
        200 | 301 | 302 => {
            let lower = body.to_lowercase();
            if p.available_markers
                .iter()
                .any(|m| lower.contains(&m.to_lowercase()))
            {
                Status::Available
            } else if p
                .taken_markers
                .iter()
                .any(|m| lower.contains(&m.to_lowercase()))
                || p.default_taken_on_200
            {
                Status::Taken
            } else {
                Status::Unknown
            }
        }
        _ => Status::Unknown,
    }
}

/// Route classification by platform method.
pub fn classify(status: u16, body: &str, p: &Platform) -> Status {
    match p.method {
        Method::Json => classify_json(status, body, p),
        Method::Http | Method::Rdap => classify_http(status, body, p),
    }
}

/// Navigate a dot-separated path inside a parsed JSON value.
fn json_at<'a>(value: &'a serde_json::Value, path: &str) -> Option<&'a serde_json::Value> {
    let mut cur = value;
    for seg in path.split('.') {
        cur = match cur {
            serde_json::Value::Object(map) => map.get(seg)?,
            serde_json::Value::Array(arr) => arr.get(seg.parse::<usize>().ok()?)?,
            _ => return None,
        };
    }
    Some(cur)
}

/// Classify a JSON API response.
///
/// Non-2xx statuses delegate to the plain-HTTP rules (404/400 = available,
/// 403/429 = unknown, 5xx = unknown). On 2xx, walk the configured JSON path:
/// - `json_available` rule matching (e.g. empty array) -> Available
/// - `json_taken` rule matching (e.g. non-empty array) -> Taken
/// - otherwise / unparseable -> Unknown (never guess)
pub fn classify_json(status: u16, body: &str, p: &Platform) -> Status {
    if p.available_status.contains(&status) {
        return Status::Available;
    }
    match status {
        403 | 429 => Status::Unknown,
        s if s >= 500 => Status::Unknown,
        200 | 301 | 302 => {
            let parsed = serde_json::from_str::<serde_json::Value>(body).ok();
            let Some(value) = parsed else {
                return Status::Unknown;
            };
            if let Some(rule) = &p.json_available {
                if let Some(v) = json_at(&value, &rule.path) {
                    if rule.empty_array && v.as_array().is_some_and(|a| a.is_empty()) {
                        return Status::Available;
                    }
                }
            }
            if let Some(rule) = &p.json_taken {
                if let Some(v) = json_at(&value, &rule.path) {
                    if rule.nonempty && v.as_array().is_some_and(|a| !a.is_empty()) {
                        return Status::Taken;
                    }
                }
            }
            Status::Unknown
        }
        _ => Status::Unknown,
    }
}

/// Probe one platform for one username and classify the result.
pub fn check_platform(client: &Client, p: &Platform, username: &str) -> CheckResult {
    if !p.checkable {
        return CheckResult {
            platform: p.name.clone(),
            category: p.category.clone(),
            status: Status::Skipped,
            url: String::new(),
            http_status: None,
            note: p.notes.clone(),
        };
    }
    let Some(url) = build_url(p, username) else {
        return CheckResult {
            platform: p.name.clone(),
            category: p.category.clone(),
            status: Status::Skipped,
            url: String::new(),
            http_status: None,
            note: "no URL pattern configured".to_string(),
        };
    };
    let mut req = client.get(&url);
    for (k, v) in &p.headers {
        if let (Ok(k), Ok(v)) = (
            k.parse::<reqwest::header::HeaderName>(),
            v.parse::<HeaderValue>(),
        ) {
            req = req.header(k, v);
        }
    }
    match req.send() {
        Ok(resp) => {
            let status_code = resp.status().as_u16();
            let body = resp.text().unwrap_or_default();
            let status = classify(status_code, &body, p);
            // One retry for transient Unknowns (redirect flakiness, 5xx).
            // Never retry 403/429 (bot-blocked / rate-limited — retrying hammers).
            let (status_code, _body, status) =
                if status == Status::Unknown && status_code != 403 && status_code != 429 {
                    std::thread::sleep(Duration::from_millis(1000));
                    let mut req = client.get(&url);
                    for (k, v) in &p.headers {
                        if let (Ok(k), Ok(v)) = (
                            k.parse::<reqwest::header::HeaderName>(),
                            v.parse::<HeaderValue>(),
                        ) {
                            req = req.header(k, v);
                        }
                    }
                    match req.send() {
                        Ok(r2) => {
                            let sc2 = r2.status().as_u16();
                            let b2 = r2.text().unwrap_or_default();
                            let st2 = classify(sc2, &b2, p);
                            (sc2, b2, st2)
                        }
                        Err(_) => (status_code, body, status),
                    }
                } else {
                    (status_code, body, status)
                };
            CheckResult {
                platform: p.name.clone(),
                category: p.category.clone(),
                status,
                url,
                http_status: Some(status_code),
                note: p.notes.clone(),
            }
        }
        Err(e) => CheckResult {
            platform: p.name.clone(),
            category: p.category.clone(),
            status: Status::Unknown,
            url,
            http_status: None,
            note: format!("request error: {e}"),
        },
    }
}

pub fn client() -> Client {
    make_client()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn platform() -> Platform {
        Platform {
            name: "Test".into(),
            category: "social".into(),
            url: Some("https://example.com/{username}".into()),
            available_markers: vec!["not found".into()],
            taken_markers: vec![],
            available_status: vec![404],
            default_taken_on_200: true,
            headers: Default::default(),
            checkable: true,
            method: Method::Http,
            tld: None,
            json_available: None,
            json_taken: None,
            notes: String::new(),
        }
    }

    fn json_platform() -> Platform {
        let mut p = platform();
        p.method = Method::Json;
        p.json_available = Some(crate::config::JsonRule {
            path: "response".into(),
            empty_array: true,
            nonempty: false,
        });
        p.json_taken = Some(crate::config::JsonRule {
            path: "response".into(),
            empty_array: false,
            nonempty: true,
        });
        p
    }

    #[test]
    fn status_404_is_available() {
        assert_eq!(
            classify_http(404, "page not found", &platform()),
            Status::Available
        );
    }

    #[test]
    fn custom_available_status_works() {
        // TikTok oembed: 400 = missing
        let mut p = platform();
        p.available_status = vec![400, 404];
        assert_eq!(
            classify_http(400, "{\"message\":\"Something went wrong\"}", &p),
            Status::Available
        );
    }

    #[test]
    fn marker_available_wins_on_200() {
        // X-style: 200 with "this account doesn't exist" text
        let mut p = platform();
        p.available_markers = vec!["this account doesn't exist".into()];
        assert_eq!(
            classify_http(200, "<html>This account doesn't exist</html>", &p),
            Status::Available
        );
    }

    #[test]
    fn marker_taken_wins_on_200() {
        let mut p = platform();
        p.taken_markers = vec!["profile data".into()];
        assert_eq!(
            classify_http(200, "<html>profile data here</html>", &p),
            Status::Taken
        );
    }

    #[test]
    fn marker_available_beats_default_taken() {
        // e.g. X: default_taken_on_200=false, but even if it were true,
        // an explicit absence marker must win.
        let mut p = platform();
        p.default_taken_on_200 = true;
        p.available_markers = vec!["this account doesn't exist".into()];
        assert_eq!(
            classify_http(200, "<html>This account doesn't exist</html>", &p),
            Status::Available
        );
    }

    #[test]
    fn shell_200_without_marker_is_unknown() {
        // JS-shell platforms: 200 with no marker must NOT be called taken
        let mut p = platform();
        p.default_taken_on_200 = false;
        p.available_markers = vec!["couldn't find this account".into()];
        assert_eq!(
            classify_http(200, "<html><div id=root></div></html>", &p),
            Status::Unknown
        );
    }

    #[test]
    fn http_403_and_429_are_unknown() {
        assert_eq!(
            classify_http(403, "forbidden", &platform()),
            Status::Unknown
        );
        assert_eq!(
            classify_http(429, "slow down", &platform()),
            Status::Unknown
        );
    }

    #[test]
    fn http_5xx_is_unknown() {
        assert_eq!(
            classify_http(503, "unavailable", &platform()),
            Status::Unknown
        );
    }

    #[test]
    fn build_url_http_replaces_username() {
        let p = platform();
        assert_eq!(
            build_url(&p, "sweetbabe"),
            Some("https://example.com/sweetbabe".into())
        );
    }

    #[test]
    fn build_url_rdap() {
        let mut p = platform();
        p.method = Method::Rdap;
        p.tld = Some("com".into());
        assert_eq!(
            build_url(&p, "sweetbabe"),
            Some("https://rdap.org/domain/sweetbabe.com".into())
        );
    }

    #[test]
    fn uncheckable_platform_skips() {
        let mut p = platform();
        p.checkable = false;
        let result = check_platform(&client(), &p, "x");
        assert_eq!(result.status, Status::Skipped);
        assert_eq!(result.url, "");
    }

    #[test]
    fn json_empty_array_is_available() {
        // Fansly-style: 200 with {"response":[]}
        assert_eq!(
            classify_json(
                200,
                r#"{"success":true,"response":[]}"#,
                &json_platform()
            ),
            Status::Available
        );
    }

    #[test]
    fn json_populated_array_is_taken() {
        // Fansly-style: 200 with a populated response array
        assert_eq!(
            classify_json(
                200,
                r#"{"success":true,"response":[{"id":"1","username":"x"}]}"#,
                &json_platform()
            ),
            Status::Taken
        );
    }

    #[test]
    fn json_malformed_body_is_unknown() {
        assert_eq!(
            classify_json(200, "<html>not json</html>", &json_platform()),
            Status::Unknown
        );
    }

    #[test]
    fn json_missing_path_is_unknown() {
        assert_eq!(
            classify_json(200, r#"{"other":[]}"#, &json_platform()),
            Status::Unknown
        );
    }

    #[test]
    fn json_404_is_available() {
        // Mastodon-style: 404 {"error":"Record not found"} via available_status
        assert_eq!(
            classify_json(404, r#"{"error":"Record not found"}"#, &json_platform()),
            Status::Available
        );
    }

    #[test]
    fn json_429_is_unknown() {
        assert_eq!(classify_json(429, "{}", &json_platform()), Status::Unknown);
    }

    #[test]
    fn json_route_dispatches_by_method() {
        // Http platform: classify() uses body markers; Json platform: JSON rules
        let mut http_p = platform();
        http_p.available_markers = vec!["not found".into()];
        http_p.default_taken_on_200 = false;
        assert_eq!(
            classify(200, "<html>not found</html>", &http_p),
            Status::Available
        );
        assert_eq!(
            classify(200, r#"{"success":true,"response":[]}"#, &json_platform()),
            Status::Available
        );
    }
}
