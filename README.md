# RF Test Automation Pipeline

![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)
![Build Status](https://img.shields.io/badge/build-passing-brightgreen.svg)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)

A Python CLI tool that automates the full hardware validation workflow — from test execution and log classification to failure detection and report generation.

Built around BQP (Bluetooth Qualification Program) test specifications, reflecting how RF validation pipelines are structured in production environments.

## Why I Built This
Manual RF validation is repetitive and error-prone: engineers run tests, dig through logs by hand, miss intermittent failures, and write reports from scratch each time. This pipeline automates all four stages so a single command can go from raw test execution to a structured failure report with email alerts.

The design goal was **each step independently executable** — so you can plug in real test harnesses at any layer without touching the rest.

## Architecture

```text
 Step 1           Step 2             Step 3             Step 4
┌─────────┐     ┌──────────────┐   ┌──────────────┐   ┌──────────────┐
│ Runner  │ ──→ │  Classifier  │──→│  Detector    │──→│  Reporter    │
│         │     │              │   │              │   │              │
│ Execute │     │ Organize     │   │ Scan logs    │   │ Markdown     │
│ tests + │     │ logs by      │   │ for failure  │   │ HTML / JSON  │
│ retry   │     │ date/product │   │ patterns     │   │ reports      │
└─────────┘     └──────────────┘   └──────────────┘   └──────────────┘
  ./logs/       ./classified_logs/   failure_report    ./reports/
  ./results/                         + rerun list
````

Each module is a clean boundary — Runner writes logs, Classifier organizes them, Detector scans for patterns, Reporter generates output. No module reaches into another's data directly.

## Design Decisions

  * **Retry with exponential backoff** — Flaky tests are a reality in RF environments (thermal drift, instrument sync issues). The runner retries with exponential backoff (2^attempt seconds: 1s, 2s, 4s...) rather than fixed intervals, which mirrors how production systems handle transient hardware failures.
  * **Pattern-based failure detection over exit codes** — Real test harnesses often exit `0` even on measurement failures. The detector scans log content for domain-specific keywords (BER threshold, carrier drift, arbiter latency) and assigns severity + retryability independently.
  * **Log timestamp headers (Plan B approach)** — Rather than joining log files against a separate results JSON to get timing data, each log file is self-contained with `# start_time` / `# end_time` headers written at execution time. This means `detect` works correctly as a standalone step even without the results JSON present.
  * **Grouped failure emails** — The detector produces one `FailureDetection` object per matched log line, which is correct for JSON output (full debug context). The notifier groups by `(test_name, failure_type)` before rendering the email, so each unique issue appears once with all matched excerpts listed under it.
  * **Credentials never in config** — `settings.yaml` has empty sender\_email / sender\_password fields. The notifier reads from `EMAIL_SENDER` / `EMAIL_PASSWORD` environment variables at runtime, with the YAML values as optional override. No secrets committed to repo.

## Quick Start

```bash
git clone https://github.com/cweitso/rf-test-automation-pipeline.git
cd rf-test-automation-pipeline
pip install -r requirements.txt
```

### Demo A — Full Pipeline (Step-by-Step)

Run `bt_classic_rx` through all 4 steps. Expected: 4/6 passed (66.7%) — RCV03 C/I fails (BER \>0.1%), RCV04 blocking times out.

```bash
# Clean previous runs
rm -rf logs/ classified_logs/ results/ reports/ pipeline.log

# Step 1 — execute tests (dry-run simulates realistic mixed outcomes)
python main.py run --suite bt_classic_rx --dry-run

# Step 2 — organize logs by date/product/test
python main.py classify --log-dir ./logs --product bluetooth_chip --test bt_classic_rx

# Step 3 — scan for failure patterns, output structured report
python main.py detect --log-dir ./logs --output ./results/failure_report.json

# Step 4 — generate Markdown + HTML reports
python main.py report --results-dir ./results --reports-dir ./reports
```

*Note: The `detect` step also triggers an email alert if `email.enabled: true` in `settings.yaml` — see Email Notifications below.*

### Demo B — All 4 Suites (One-Liner)

```bash
rm -rf logs/ classified_logs/ results/ reports/ pipeline.log && \
python main.py run --suite bt_classic_tx --dry-run && \
python main.py run --suite bt_classic_rx --dry-run && \
python main.py run --suite ble_tx --dry-run && \
python main.py run --suite bt_wifi_coex --dry-run && \
python main.py classify --log-dir ./logs --product bluetooth_chip --test full_regression && \
python main.py detect --log-dir ./logs --output ./results/failure_report.json && \
python main.py report --results-dir ./results --reports-dir ./reports
```

**Expected results:**

| Suite | Pass Rate | What Fails |
|-------|-----------|------------|
| `bt_classic_tx` | 6/7 (85.7%) | TRM09 carrier freq drift \> 20kHz/50μs |
| `bt_classic_rx` | 4/6 (66.7%) | RCV03 BER \>0.1%, RCV04 blocking sweep timeout |
| `ble_tx` | 5/5 (100%) | — |
| `bt_wifi_coex` | 4/5 (80.0%) | Arbiter latency timeout (COEX\_BT\_RX passes on retry) |

## Email Notifications

Failure alerts are sent by `detect` (on failures found), completion summaries by `report` (always). Two separate recipient lists — `on_failure` and `on_completion` — so on-call and reporting audiences can be different.

```bash
export EMAIL_SENDER="your.email@gmail.com"
export EMAIL_PASSWORD="xxxxxxxxxxxxxxxx"   # Gmail App Password, 16 chars
```

```yaml
# config/settings.yaml
email:
  enabled: true
  recipients:
    on_failure: ["your.email@gmail.com"]
    on_completion: ["your.email@gmail.com"]
```

Failure emails group matched log lines by `(test_name, failure_type)` and include per-attempt `start_time` / `end_time` parsed from log headers — useful for correlating failures against instrument timestamps in real environments.

**Verify delivery:**

```bash
grep -i "notif\|smtp" pipeline.log
```

*Non-Gmail SMTP: update `smtp_server` / `smtp_port` in `settings.yaml` to use any provider.*

## Test Suites
All 23 test cases based on BQP (Bluetooth Qualification Program) specifications.

<details>
<summary><b>BT Classic TX (bt_classic_tx) — 7 tests</b></summary>

| Test | BQP Spec | What It Measures |
|---|---|---|
| TRM01_Output_Power | TRM/CA/01/C | Peak & average power within 0-20 dBm |
| TRM05_Power_Control | TRM/CA/05/C | Tx power step accuracy (±2 dB per step) |
| TRM06_20dB_Bandwidth | TRM/CA/06/C | Bandwidth ≤ 1 MHz at -20 dB |
| TRM07_Adjacent_Channel_Power | TRM/CA/07/C | Spectral leakage into ±1/2/3 MHz channels |
| TRM08_GFSK_Modulation | TRM/CA/08/C | Δf1avg 140-175 kHz, Δf2avg/Δf1avg > 80% |
| TRM09_Carrier_Freq_Drift | TRM/CA/09/C | ICFT ±75 kHz, drift ≤ 20 kHz/50μs |
| TRM11_EDR_Relative_TX_Power | TRM/CA/11/C | GFSK/DPSK/8DPSK power ratio within spec |

</details>

<details>
<summary><b>BT Classic RX (bt_classic_rx) — 6 tests</b></summary>

| Test | BQP Spec | What It Measures |
|---|---|---|
| RCV01_Sensitivity | RCV/CA/01/C | BER < 0.1% at -70 dBm (1.6M bits) |
| RCV02_EDR_Sensitivity | RCV/CA/02/C | π/4-DQPSK and 8DPSK BER at sensitivity |
| RCV03_CI_Performance | RCV/CA/03/C | C/I ratio BER across co-channel & image |
| RCV04_Blocking_Performance | RCV/CA/04/C | BER with CW interferer at offsets |
| RCV05_Intermod | RCV/CA/05/C | BER with two-tone interference |
| RCV07_EDR_Sensitivity_BDR | RCV/CA/07/C | Enhanced data rate BER measurements |

</details>

<details>
<summary><b>BLE TX (ble_tx) — 5 tests</b></summary>

| Test | BQP Spec | What It Measures |
|---|---|---|
| TRMLE01_Output_Power | TRM/LE/01/C | LE output power within -20 to +20 dBm |
| TRMLE02_Modulation | TRM/LE/02/C | LE frequency deviation 225-275 kHz |
| TRMLE03_Carrier_Freq | TRM/LE/03/C | LE carrier offset & drift |
| TRMLE05_Stable_Modulation | TRM/LE/05/C | Modulation index stability across packets |
| TRMLE06_20dB_Bandwidth | TRM/LE/06/C | LE bandwidth ≤ 1 MHz |

</details>

<details>
<summary><b>BT-WiFi Coexistence (bt_wifi_coex) — 5 tests</b></summary>

| Test | Scenario | What It Tests |
|---|---|---|
| COEX_BT_TX_WiFi_TX_2G | Both TX on 2.4 GHz | Shared antenna arbitration under TX/TX load |
| COEX_BT_RX_WiFi_TX_2G | BT RX + WiFi TX | BT sensitivity degradation from WiFi interference |
| COEX_BT_TX_WiFi_RX_5G | BT TX + WiFi RX 5 GHz | Cross-band isolation verification |
| COEX_BLE_TX_WiFi_TX_2G | BLE + WiFi simultaneous | BLE advertising during WiFi traffic |
| COEX_Arbitration_Stability | Long-run arbiter test | TDM arbiter latency over 60s window |

</details>

## Failure Detection Patterns

Pattern matching is keyword-based, tuned for Bluetooth RF validation log output. Each pattern carries independent severity and retryability — a `CONNECTION_LOST` is CRITICAL and retryable, an `IMAGE_REJECTION` is HIGH but not retryable (hardware design issue, not transient).

| Pattern | Keywords | Severity | Retryable |
|---|---|---|---|
| TIMEOUT | timeout, timed out | HIGH | Yes |
| BER\_THRESHOLD | ber threshold exceeded, ber = 0.1 | HIGH | Yes |
| CARRIER\_DRIFT | carrier frequency drift exceeded | HIGH | Yes |
| CONNECTION\_LOST | connection lost, sync lost | CRITICAL | Yes |
| SENSITIVITY\_DEGRADED | sensitivity degraded | HIGH | Yes |
| IMAGE\_REJECTION | image rejection | HIGH | No |
| DEVM\_EXCEEDED | devm exceeded, rms devm | HIGH | No |
| ARBITER\_LATENCY | arbiter response time, arbitration latency | MEDIUM | Yes |
| COMMUNICATION | communication error, tx failure | HIGH | Yes |
| PERMISSION | permission denied | MEDIUM | No |

## Project Structure

```text
rf-test-automation-pipeline/
├── main.py                       # CLI entry (4 subcommands: run/classify/detect/report)
├── config/
│   ├── test_suites.yaml          # BQP test case definitions (4 suites, 23 tests)
│   └── settings.yaml             # Pipeline config (retry, email, paths)
├── pipeline/
│   ├── config_loader.py          # YAML configuration parsing & validation
│   ├── runner.py                 # Test execution + retry + exponential backoff
│   ├── log_classifier.py         # Log organization by date/product/test
│   ├── failure_detector.py       # Pattern-based failure detection + severity
│   ├── report_generator.py       # Markdown / HTML / JSON report generation
│   └── notifier.py               # SMTP email notifications
├── sample_data/                  # Representative log files for each failure type
├── tests/
│   ├── test_failure_detector.py  # 13 unit tests
│   └── test_log_classifier.py    # 8 unit tests
├── requirements.txt              # Python dependencies
├── .gitignore
└── .github/workflows/ci.yml      # GitHub Actions CI
```

## Running Tests

```bash
pip install pytest pytest-cov
pytest tests/ -v --cov=pipeline
```

*All 21 tests pass.*

## Roadmap & Known Limitations

  * **Async Notifications**: The email notifier currently blocks the main thread. Planning to implement background tasks to prevent pipeline delays on slow SMTP servers.
  * **External Regex Injection**: Failure patterns are currently hardcoded in the detector module. Future updates will support injecting custom regex patterns via external JSON/YAML.

## Tech Stack

`Python 3.10+` · `PyYAML` · `pytest` · `smtplib` · `dataclasses` · `pathlib` · `subprocess` · `argparse`

## Background

Designed around production patterns observed in real-world RF validation environments. The retry strategy, log classification hierarchy, pattern-based failure detection, and notification workflow all reflect decisions made when scaling manual validation processes.