use serde::Deserialize;
use std::collections::HashMap;
use std::fs;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Default)]
#[serde(rename_all = "lowercase")]
pub enum Method {
    #[default]
    Http,
    Rdap,
    Json,
}

/// JSON-rule for `method: "json"` platforms: navigate `path` inside the
/// response body and classify by emptiness/array-ness.
#[derive(Debug, Clone, Deserialize)]
pub struct JsonRule {
    /// Dot-separated path into the parsed JSON, e.g. "response".
    pub path: String,
    /// Available when the value at `path` is an empty array.
    #[serde(default)]
    pub empty_array: bool,
    /// Taken when the value at `path` is a non-empty array.
    #[serde(default)]
    pub nonempty: bool,
}

#[derive(Debug, Clone, Deserialize)]
pub struct Platform {
    pub name: String,
    pub category: String,
    #[serde(default)]
    pub url: Option<String>,
    #[serde(default)]
    pub available_markers: Vec<String>,
    #[serde(default)]
    pub taken_markers: Vec<String>,
    /// HTTP status codes that prove the account does NOT exist.
    /// Most platforms use 404; TikTok's oembed endpoint uses 400.
    #[serde(default = "default_available_status")]
    pub available_status: Vec<u16>,
    /// When a 200 response carries no marker, is that proof of existence?
    /// FALSE for JS-shell platforms (TikTok, Instagram, Twitch...) whose
    /// shell returns 200 regardless — there 200 without a marker = UNKNOWN.
    #[serde(default = "default_true")]
    pub default_taken_on_200: bool,
    /// Extra request headers (e.g. Instagram's X-IG-App-ID).
    #[serde(default)]
    pub headers: HashMap<String, String>,
    #[serde(default = "default_true")]
    pub checkable: bool,
    #[serde(default)]
    pub method: Method,
    #[serde(default)]
    pub tld: Option<String>,
    /// JSON classification rules for `method: "json"` platforms.
    #[serde(default)]
    pub json_available: Option<JsonRule>,
    #[serde(default)]
    pub json_taken: Option<JsonRule>,
    #[serde(default)]
    pub notes: String,
}

fn default_true() -> bool {
    true
}

fn default_available_status() -> Vec<u16> {
    vec![404]
}

pub fn load(path: &str) -> Result<Vec<Platform>, String> {
    let data = fs::read_to_string(path).map_err(|e| format!("cannot read {path}: {e}"))?;
    serde_json::from_str(&data).map_err(|e| format!("invalid JSON in {path}: {e}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn loads_embedded_platforms() {
        let platforms = load("platforms.json").expect("platforms.json should parse");
        assert!(platforms.len() >= 25, "expected a decent platform list");
        let cats: std::collections::HashSet<&str> =
            platforms.iter().map(|p| p.category.as_str()).collect();
        for c in ["social", "community", "premium", "domain"] {
            assert!(cats.contains(c), "missing category {c}");
        }
    }

    #[test]
    fn every_checkable_platform_has_url_or_rdap() {
        let platforms = load("platforms.json").unwrap();
        for p in &platforms {
            if p.checkable {
                match p.method {
                    Method::Http => assert!(p.url.is_some(), "{} has no url", p.name),
                    Method::Rdap => assert!(p.tld.is_some(), "{} has no tld", p.name),
                    Method::Json => {
                        assert!(p.url.is_some(), "{} has no url", p.name);
                        assert!(
                            p.json_available.is_some() || p.json_taken.is_some(),
                            "{}: json method needs json_available or json_taken",
                            p.name
                        );
                    }
                }
            }
        }
    }

    #[test]
    fn no_platform_misreports_200_as_available() {
        // default_taken_on_200=false must pair with a real signal (markers or
        // a non-200 available_status), otherwise the platform always says UNKNOWN.
        let platforms = load("platforms.json").unwrap();
        for p in &platforms {
            if p.checkable && !p.default_taken_on_200 && p.method == Method::Http {
                assert!(
                    !p.available_markers.is_empty() || !p.taken_markers.is_empty(),
                    "{}: default_taken_on_200=false but no markers configured",
                    p.name
                );
            }
        }
    }

    #[test]
    fn method_parses() {
        let platforms = load("platforms.json").unwrap();
        let domain = platforms.iter().find(|p| p.name == ".com").unwrap();
        assert_eq!(domain.method, Method::Rdap);
        let tiktok = platforms.iter().find(|p| p.name == "TikTok").unwrap();
        assert_eq!(tiktok.method, Method::Http);
    }
}
