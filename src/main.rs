mod checker;
mod config;

use checker::{check_platform, client, CheckResult, Status};
use clap::Parser;
use config::Platform;
use std::io::IsTerminal;
use std::process::ExitCode;
use std::thread;
use std::time::Duration;

#[derive(Parser)]
#[command(
    name = "username-checker",
    version,
    about = "Check username availability across social media, community and premium platforms, plus domains (RDAP)."
)]
struct Cli {
    /// Candidate username(s) to check
    #[arg(required = true)]
    names: Vec<String>,

    /// Path to the platform config JSON
    #[arg(long, default_value = "platforms.json")]
    config: String,

    /// Delay between sequential requests in milliseconds
    #[arg(long, default_value_t = 1500)]
    delay_ms: u64,

    /// Run checks concurrently with N threads (rate-limit risk; keep 1 unless in a hurry)
    #[arg(long, default_value_t = 1)]
    parallel: usize,

    /// Output JSON instead of a table
    #[arg(long)]
    json: bool,

    /// Only check these categories (repeatable): social, community, premium, domain
    #[arg(long)]
    category: Vec<String>,

    /// Color output: auto, always, never
    #[arg(long, default_value = "auto")]
    color: String,
}

struct Colorizer {
    enabled: bool,
}

impl Colorizer {
    fn new(mode: &str) -> Self {
        let enabled = match mode {
            "always" => true,
            "never" => false,
            _ => std::io::stdout().is_terminal(),
        };
        Self { enabled }
    }

    fn paint(&self, s: &str, code: &str) -> String {
        if self.enabled {
            format!("\x1b[{code}m{s}\x1b[0m")
        } else {
            s.to_string()
        }
    }

    fn status(&self, s: Status) -> String {
        let code = match s {
            Status::Available => "32", // green
            Status::Taken => "31",     // red
            Status::Unknown => "33",   // yellow
            Status::Skipped => "90",   // gray
        };
        self.paint(s.as_str(), code)
    }
}

fn main() -> ExitCode {
    let cli = Cli::parse();

    // Resolve platforms.json: next to the executable first (portable zip),
    // then CWD-relative (dev usage).
    let config_path = if cli.config == "platforms.json" {
        let exe_dir = std::env::current_exe()
            .ok()
            .and_then(|p| p.parent().map(|d| d.to_path_buf()))
            .unwrap_or_default();
        let next_to_exe = exe_dir.join("platforms.json");
        if next_to_exe.exists() {
            next_to_exe.to_string_lossy().into_owned()
        } else {
            cli.config.clone()
        }
    } else {
        cli.config.clone()
    };

    let platforms = match config::load(&config_path) {
        Ok(p) => p,
        Err(e) => {
            eprintln!("error: {e}");
            return ExitCode::FAILURE;
        }
    };

    let filtered: Vec<Platform> = if cli.category.is_empty() {
        platforms
    } else {
        platforms
            .into_iter()
            .filter(|p| cli.category.iter().any(|c| c == &p.category))
            .collect()
    };
    if filtered.is_empty() {
        eprintln!("error: no platforms matched the category filter");
        return ExitCode::FAILURE;
    }

    let color = Colorizer::new(&cli.color);
    let http = client();

    let mut all_results: Vec<(String, Vec<CheckResult>)> = Vec::new();
    for raw in &cli.names {
        let name = raw.trim().to_lowercase();
        if name.is_empty() {
            continue;
        }
        let results = check_all(&http, &filtered, &name, cli.parallel, cli.delay_ms);
        if cli.json {
            all_results.push((name, results));
        } else {
            print_table(&name, &results, &color);
            print_summary(&results, &color);
        }
    }

    if cli.json {
        let payload: Vec<serde_json::Value> = all_results
            .iter()
            .map(|(name, results)| {
                serde_json::json!({
                    "name": name,
                    "results": results,
                })
            })
            .collect();
        println!(
            "{}",
            serde_json::to_string_pretty(&payload).expect("serialize json")
        );
    }

    ExitCode::SUCCESS
}

fn check_all(
    http: &reqwest::blocking::Client,
    platforms: &[Platform],
    name: &str,
    parallel: usize,
    delay_ms: u64,
) -> Vec<CheckResult> {
    if parallel <= 1 {
        let mut out = Vec::with_capacity(platforms.len());
        for p in platforms {
            out.push(check_platform(http, p, name));
            if delay_ms > 0 {
                thread::sleep(Duration::from_millis(delay_ms));
            }
        }
        out
    } else {
        let mut out = Vec::with_capacity(platforms.len());
        for chunk in platforms.chunks(parallel) {
            let batch: Vec<CheckResult> = thread::scope(|s| {
                let handles: Vec<_> = chunk
                    .iter()
                    .map(|p| s.spawn(move || check_platform(http, p, name)))
                    .collect();
                handles
                    .into_iter()
                    .map(|h| h.join().expect("check thread panicked"))
                    .collect()
            });
            out.extend(batch);
            if delay_ms > 0 {
                thread::sleep(Duration::from_millis(delay_ms));
            }
        }
        out
    }
}

fn print_table(name: &str, results: &[CheckResult], color: &Colorizer) {
    println!("\n=== {} ===", name);
    let width = results
        .iter()
        .map(|r| r.platform.len())
        .max()
        .unwrap_or(10)
        .max(10);
    println!(
        "{:<width$}  {:<10}  Detail",
        "Platform",
        "Status",
        width = width
    );
    for r in results {
        let detail = if !r.url.is_empty() {
            r.url.clone()
        } else if !r.note.is_empty() {
            format!("— {}", r.note)
        } else {
            String::new()
        };
        println!(
            "{:<width$}  {:<10}  {}",
            r.platform,
            color.status(r.status),
            detail,
            width = width
        );
    }
}

fn print_summary(results: &[CheckResult], color: &Colorizer) {
    let mut avail = 0usize;
    let mut taken = 0usize;
    let mut unknown = 0usize;
    let mut skipped = 0usize;
    let mut core_taken: Vec<&str> = Vec::new();
    for r in results {
        match r.status {
            Status::Available => avail += 1,
            Status::Taken => {
                taken += 1;
                if matches!(r.category.as_str(), "social" | "community") {
                    core_taken.push(&r.platform);
                }
            }
            Status::Unknown => unknown += 1,
            Status::Skipped => skipped += 1,
        }
    }
    println!(
        "summary: {}  {}  {}  {}",
        color.status(Status::Available),
        color.status(Status::Taken),
        color.status(Status::Unknown),
        color.status(Status::Skipped)
    );
    println!("         {avail:>5}      {taken:>5}      {unknown:>5}      {skipped:>5}");
    if core_taken.is_empty() {
        println!("core handles (social+community): all clear");
    } else {
        println!(
            "core handles (social+community): taken on {}",
            core_taken.join(", ")
        );
    }
}
