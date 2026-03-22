"""
Configuration loader for RF Test Automation Pipeline.

Handles loading and parsing YAML configuration files for test suites and pipeline settings.
Provides validation and merging of default/custom configurations.
"""

import logging
from pathlib import Path
from typing import Any, Dict

import yaml

logger = logging.getLogger(__name__)


class ConfigLoader:
    """Loads and validates YAML configuration files."""

    @staticmethod
    def load_test_suites(config_path: Path) -> Dict[str, Any]:
        """
        Load test suite definitions from YAML file.

        Args:
            config_path: Path to test_suites.yaml file

        Returns:
            Dictionary containing test suite definitions

        Raises:
            FileNotFoundError: If config file doesn't exist
            yaml.YAMLError: If YAML parsing fails
        """
        if not config_path.exists():
            raise FileNotFoundError(f"Test suite config not found: {config_path}")

        logger.info(f"Loading test suites from {config_path}")
        with open(config_path, "r") as f:
            config = yaml.safe_load(f)

        if not config or "test_suites" not in config:
            raise ValueError("Invalid test suite config: missing 'test_suites' key")

        logger.debug(f"Loaded {len(config['test_suites'])} test suites")
        return config["test_suites"]

    @staticmethod
    def load_settings(config_path: Path) -> Dict[str, Any]:
        """
        Load pipeline settings from YAML file.

        Args:
            config_path: Path to settings.yaml file

        Returns:
            Dictionary containing pipeline settings

        Raises:
            FileNotFoundError: If config file doesn't exist
            yaml.YAMLError: If YAML parsing fails
        """
        if not config_path.exists():
            raise FileNotFoundError(f"Settings config not found: {config_path}")

        logger.info(f"Loading settings from {config_path}")
        with open(config_path, "r") as f:
            config = yaml.safe_load(f)

        if not config:
            raise ValueError("Invalid settings config: empty file")

        logger.debug("Settings loaded successfully")
        return config

    @staticmethod
    def get_test_suite(suites: Dict[str, Any], suite_name: str) -> Dict[str, Any]:
        """
        Retrieve a specific test suite by name.

        Args:
            suites: Dictionary of all test suites
            suite_name: Name of test suite to retrieve

        Returns:
            Test suite configuration

        Raises:
            KeyError: If test suite not found
        """
        if suite_name not in suites:
            available = ", ".join(suites.keys())
            raise KeyError(f"Test suite '{suite_name}' not found. Available: {available}")

        return suites[suite_name]

    @staticmethod
    def validate_test_suite(suite: Dict[str, Any]) -> bool:
        """
        Validate test suite structure.

        Args:
            suite: Test suite configuration to validate

        Returns:
            True if valid, raises exception otherwise

        Raises:
            ValueError: If suite structure is invalid
        """
        required_fields = ["name", "description", "product", "tests"]
        for field in required_fields:
            if field not in suite:
                raise ValueError(f"Test suite missing required field: {field}")

        if not isinstance(suite["tests"], list) or len(suite["tests"]) == 0:
            raise ValueError("Test suite must contain at least one test")

        for i, test in enumerate(suite["tests"]):
            test_required = ["name", "description", "command"]
            for field in test_required:
                if field not in test:
                    raise ValueError(f"Test {i} missing required field: {field}")

        logger.debug("Test suite validation passed")
        return True
