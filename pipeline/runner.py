"""
Test execution orchestrator for RF Test Automation Pipeline.

Manages test execution workflow:
- Reads and validates test suite configurations
- Executes test commands with proper error handling and timeouts
- Implements configurable retry logic for flaky tests
- Produces structured logs with timestamps and metadata
- Tracks test results and execution metrics
"""

import json
import logging
import subprocess
import time
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from pipeline.config_loader import ConfigLoader

logger = logging.getLogger(__name__)


@dataclass
class TestResult:
    """Data class representing a single test result."""

    test_name: str
    suite_name: str
    product: str
    status: str  # PASS, FAIL, TIMEOUT
    duration: float
    start_time: str
    end_time: str
    retry_count: int
    error_message: Optional[str] = None
    stdout: Optional[str] = None
    stderr: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert result to dictionary."""
        return asdict(self)

    def to_log_entry(self) -> str:
        """Format result as structured log entry."""
        return json.dumps(self.to_dict())


class TestRunner:
    """Orchestrates test execution with retry logic and result tracking."""

    def __init__(
        self,
        config_path: Path,
        log_dir: Path,
        dry_run: bool = False,
        max_retries: int = 3,
    ):
        self.config_path = Path(config_path)
        self.log_dir = Path(log_dir)
        self.dry_run = dry_run
        self.max_retries = max_retries
        self.results: List[TestResult] = []

        self.log_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"TestRunner initialized (dry_run={dry_run})")

    def run_suite(self, suite_name: str) -> List[TestResult]:
        logger.info(f"Starting test suite: {suite_name}")

        try:
            test_suites = ConfigLoader.load_test_suites(self.config_path)
            suite = ConfigLoader.get_test_suite(test_suites, suite_name)
            ConfigLoader.validate_test_suite(suite)
        except (FileNotFoundError, KeyError, ValueError) as e:
            logger.error(f"Failed to load test suite: {e}")
            raise

        suite_start = datetime.now()
        product = suite.get("product", "unknown")

        for test_config in suite["tests"]:
            result = self._run_test(
                test_name=test_config["name"],
                suite_name=suite_name,
                product=product,
                command=test_config["command"],
                timeout=test_config.get("timeout", 300),
                max_retries=test_config.get("retry_count", self.max_retries),
            )
            self.results.append(result)

        suite_duration = (datetime.now() - suite_start).total_seconds()
        passed = sum(1 for r in self.results if r.status == "PASS")
        failed = sum(1 for r in self.results if r.status == "FAIL")

        logger.info(
            f"Suite {suite_name} complete: {passed} passed, {failed} failed "
            f"({suite_duration:.1f}s)"
        )

        return self.results

    def _run_test(
        self,
        test_name: str,
        suite_name: str,
        product: str,
        command: str,
        timeout: int,
        max_retries: int,
    ) -> TestResult:
        start_time = datetime.now()
        logger.info(f"Running: {suite_name}::{test_name}")

        for attempt in range(max_retries + 1):
            try:
                result = self._execute_command(
                    command=command,
                    timeout=timeout,
                    test_name=test_name,
                    attempt=attempt,
                    test_start_time=start_time,
                )

                if result["status"] == "PASS":
                    end_time = datetime.now()
                    duration = (end_time - start_time).total_seconds()

                    test_result = TestResult(
                        test_name=test_name,
                        suite_name=suite_name,
                        product=product,
                        status="PASS",
                        duration=duration,
                        start_time=start_time.isoformat(),
                        end_time=end_time.isoformat(),
                        retry_count=attempt,
                        stdout=result.get("stdout"),
                    )

                    logger.info(
                        f"✓ PASS: {suite_name}::{test_name} "
                        f"(attempt {attempt + 1}, {duration:.2f}s)"
                    )
                    return test_result

            except subprocess.TimeoutExpired:
                logger.warning(
                    f"Timeout on attempt {attempt + 1}/{max_retries + 1}: "
                    f"{suite_name}::{test_name}"
                )
                if attempt < max_retries:
                    wait_time = 2 ** attempt
                    logger.info(f"Retrying in {wait_time}s...")
                    time.sleep(wait_time)
                    continue
                else:
                    end_time = datetime.now()
                    duration = (end_time - start_time).total_seconds()

                    test_result = TestResult(
                        test_name=test_name,
                        suite_name=suite_name,
                        product=product,
                        status="TIMEOUT",
                        duration=duration,
                        start_time=start_time.isoformat(),
                        end_time=end_time.isoformat(),
                        retry_count=attempt,
                        error_message=f"Test exceeded {timeout}s timeout",
                    )

                    logger.error(
                        f"✗ TIMEOUT: {suite_name}::{test_name} "
                        f"(after {attempt + 1} attempts)"
                    )
                    return test_result

            except Exception as e:
                logger.warning(f"Error on attempt {attempt + 1}: {e}")
                if attempt < max_retries:
                    wait_time = 2 ** attempt
                    logger.info(f"Retrying in {wait_time}s...")
                    time.sleep(wait_time)
                    continue

        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()

        test_result = TestResult(
            test_name=test_name,
            suite_name=suite_name,
            product=product,
            status="FAIL",
            duration=duration,
            start_time=start_time.isoformat(),
            end_time=end_time.isoformat(),
            retry_count=max_retries,
            error_message="Test failed after all retry attempts",
        )

        logger.error(
            f"✗ FAIL: {suite_name}::{test_name} (after {max_retries + 1} attempts)"
        )
        return test_result

    def _execute_command(
        self,
        command: str,
        timeout: int,
        test_name: str,
        attempt: int,
        test_start_time: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        if self.dry_run:
            logger.info(f"[DRY RUN] Would execute: {command}")

            attempt_start = datetime.now()
            sim = self._get_simulated_outcome(test_name, attempt)

            # Write log with timestamp header and footer (Plan B)
            log_file = self.log_dir / f"{test_name}_attempt{attempt + 1}.log"
            attempt_end = datetime.now()
            log_content = (
                f"# test_name: {test_name}\n"
                f"# attempt: {attempt + 1}\n"
                f"# start_time: {attempt_start.isoformat()}\n"
                f"# status: {sim['status']}\n"
                f"#\n"
                f"{sim['log_content']}"
                f"# end_time: {attempt_end.isoformat()}\n"
            )
            log_file.write_text(log_content)
            logger.debug(f"[DRY RUN] Simulated log written: {log_file}")

            if sim["status"] == "TIMEOUT":
                raise subprocess.TimeoutExpired(command, timeout)

            return {
                "status": sim["status"],
                "stdout": sim.get("stdout", "Dry run simulation"),
                "log_file": str(log_file),
            }

        logger.debug(f"Executing (attempt {attempt + 1}): {command}")

        attempt_start = datetime.now()
        try:
            result = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )

            status = "PASS" if result.returncode == 0 else "FAIL"

            return {
                "status": status,
                "stdout": result.stdout[:500] if result.stdout else "",
                "stderr": result.stderr[:500] if result.stderr else "",
                "return_code": result.returncode,
            }

        except subprocess.TimeoutExpired as e:
            raise e

    def get_summary(self) -> Dict[str, Any]:
        total = len(self.results)
        passed = sum(1 for r in self.results if r.status == "PASS")
        failed = sum(1 for r in self.results if r.status == "FAIL")
        timeout = sum(1 for r in self.results if r.status == "TIMEOUT")
        total_duration = sum(r.duration for r in self.results)

        pass_rate = (passed / total * 100) if total > 0 else 0

        return {
            "total_tests": total,
            "passed": passed,
            "failed": failed,
            "timeout": timeout,
            "pass_rate": pass_rate,
            "total_duration_seconds": total_duration,
            "timestamp": datetime.now().isoformat(),
        }

    _SIMULATED_FAILURES = {
        "TRM09_Carrier_Freq_Drift": {
            "status": "FAIL",
            "final_attempt_pass": False,
            "log_content": (
                "Test harness initialized: TRM09 Carrier Frequency Drift\n"
                "Channel: 2441 MHz | Packet: 5-slot (DH5)\n"
                "Measuring preamble frequency f0 = 2441.002 MHz\n"
                "10-bit group fK measured at 50us intervals...\n"
                "  f1 = 2441.005 MHz (drift = +3 kHz) OK\n"
                "  f2 = 2441.012 MHz (drift = +7 kHz) OK\n"
                "  f3 = 2441.035 MHz (drift = +23 kHz) OK\n"
                "  f4 = 2441.068 MHz (drift = +33 kHz) WARN: approaching limit\n"
                "  f5 = 2441.098 MHz (drift = +30 kHz)\n"
                "ERROR: Carrier frequency drift exceeded limit\n"
                "  |fK+n - fK| = 30 kHz > 20 kHz max allowed per 50us\n"
                "  Spec: |fK+n - fK| <= 20 kHz (BQP TRM09)\n"
                "FAIL: TRM09 Carrier Frequency Drift on 5-slot packet\n"
                "Recommended: Check VCO/PLL stability, review XTAL trim settings\n"
            ),
        },
        "RCV03_CI_Performance": {
            "status": "FAIL",
            "final_attempt_pass": False,
            "log_content": (
                "Test harness initialized: RCV03 C/I Performance\n"
                "Channel: 2441 MHz | Wanted: DH1 PRBS9 at -60dBm\n"
                "Sweeping interferer across channels...\n"
                "  fI = fRX (co-channel):   C/I = 11dB | BER = 0.08% PASS\n"
                "  fI = fRX + 1MHz:         C/I = 0dB  | BER = 0.09% PASS\n"
                "  fI = fRX + 2MHz:         C/I = -30dB | BER = 0.05% PASS\n"
                "  fI = fRX - 1MHz:         C/I = 0dB  | BER = 0.12% FAIL (>0.1%)\n"
                "  fI = fImage:             C/I = -9dB | BER = 0.15% FAIL (>0.1%)\n"
                "  fI = fImage + 1MHz:      C/I = -20dB | BER = 0.06% PASS\n"
                "ERROR: BER threshold exceeded on 2 frequencies\n"
                "  Exceptions found: 2 (re-test needed with relaxed -17dB ratio)\n"
                "Re-testing failed frequencies with relaxed C/I...\n"
                "  fI = fRX - 1MHz (relaxed): BER = 0.11% FAIL\n"
                "ERROR: Re-test still exceeds BER limit after relaxed ratio\n"
                "FAIL: RCV03 C/I Performance — image rejection insufficient\n"
                "Recommended: Check RF front-end image rejection filter\n"
            ),
        },
        "RCV04_Blocking_Performance": {
            "status": "TIMEOUT",
            "log_content": (
                "Test harness initialized: RCV04 Blocking Performance\n"
                "Channel: 2460 MHz | Wanted: DH1 PRBS9 at -67dBm\n"
                "Starting CW interferer sweep: 30 MHz to 12.75 GHz\n"
                "  30 MHz - 500 MHz:   scanning... 0 exceptions\n"
                "  500 MHz - 1.0 GHz:  scanning... 0 exceptions\n"
                "  1.0 GHz - 2.0 GHz:  scanning... 2 exceptions found\n"
                "  2.0 GHz - 2.4 GHz:  scanning... 5 exceptions found\n"
                "  2.4 GHz - 2.5 GHz:  scanning in-band interferers...\n"
                "WARNING: Test execution time exceeding expected duration\n"
                "  Elapsed: 870s / Timeout: 900s\n"
                "ERROR: Test timed out during in-band interferer sweep\n"
                "  Sweep was at 2.48 GHz when timeout occurred\n"
                "TIMEOUT: RCV04 Blocking Performance\n"
                "Recommended: Increase timeout or reduce sweep resolution\n"
            ),
        },
        "COEX_BT_RX_WiFi_TX_2G": {
            "status": "FAIL",
            "final_attempt_pass": True,
            "log_content": (
                "Test harness initialized: COEX BT RX + WiFi TX 2.4GHz\n"
                "WiFi TX: channel 6 (2437 MHz), 20MHz BW, 802.11n HT40\n"
                "BT RX:   channel 2441 MHz, DH1 PRBS9 at -70dBm\n"
                "Starting concurrent operation...\n"
                "  WiFi TX power: 18 dBm — active\n"
                "  BT RX BER measurement: collecting 1.6M bits...\n"
                "  BER = 0.35% FAIL (limit: 0.1%)\n"
                "ERROR: BT RX sensitivity degraded by WiFi TX interference\n"
                "  WiFi TX on ch6 (2437 MHz) is 4 MHz from BT RX (2441 MHz)\n"
                "  Arbiter time-sharing may be insufficient\n"
                "FAIL: COEX BT RX sensitivity exceeded threshold\n"
                "Recommended: Verify arbiter timing, check WiFi TX blanking window\n"
            ),
        },
        "COEX_Arbitration_Stability": {
            "status": "TIMEOUT",
            "log_content": (
                "Test harness initialized: COEX Arbitration Stability\n"
                "Duration: 600s | Mode: rapid BT/WiFi TX/RX alternation\n"
                "Starting arbiter stress test...\n"
                "  T+0s:   BT TX -> WiFi TX -> BT RX -> WiFi RX (cycle 1) OK\n"
                "  T+60s:  cycle 100 OK, arbiter switches: 3200\n"
                "  T+120s: cycle 200 OK, arbiter switches: 6400\n"
                "  T+300s: cycle 500 OK, arbiter switches: 16000\n"
                "  T+480s: cycle 800, arbiter switch latency increasing...\n"
                "WARNING: Arbiter response time > 5ms (expected < 2ms)\n"
                "  T+600s: cycle 998, latency spike detected: 12ms\n"
                "  T+680s: still running, exceeded expected duration\n"
                "ERROR: Test timed out — arbiter latency degradation under load\n"
                "TIMEOUT: COEX Arbitration Stability\n"
                "Recommended: Review arbiter firmware, check for resource contention\n"
            ),
        },
    }

    def _get_simulated_outcome(self, test_name: str, attempt: int) -> dict:
        if test_name in self._SIMULATED_FAILURES:
            sim = self._SIMULATED_FAILURES[test_name]

            if sim.get("final_attempt_pass") and attempt > 0:
                return {
                    "status": "PASS",
                    "log_content": (
                        f"Test harness initialized: {test_name} (retry attempt {attempt + 1})\n"
                        f"Re-running with fresh arbiter state...\n"
                        f"Measurement started\n"
                        f"All parameters within specification\n"
                        f"Test PASS (on retry)\n"
                    ),
                    "stdout": f"PASS on retry attempt {attempt + 1}",
                }

            return {
                "status": sim["status"],
                "log_content": sim["log_content"],
                "stdout": f"Simulated {sim['status']}",
            }

        return {
            "status": "PASS",
            "log_content": (
                f"Test harness initialized: {test_name}\n"
                f"Configuring DUT for measurement...\n"
                f"Measurement started on BQP channels\n"
                f"  Channel 2402 MHz: within spec\n"
                f"  Channel 2441 MHz: within spec\n"
                f"  Channel 2480 MHz: within spec\n"
                f"All parameters within specification\n"
                f"Test PASS\n"
            ),
            "stdout": "Dry run simulation — PASS",
        }

    def save_results(self, output_file: Path) -> None:
        output_file.parent.mkdir(parents=True, exist_ok=True)

        results_data = {
            "summary": self.get_summary(),
            "results": [r.to_dict() for r in self.results],
        }

        with open(output_file, "w") as f:
            json.dump(results_data, f, indent=2)

        logger.info(f"Results saved to {output_file}")