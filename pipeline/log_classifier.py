"""
Log classification engine for RF Test Automation Pipeline.

Inspired by production automation pipelines, this module classifies raw test logs
by organizing them into structured directory hierarchies based on:
- Date (YYYY/MM/DD)
- Product identifier
- Test name
- Execution timestamp

This enables efficient log searching and daily analysis workflows.
"""

import logging
import shutil
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class LogClassifier:
    """Organizes and classifies test logs into structured directory hierarchy."""

    # Directory structure: {year}/{month}/{day}/{product}_{test}_{timestamp}/
    DIR_TEMPLATE = "{year:04d}/{month:02d}/{day:02d}/{product}_{test}_{timestamp}"

    def __init__(self, raw_logs_dir: Path, classified_logs_dir: Path):
        """
        Initialize log classifier.

        Args:
            raw_logs_dir: Directory containing raw test logs
            classified_logs_dir: Output directory for classified logs
        """
        self.raw_logs_dir = Path(raw_logs_dir)
        self.classified_logs_dir = Path(classified_logs_dir)

        self.classified_logs_dir.mkdir(parents=True, exist_ok=True)
        logger.info(
            f"LogClassifier initialized: {raw_logs_dir} -> {classified_logs_dir}"
        )

    def classify_logs(
        self,
        product: str,
        test_name: str,
        log_files: List[Path],
        test_timestamp: Optional[datetime] = None,
    ) -> Path:
        """
        Classify and organize log files into structured directory.

        Args:
            product: Product identifier (e.g., 'bluetooth_chip', 'wifi_module')
            test_name: Test name (e.g., 'BER_2M_0dBm')
            log_files: List of log file paths to classify
            test_timestamp: Timestamp of test execution (defaults to now)

        Returns:
            Path to created classification directory

        Raises:
            ValueError: If inputs are invalid
            FileNotFoundError: If source log files don't exist
        """
        if not log_files:
            raise ValueError("No log files provided for classification")

        if test_timestamp is None:
            test_timestamp = datetime.now()

        # Validate inputs
        self._validate_inputs(product, test_name, log_files)

        # Create classification directory path
        classified_dir = self._create_classification_path(
            product=product,
            test_name=test_name,
            test_timestamp=test_timestamp,
        )

        logger.info(
            f"Classifying {len(log_files)} logs for {product}::{test_name} "
            f"into {classified_dir}"
        )

        # Copy and organize log files
        for log_file in log_files:
            dest_file = classified_dir / log_file.name
            shutil.copy2(log_file, dest_file)
            logger.debug(f"Copied {log_file.name} to {classified_dir}")

        # Create metadata file
        self._create_metadata_file(
            classified_dir, product, test_name, test_timestamp, log_files
        )

        logger.info(f"Classification complete: {classified_dir}")
        return classified_dir

    def classify_from_directory(
        self,
        product: str,
        test_name: str,
        source_dir: Path,
        pattern: str = "*.log",
        test_timestamp: Optional[datetime] = None,
    ) -> Path:
        """
        Classify all matching logs in a directory.

        Args:
            product: Product identifier
            test_name: Test name
            source_dir: Directory containing logs to classify
            pattern: Glob pattern for log files (default: *.log)
            test_timestamp: Timestamp of test execution (defaults to now)

        Returns:
            Path to created classification directory
        """
        source_dir = Path(source_dir)
        if not source_dir.exists():
            raise FileNotFoundError(f"Source directory not found: {source_dir}")

        # Find matching log files
        log_files = list(source_dir.glob(pattern))
        if not log_files:
            logger.warning(f"No log files matching '{pattern}' found in {source_dir}")
            return None

        logger.info(f"Found {len(log_files)} log files matching '{pattern}'")
        return self.classify_logs(
            product=product,
            test_name=test_name,
            log_files=log_files,
            test_timestamp=test_timestamp,
        )

    def get_logs_by_date(self, date: datetime) -> Dict[str, List[Path]]:
        """
        Retrieve all classified logs for a specific date.

        Args:
            date: Date to query (uses year/month/day)

        Returns:
            Dictionary mapping test identifiers to log file paths
        """
        date_dir = (
            self.classified_logs_dir
            / f"{date.year:04d}/{date.month:02d}/{date.day:02d}"
        )

        if not date_dir.exists():
            logger.info(f"No logs found for date {date.date()}")
            return {}

        logs_by_test = {}
        for test_dir in date_dir.iterdir():
            if test_dir.is_dir():
                log_files = list(test_dir.glob("*.log"))
                if log_files:
                    logs_by_test[test_dir.name] = log_files

        logger.info(f"Found {len(logs_by_test)} test directories for {date.date()}")
        return logs_by_test

    def get_logs_by_product(self, product: str) -> Dict[str, List[Path]]:
        """
        Retrieve all classified logs for a specific product.

        Args:
            product: Product identifier

        Returns:
            Dictionary mapping test identifiers to log file paths
        """
        logs_by_test = {}

        # Recursively search for directories matching product
        for test_dir in self.classified_logs_dir.rglob("*/"):
            if test_dir.name.startswith(f"{product}_"):
                log_files = list(test_dir.glob("*.log"))
                if log_files:
                    logs_by_test[test_dir.name] = log_files

        logger.info(f"Found {len(logs_by_test)} test directories for product '{product}'")
        return logs_by_test

    def _create_classification_path(
        self, product: str, test_name: str, test_timestamp: datetime
    ) -> Path:
        """
        Create and return classification directory path.

        Args:
            product: Product identifier
            test_name: Test name
            test_timestamp: Test execution timestamp

        Returns:
            Path object for classification directory
        """
        # Create timestamp string (HHMMss)
        timestamp_str = test_timestamp.strftime("%H%M%S")

        # Format directory path using template
        dir_path = self.DIR_TEMPLATE.format(
            year=test_timestamp.year,
            month=test_timestamp.month,
            day=test_timestamp.day,
            product=product,
            test=test_name,
            timestamp=timestamp_str,
        )

        classified_dir = self.classified_logs_dir / dir_path
        classified_dir.mkdir(parents=True, exist_ok=True)

        return classified_dir

    def _create_metadata_file(
        self,
        classified_dir: Path,
        product: str,
        test_name: str,
        test_timestamp: datetime,
        log_files: List[Path],
    ) -> None:
        """
        Create metadata file describing classification.

        Args:
            classified_dir: Classification directory
            product: Product identifier
            test_name: Test name
            test_timestamp: Test execution timestamp
            log_files: List of classified log files
        """
        metadata_file = classified_dir / ".metadata.txt"

        metadata_content = f"""Classification Metadata
=======================
Product: {product}
Test: {test_name}
Timestamp: {test_timestamp.isoformat()}
Classification Date: {datetime.now().isoformat()}

Files ({len(log_files)}):
"""

        for log_file in log_files:
            metadata_content += f"  - {log_file.name}\n"

        with open(metadata_file, "w") as f:
            f.write(metadata_content)

        logger.debug(f"Created metadata file: {metadata_file}")

    def _validate_inputs(
        self, product: str, test_name: str, log_files: List[Path]
    ) -> None:
        """
        Validate classification inputs.

        Args:
            product: Product identifier
            test_name: Test name
            log_files: List of log file paths

        Raises:
            ValueError: If inputs are invalid
            FileNotFoundError: If log files don't exist
        """
        # Validate product and test name format
        if not product or not isinstance(product, str):
            raise ValueError("Product must be a non-empty string")

        if not test_name or not isinstance(test_name, str):
            raise ValueError("Test name must be a non-empty string")

        # Validate that all log files exist
        for log_file in log_files:
            log_file = Path(log_file)
            if not log_file.exists():
                raise FileNotFoundError(f"Log file not found: {log_file}")
