#!/usr/bin/env python3
"""
RF Test Automation Pipeline - Main CLI Entry Point

A comprehensive hardware test automation framework with:
- Configurable test suite execution
- Automatic failure detection and classification
- Intelligent retry logic for flaky tests
- Structured log organization
- Professional report generation with email notifications

Usage:
    python main.py run --suite bluetooth_ber --config config/settings.yaml
    python main.py classify --log-dir ./raw_logs --product bluetooth_chip
    python main.py detect --log-dir ./classified_logs
    python main.py report --results-dir ./results
"""

import argparse
import json
import logging
import sys
from pathlib import Path

from pipeline.config_loader import ConfigLoader
from pipeline.failure_detector import FailureDetector
from pipeline.log_classifier import LogClassifier
from pipeline.notifier import EmailNotifier
from pipeline.report_generator import ReportGenerator
from pipeline.runner import TestRunner


def setup_logging(log_level: str = "INFO") -> None:
    """Configure logging for the pipeline."""
    logging.basicConfig(
        level=getattr(logging, log_level),
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler("pipeline.log"),
        ],
    )


def cmd_run(args: argparse.Namespace) -> int:
    """Execute test suite."""
    try:
        settings = ConfigLoader.load_settings(Path(args.config))
        pipeline_cfg = settings.get("pipeline", {})

        suites_path = Path(args.config).parent / "test_suites.yaml"
        test_suites = ConfigLoader.load_test_suites(suites_path)
        suite_cfg = ConfigLoader.get_test_suite(test_suites, args.suite)
        suite_product = suite_cfg.get("product", "your_product")

        runner = TestRunner(
            config_path=suites_path,
            log_dir=Path(pipeline_cfg.get("log_dir", "./logs")),
            dry_run=args.dry_run,
            max_retries=int(args.max_retries),
        )

        results = runner.run_suite(args.suite)
        summary = runner.get_summary()

        results_file = (
            Path(pipeline_cfg.get("results_dir", "./results"))
            / f"{args.suite}_{summary['timestamp']}.json"
        )
        runner.save_results(results_file)

        report_gen = ReportGenerator(
            Path(pipeline_cfg.get("reports_dir", "./reports"))
        )

        md_file = results_file.parent / f"{args.suite}_report.md"
        report_gen.generate_markdown_report(
            results=results,
            suite_name=args.suite,
            summary=summary,
            output_file=md_file,
        )

        if pipeline_cfg.get("reporting", {}).get("html_report", False):
            html_file = results_file.parent / f"{args.suite}_report.html"
            report_gen.generate_html_report(
                results=results,
                suite_name=args.suite,
                summary=summary,
                output_file=html_file,
            )

        print(f"\n✓ Test suite '{args.suite}' completed")
        print(f"  Logs:    {runner.log_dir}/")
        print(f"  Results: {results_file}")
        print(f"  Report:  {md_file}")
        print(f"  Summary: {summary['passed']}/{summary['total_tests']} passed "
              f"({summary['pass_rate']:.1f}%)")
        print(f"\n  → Next step: classify logs")
        print(f"    python main.py classify --log-dir {runner.log_dir} "
              f"--product {suite_product} --test {args.suite}")

        return 0 if summary["failed"] == 0 else 1

    except Exception as e:
        logging.error(f"Error running test suite: {e}")
        return 1


def cmd_classify(args: argparse.Namespace) -> int:
    """Classify test logs."""
    try:
        classifier = LogClassifier(
            raw_logs_dir=Path(args.log_dir),
            classified_logs_dir=Path(args.classified_dir),
        )

        classified_dir = classifier.classify_from_directory(
            product=args.product,
            test_name=args.test,
            source_dir=Path(args.log_dir),
            pattern=args.pattern,
        )

        if classified_dir:
            print(f"\n✓ Logs classified successfully")
            print(f"  Product: {args.product}")
            print(f"  Test:    {args.test}")
            print(f"  Output:  {classified_dir}")
            print(f"\n  → Next step: detect failures")
            print(f"    python main.py detect --log-dir {classified_dir} "
                  f"--output ./results/failure_report.json")
            return 0
        else:
            print("No logs found to classify")
            return 1

    except Exception as e:
        logging.error(f"Error classifying logs: {e}")
        return 1


def cmd_detect(args: argparse.Namespace) -> int:
    """Detect failures in logs."""
    try:
        detector = FailureDetector(log_dir=Path(args.log_dir))

        failures = detector.scan_directory(
            log_dir=Path(args.log_dir),
            pattern=args.pattern,
        )

        report = detector.generate_report(failures)

        report_file = Path(args.output) if args.output else None
        if report_file:
            report_file.parent.mkdir(parents=True, exist_ok=True)
            with open(report_file, "w") as f:
                json.dump(report, f, indent=2)

        print(f"\n✓ Failure detection complete")
        print(f"  Total failures: {report['total_failures']}")
        print(f"  By severity: {report['by_severity']}")
        print(f"  Retryable: {report['retryable']}")

        if report_file:
            print(f"  Report:    {report_file}")

        rerun_tests = detector.get_rerun_candidates(failures)
        if rerun_tests:
            print(f"  Rerun:     {', '.join(rerun_tests)}")

        print(f"\n  → Next step: generate reports")
        print(f"    python main.py report --results-dir ./results --reports-dir ./reports")

        # Email notification on failures
        settings = ConfigLoader.load_settings(Path("config/settings.yaml"))
        email_cfg = settings.get("email", {})

        if email_cfg.get("enabled") and report["total_failures"] > 0:
            notifier = EmailNotifier(
                smtp_server=email_cfg.get("smtp_server", "smtp.gmail.com"),
                smtp_port=email_cfg.get("smtp_port", 587),
                use_tls=email_cfg.get("use_tls", True),
            )
            notifier.send_failure_notification(
                recipients=email_cfg.get("recipients", {}).get("on_failure", []),
                suite_name=args.log_dir,
                failure_summary=report,
                failures=[f.to_dict() for f in failures],  # FailureDetection → dict
            )

        return 0

    except Exception as e:
        logging.error(f"Error detecting failures: {e}")
        return 1


