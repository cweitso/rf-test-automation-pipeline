"""
Automatic failure detection engine for RF Test Automation Pipeline.

Scans classified logs to identify test failures and anomalies.
Produces structured failure reports with root cause analysis hints.
Enables automated failure triage and intelligent retry recommendations.
"""

import json
import logging
from dataclasses import dataclass, asdict, field
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Set

logger = logging.getLogger(__name__)


class FailureSeverity(Enum):
    """Severity levels for detected failures."""

    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


@dataclass
class FailureDetection:
    """Represents a detected failure in logs."""

    test_name: str
    failure_type: str
    severity: FailureSeverity
    log_file: str
    line_number: int
    excerpt: str
    recommended_action: str
    is_retryable: bool = True
    start_time: Optional[str] = None   # parsed from log header
    end_time: Optional[str] = None     # parsed from log footer

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        data = asdict(self)
        data["severity"] = self.severity.value
        return data


class FailureDetector:
    """Detects failures and anomalies in test logs."""

    DEFAULT_PATTERNS = {
        "TIMEOUT": {
            "keywords": ["timeout", "timed out", "exceeded timeout"],
            "severity": FailureSeverity.HIGH,
            "retryable": True,
            "action": "Increase timeout or reduce sweep resolution",
        },
        "BER_THRESHOLD": {
            "keywords": ["ber threshold exceeded", "ber = 0.1", "ber exceeded", "exceeds ber limit"],
            "severity": FailureSeverity.HIGH,
            "retryable": True,
            "action": "Check RX sensitivity, antenna path, or interference environment",
        },
        "CARRIER_DRIFT": {
            "keywords": ["carrier frequency drift exceeded", "carrier drift", "drift exceeded limit"],
            "severity": FailureSeverity.HIGH,
            "retryable": True,
            "action": "Check VCO/PLL stability and XTAL trim settings",
        },
        "CONNECTION_LOST": {
            "keywords": ["connection lost", "disconnected", "sync lost", "link broken"],
            "severity": FailureSeverity.CRITICAL,
            "retryable": True,
            "action": "Check hardware connection and RF environment; re-establish link",
        },
        "SENSITIVITY_DEGRADED": {
            "keywords": ["sensitivity degraded", "sensitivity exceeded", "rx sensitivity"],
            "severity": FailureSeverity.HIGH,
            "retryable": True,
            "action": "Verify arbiter timing, check coexistence blanking window",
        },
        "IMAGE_REJECTION": {
            "keywords": ["image rejection", "image signal", "image frequency"],
            "severity": FailureSeverity.HIGH,
            "retryable": False,
            "action": "Check RF front-end image rejection filter design",
        },
        "DEVM_EXCEEDED": {
            "keywords": ["devm exceeded", "rms devm", "modulation accuracy"],
            "severity": FailureSeverity.HIGH,
            "retryable": False,
            "action": "Check modulator calibration and PA linearity",
        },
        "ARBITER_LATENCY": {
            "keywords": ["arbiter latency", "arbitration", "arbiter response time"],
            "severity": FailureSeverity.MEDIUM,
            "retryable": True,
            "action": "Review arbiter firmware, check for BT/WiFi resource contention",
        },
        "COMMUNICATION": {
            "keywords": ["communication error", "transmission failed", "tx failure"],
            "severity": FailureSeverity.HIGH,
            "retryable": True,
            "action": "Check RF communication path and DUT configuration",
        },
        "PERMISSION": {
            "keywords": ["permission denied", "access denied", "unauthorized"],
            "severity": FailureSeverity.MEDIUM,
            "retryable": False,
            "action": "Check test environment permissions",
        },
    }

    def __init__(
        self,
        log_dir: Path,
        custom_patterns: Optional[Dict] = None,
    ):
        self.log_dir = Path(log_dir)
        self.patterns = custom_patterns or self.DEFAULT_PATTERNS.copy()
        logger.info(f"FailureDetector initialized with {len(self.patterns)} patterns")

    def scan_logs(
        self, log_files: List[Path], test_name: Optional[str] = None
    ) -> List[FailureDetection]:
        failures: List[FailureDetection] = []

        for log_file in log_files:
            if not log_file.exists():
                logger.warning(f"Log file not found: {log_file}")
                continue

            file_failures = self._scan_file(log_file, test_name)
            failures.extend(file_failures)

        logger.info(f"Scan complete: Found {len(failures)} failures")
        return failures

    def scan_directory(
        self, log_dir: Path, pattern: str = "*.log", test_name: Optional[str] = None
    ) -> List[FailureDetection]:
        log_dir = Path(log_dir)
        if not log_dir.exists():
            logger.warning(f"Log directory not found: {log_dir}")
            return []

        # sorted() ensures deterministic attempt1 → attempt2 → attempt3 order
        log_files = sorted(log_dir.glob(pattern))
        logger.info(f"Found {len(log_files)} log files in {log_dir}")

        return self.scan_logs(log_files, test_name)

    def generate_report(self, failures: List[FailureDetection]) -> Dict:
        by_severity = {}
        for severity in FailureSeverity:
            by_severity[severity.value] = [
                f for f in failures if f.severity == severity
            ]

        retryable = sum(1 for f in failures if f.is_retryable)
        non_retryable = len(failures) - retryable

        by_type = {}
        for failure in failures:
            if failure.failure_type not in by_type:
                by_type[failure.failure_type] = []
            by_type[failure.failure_type].append(failure)

        return {
            "total_failures": len(failures),
            "by_severity": {
                severity: len(failures) for severity, failures in by_severity.items()
            },
            "retryable": retryable,
            "non_retryable": non_retryable,
            "by_type": {
                ftype: len(failures) for ftype, failures in by_type.items()
            },
            "top_failures": [
                {
                    "type": ftype,
                    "count": len(failures),
                    "action": (
                        self.patterns.get(ftype, {}).get("action", "Unknown")
                        if ftype in self.patterns
                        else "Unknown action"
                    ),
                }
                for ftype, failures in sorted(
                    by_type.items(), key=lambda x: len(x[1]), reverse=True
                )[:5]
            ],
            "failures": [f.to_dict() for f in failures],
        }

    def get_rerun_candidates(self, failures: List[FailureDetection]) -> List[str]:
        retryable_failures = [f for f in failures if f.is_retryable]
        test_names = list(set(f.test_name for f in retryable_failures))
        logger.info(f"Found {len(test_names)} tests eligible for rerun")
        return test_names

    def _parse_log_timestamps(self, log_file: Path) -> Dict[str, Optional[str]]:
        """
        Parse start_time and end_time from log header/footer comments.

        Log format written by runner.py:
            # start_time: 2026-03-22T22:33:20.417008
            # end_time:   2026-03-22T22:33:20.417945

        Returns:
            Dict with 'start_time' and 'end_time' keys (None if not found)
        """
        result = {"start_time": None, "end_time": None}
        try:
            with open(log_file, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("# start_time:"):
                        result["start_time"] = line.split(":", 1)[1].strip()
                    elif line.startswith("# end_time:"):
                        result["end_time"] = line.split(":", 1)[1].strip()
        except Exception as e:
            logger.debug(f"Could not parse timestamps from {log_file}: {e}")
        return result

    def _scan_file(
        self, log_file: Path, test_name: Optional[str] = None
    ) -> List[FailureDetection]:
        failures = []

        # Parse timestamps once per file before scanning lines
        timestamps = self._parse_log_timestamps(log_file)

        try:
            with open(log_file, "r", encoding="utf-8", errors="ignore") as f:
                for line_num, line in enumerate(f, 1):
                    failure = self._match_patterns(
                        line, line_num, log_file, test_name, timestamps
                    )
                    if failure:
                        failures.append(failure)

            if failures:
                logger.debug(f"Found {len(failures)} failures in {log_file.name}")

        except Exception as e:
            logger.error(f"Error scanning log file {log_file}: {e}")

        return failures

    def _match_patterns(
        self,
        line: str,
        line_number: int,
        log_file: Path,
        test_name: Optional[str],
        timestamps: Optional[Dict] = None,
    ) -> Optional[FailureDetection]:
        line_lower = line.lower()

        for pattern_type, pattern_config in self.patterns.items():
            for keyword in pattern_config["keywords"]:
                if keyword.lower() in line_lower:
                    return FailureDetection(
                        test_name=test_name or log_file.stem,
                        failure_type=pattern_type,
                        severity=pattern_config["severity"],
                        log_file=str(log_file),
                        line_number=line_number,
                        excerpt=line.strip()[:200],
                        recommended_action=pattern_config["action"],
                        is_retryable=pattern_config["retryable"],
                        start_time=timestamps.get("start_time") if timestamps else None,
                        end_time=timestamps.get("end_time") if timestamps else None,
                    )

        return None

    def add_custom_pattern(
        self,
        pattern_name: str,
        keywords: List[str],
        severity: FailureSeverity,
        action: str,
        retryable: bool = True,
    ) -> None:
        self.patterns[pattern_name] = {
            "keywords": keywords,
            "severity": severity,
            "action": action,
            "retryable": retryable,
        }
        logger.info(f"Added custom pattern: {pattern_name}")