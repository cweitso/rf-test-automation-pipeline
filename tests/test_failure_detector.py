"""
Unit tests for failure detector module.

Tests the failure detection functionality including:
- Pattern matching
- Failure classification
- Severity assessment
- Report generation
"""

import tempfile
from pathlib import Path

import pytest

from pipeline.failure_detector import FailureDetector, FailureSeverity


class TestFailureDetector:
    """Test cases for FailureDetector."""

    @pytest.fixture
    def temp_log_dir(self):
        """Create temporary log directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            yield Path(tmpdir)

    @pytest.fixture
    def detector(self, temp_log_dir):
        """Create detector instance."""
        return FailureDetector(log_dir=temp_log_dir)

    def test_detector_initialization(self, detector):
        """Test detector initialization."""
        assert detector.log_dir is not None
        assert len(detector.patterns) > 0
        assert "TIMEOUT" in detector.patterns
        assert "CONNECTION_LOST" in detector.patterns

    def test_pattern_matching_timeout(self, detector, temp_log_dir):
        """Test detection of timeout failures."""
        log_file = temp_log_dir / "test.log"
        log_file.write_text(
            "Test started\n"
            "Running test case\n"
            "ERROR: Test timed out after 300s\n"
            "Test failed\n"
        )

        failures = detector.scan_logs([log_file], "test_case")

        assert len(failures) > 0
        assert failures[0].failure_type == "TIMEOUT"
        assert failures[0].severity == FailureSeverity.HIGH
        assert failures[0].is_retryable is True

    def test_pattern_matching_connection_lost(self, detector, temp_log_dir):
        """Test detection of connection lost failures."""
        log_file = temp_log_dir / "test.log"
        log_file.write_text(
            "Test started\n"
            "Establishing connection\n"
            "Connection lost unexpectedly\n"
            "Test aborted\n"
        )

        failures = detector.scan_logs([log_file], "connection_test")

        assert len(failures) > 0
        assert failures[0].failure_type == "CONNECTION_LOST"
        assert failures[0].severity == FailureSeverity.CRITICAL
        assert failures[0].is_retryable is True

    def test_pattern_matching_assertion(self, detector, temp_log_dir):
        """Test detection of carrier drift failures."""
        log_file = temp_log_dir / "test.log"
        log_file.write_text(
            "Test started\n"
            "Measuring preamble frequency\n"
            "ERROR: Carrier frequency drift exceeded limit\n"
            "Test failed\n"
        )

        failures = detector.scan_logs([log_file], "drift_test")

        assert len(failures) > 0
        assert failures[0].failure_type == "CARRIER_DRIFT"
        assert failures[0].severity == FailureSeverity.HIGH
        assert failures[0].is_retryable is True

    def test_multiple_failures_in_file(self, detector, temp_log_dir):
        """Test detection of multiple failures in single file."""
        log_file = temp_log_dir / "test.log"
        log_file.write_text(
            "Test 1: timed out\n"
            "Test 2: connection lost\n"
            "Test 3: carrier frequency drift exceeded limit\n"
        )

        failures = detector.scan_logs([log_file])

        assert len(failures) >= 3

    def test_scan_directory(self, detector, temp_log_dir):
        """Test scanning directory of log files."""
        # Create multiple log files
        for i in range(3):
            log_file = temp_log_dir / f"test_{i}.log"
            log_file.write_text(f"Test {i}\nError: timeout\n")

        failures = detector.scan_directory(temp_log_dir)

        assert len(failures) >= 3
        assert all(f.failure_type == "TIMEOUT" for f in failures)

    def test_generate_report(self, detector, temp_log_dir):
        """Test failure report generation."""
        log_file = temp_log_dir / "test.log"
        log_file.write_text("Error: timeout\nError: connection lost\n")

        failures = detector.scan_logs([log_file])
        report = detector.generate_report(failures)

        assert report["total_failures"] == 2
        assert "by_severity" in report
        assert "by_type" in report
        assert "retryable" in report
        assert report["retryable"] >= 1

    def test_get_rerun_candidates(self, detector, temp_log_dir):
        """Test identification of rerun candidates."""
        log_file = temp_log_dir / "test.log"
        log_file.write_text("Error: timeout\n")

        failures = detector.scan_logs([log_file], "test_case")
        rerun_tests = detector.get_rerun_candidates(failures)

        # Only retryable failures should be included
        assert len(rerun_tests) > 0

    def test_custom_pattern_addition(self, detector):
        """Test adding custom failure patterns."""
        detector.add_custom_pattern(
            pattern_name="CUSTOM_ERROR",
            keywords=["custom error", "special failure"],
            severity=FailureSeverity.MEDIUM,
            action="Check custom handler",
            retryable=True,
        )

        assert "CUSTOM_ERROR" in detector.patterns
        assert "custom error" in detector.patterns["CUSTOM_ERROR"]["keywords"]

    def test_custom_pattern_matching(self, detector, temp_log_dir):
        """Test detection with custom patterns."""
        detector.add_custom_pattern(
            pattern_name="CUSTOM_ERROR",
            keywords=["special failure"],
            severity=FailureSeverity.LOW,
            action="Check custom handler",
            retryable=True,
        )

        log_file = temp_log_dir / "test.log"
        log_file.write_text("Test output\nspecial failure detected\n")

        failures = detector.scan_logs([log_file])

        assert len(failures) > 0
        assert failures[0].failure_type == "CUSTOM_ERROR"

    def test_empty_log_file(self, detector, temp_log_dir):
        """Test handling of empty log files."""
        log_file = temp_log_dir / "empty.log"
        log_file.write_text("")

        failures = detector.scan_logs([log_file])

        assert len(failures) == 0

    def test_nonexistent_log_file(self, detector, temp_log_dir):
        """Test handling of nonexistent log files."""
        nonexistent = temp_log_dir / "nonexistent.log"

        failures = detector.scan_logs([nonexistent])

        # Should handle gracefully, not raise exception
        assert isinstance(failures, list)

    def test_case_insensitive_matching(self, detector, temp_log_dir):
        """Test that pattern matching is case-insensitive."""
        log_file = temp_log_dir / "test.log"
        log_file.write_text("TIMEOUT error detected\n")

        failures = detector.scan_logs([log_file])

        assert len(failures) > 0
        assert failures[0].failure_type == "TIMEOUT"
