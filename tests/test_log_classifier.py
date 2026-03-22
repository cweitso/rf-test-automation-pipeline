"""
Unit tests for log classifier module.

Tests the log classification functionality including:
- Directory creation
- File organization
- Metadata generation
- Date-based retrieval
"""

import tempfile
from datetime import datetime
from pathlib import Path

import pytest

from pipeline.log_classifier import LogClassifier


class TestLogClassifier:
    """Test cases for LogClassifier."""

    @pytest.fixture
    def temp_dirs(self):
        """Create temporary directories for testing."""
        with tempfile.TemporaryDirectory() as raw_dir:
            with tempfile.TemporaryDirectory() as classified_dir:
                yield Path(raw_dir), Path(classified_dir)

    @pytest.fixture
    def sample_logs(self, temp_dirs):
        """Create sample log files."""
        raw_dir, _ = temp_dirs
        log_files = []

        for i in range(3):
            log_file = raw_dir / f"test_{i}.log"
            log_file.write_text(f"Test {i} output\nLine 2\nLine 3\n")
            log_files.append(log_file)

        return log_files

    def test_classifier_initialization(self, temp_dirs):
        """Test classifier initialization."""
        raw_dir, classified_dir = temp_dirs
        classifier = LogClassifier(raw_dir, classified_dir)

        assert classifier.raw_logs_dir == raw_dir
        assert classifier.classified_logs_dir == classified_dir
        assert classified_dir.exists()

    def test_classify_logs(self, temp_dirs, sample_logs):
        """Test basic log classification."""
        raw_dir, classified_dir = temp_dirs
        classifier = LogClassifier(raw_dir, classified_dir)

        test_timestamp = datetime(2024, 3, 15, 14, 30, 45)
        result_dir = classifier.classify_logs(
            product="test_product",
            test_name="test_case_1",
            log_files=sample_logs,
            test_timestamp=test_timestamp,
        )

        # Check directory structure
        assert result_dir.exists()
        assert "2024/03/15" in str(result_dir)
        assert "test_product_test_case_1" in str(result_dir)

        # Check files were copied
        for log_file in sample_logs:
            assert (result_dir / log_file.name).exists()

    def test_classify_from_directory(self, temp_dirs, sample_logs):
        """Test classification from directory."""
        raw_dir, classified_dir = temp_dirs
        classifier = LogClassifier(raw_dir, classified_dir)

        result_dir = classifier.classify_from_directory(
            product="wifi_module",
            test_name="throughput_test",
            source_dir=raw_dir,
        )

        assert result_dir is not None
        assert result_dir.exists()
        assert "wifi_module_throughput_test" in str(result_dir)

    def test_metadata_file_creation(self, temp_dirs, sample_logs):
        """Test that metadata file is created."""
        raw_dir, classified_dir = temp_dirs
        classifier = LogClassifier(raw_dir, classified_dir)

        result_dir = classifier.classify_logs(
            product="ble_chip",
            test_name="ber_test",
            log_files=sample_logs,
        )

        metadata_file = result_dir / ".metadata.txt"
        assert metadata_file.exists()

        content = metadata_file.read_text()
        assert "ble_chip" in content
        assert "ber_test" in content
        assert len(sample_logs) == 3

    def test_get_logs_by_date(self, temp_dirs, sample_logs):
        """Test retrieving logs by date."""
        raw_dir, classified_dir = temp_dirs
        classifier = LogClassifier(raw_dir, classified_dir)

        test_date = datetime(2024, 3, 15, 10, 0, 0)
        classifier.classify_logs(
            product="test_product",
            test_name="test_1",
            log_files=sample_logs,
            test_timestamp=test_date,
        )

        # Retrieve by same date
        logs = classifier.get_logs_by_date(test_date)
        assert len(logs) > 0

        # Retrieve by different date
        other_date = datetime(2024, 3, 14, 10, 0, 0)
        logs = classifier.get_logs_by_date(other_date)
        assert len(logs) == 0

    def test_get_logs_by_product(self, temp_dirs, sample_logs):
        """Test retrieving logs by product."""
        raw_dir, classified_dir = temp_dirs
        classifier = LogClassifier(raw_dir, classified_dir)

        # Classify with specific product
        classifier.classify_logs(
            product="bluetooth_chip",
            test_name="ber_test",
            log_files=sample_logs,
        )

        # Retrieve by product
        logs = classifier.get_logs_by_product("bluetooth_chip")
        assert len(logs) > 0

        # Retrieve by different product
        logs = classifier.get_logs_by_product("wifi_module")
        assert len(logs) == 0

    def test_invalid_inputs(self, temp_dirs):
        """Test validation of invalid inputs."""
        raw_dir, classified_dir = temp_dirs
        classifier = LogClassifier(raw_dir, classified_dir)

        # Empty log files list
        with pytest.raises(ValueError):
            classifier.classify_logs(
                product="test",
                test_name="test",
                log_files=[],
            )

        # Invalid product
        with pytest.raises(ValueError):
            classifier.classify_logs(
                product="",
                test_name="test",
                log_files=[],
            )

    def test_nonexistent_log_file(self, temp_dirs):
        """Test handling of nonexistent log files."""
        raw_dir, classified_dir = temp_dirs
        classifier = LogClassifier(raw_dir, classified_dir)

        nonexistent = raw_dir / "nonexistent.log"

        with pytest.raises(FileNotFoundError):
            classifier.classify_logs(
                product="test",
                test_name="test",
                log_files=[nonexistent],
            )