def cmd_report(args: argparse.Namespace) -> int:
    """Generate test reports from existing results."""
    try:
        results_dir = Path(args.results_dir)

        if args.results_file:
            results_file = Path(args.results_file)
        else:
            json_files = [
                f for f in results_dir.glob("*.json")
                if "failure_report" not in f.name
            ]
            if not json_files:
                print(f"Error: No results JSON found in {results_dir}/")
                print(f"  Hint: run 'python main.py run --suite <name> --dry-run' first")
                return 1
            results_file = max(json_files, key=lambda f: f.stat().st_mtime)
            print(f"  Auto-detected: {results_file.name}")

        if not results_file.exists():
            print(f"Error: Results file not found: {results_file}")
            return 1

        with open(results_file, "r") as f:
            results_data = json.load(f)

        summary = results_data.get("summary", {})
        suite_name = results_file.stem.split("_2")[0]

        from pipeline.runner import TestResult
        result_objects = []
        for r in results_data.get("results", []):
            result_objects.append(TestResult(
                test_name=r.get("test_name", "Unknown"),
                suite_name=r.get("suite_name", suite_name),
                product=r.get("product", "unknown"),
                status=r.get("status", "UNKNOWN"),
                duration=r.get("duration", 0.0),
                start_time=r.get("start_time", ""),
                end_time=r.get("end_time", ""),
                retry_count=r.get("retry_count", 0),
                error_message=r.get("error_message"),
                stdout=r.get("stdout"),
                stderr=r.get("stderr"),
            ))

        reports_dir = Path(args.reports_dir)
        report_gen = ReportGenerator(reports_dir)

        md_file = reports_dir / f"{suite_name}_report.md"
        report_gen.generate_markdown_report(
            results=result_objects,
            suite_name=suite_name,
            summary=summary,
            output_file=md_file,
        )

        html_file = reports_dir / f"{suite_name}_report.html"
        report_gen.generate_html_report(
            results=result_objects,
            suite_name=suite_name,
            summary=summary,
            output_file=html_file,
        )

        print(f"\n✓ Reports generated successfully")
        print(f"  Source:   {results_file}")
        print(f"  Markdown: {md_file}")
        print(f"  HTML:     {html_file}")

        # Email completion notification
        settings = ConfigLoader.load_settings(Path("config/settings.yaml"))
        email_cfg = settings.get("email", {})

        if email_cfg.get("enabled"):
            notifier = EmailNotifier(
                smtp_server=email_cfg.get("smtp_server", "smtp.gmail.com"),
                smtp_port=email_cfg.get("smtp_port", 587),
                use_tls=email_cfg.get("use_tls", True),
            )
            notifier.send_completion_notification(
                recipients=email_cfg.get("recipients", {}).get("on_completion", []),
                suite_name=suite_name,
                summary=summary,
                report_file=md_file,
            )

        return 0

    except Exception as e:
        logging.error(f"Error generating reports: {e}")
        return 1


def main() -> int:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="RF Test Automation Pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )

    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging level (default: INFO)",
    )

    subparsers = parser.add_subparsers(dest="command", help="Command to execute")

    run_parser = subparsers.add_parser("run", help="Run test suite")
    run_parser.add_argument("--suite", required=True, help="Test suite name to execute")
    run_parser.add_argument("--config", default="config/settings.yaml",
        help="Path to settings config (default: config/settings.yaml)")
    run_parser.add_argument("--dry-run", action="store_true",
        help="Simulate execution without running tests")
    run_parser.add_argument("--max-retries", type=int, default=3,
        help="Maximum retry attempts per test (default: 3)")
    run_parser.set_defaults(func=cmd_run)

    classify_parser = subparsers.add_parser("classify", help="Classify test logs")
    classify_parser.add_argument("--log-dir", required=True,
        help="Directory containing raw logs")
    classify_parser.add_argument("--product", required=True, help="Product identifier")
    classify_parser.add_argument("--test", required=True, help="Test name")
    classify_parser.add_argument("--classified-dir", default="./classified_logs",
        help="Output directory for classified logs (default: ./classified_logs)")
    classify_parser.add_argument("--pattern", default="*.log",
        help="Glob pattern for log files (default: *.log)")
    classify_parser.set_defaults(func=cmd_classify)

    detect_parser = subparsers.add_parser("detect", help="Detect failures in logs")
    detect_parser.add_argument("--log-dir", required=True,
        help="Directory containing logs to analyze")
    detect_parser.add_argument("--pattern", default="*.log",
        help="Glob pattern for log files (default: *.log)")
    detect_parser.add_argument("--output", help="Output file for failure report (optional)")
    detect_parser.set_defaults(func=cmd_detect)

    report_parser = subparsers.add_parser("report", help="Generate reports")
    report_parser.add_argument("--results-file", default=None,
        help="Specific results JSON file (auto-discovers latest if omitted)")
    report_parser.add_argument("--results-dir", default="./results",
        help="Directory to search for results JSON (default: ./results)")
    report_parser.add_argument("--reports-dir", default="./reports",
        help="Output directory for reports (default: ./reports)")
    report_parser.set_defaults(func=cmd_report)

    args = parser.parse_args()
    setup_logging(args.log_level)

    if hasattr(args, "func"):
        return args.func(args)
    else:
        parser.print_help()
        return 0


if __name__ == "__main__":
    sys.exit(main())