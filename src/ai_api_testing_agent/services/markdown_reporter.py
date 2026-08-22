"""Render Markdown exclusively from the canonical report model."""

from ai_api_testing_agent.domain.models.reporting import CanonicalTestReport


class MarkdownReportRenderer:
    def render(self, report: CanonicalTestReport) -> str:
        summary = report.summary
        lines = [
            "# API Test Run",
            "",
            f"Overall status: **{report.status.value}**",
            "",
            "## Summary",
            "",
            "| Metric | Result |",
            "|---|---:|",
            f"| Total Tests | {summary.total_tests} |",
            f"| Passed | {summary.passed} |",
            f"| Failed | {summary.failed} |",
            f"| Blocked | {summary.blocked} |",
            f"| Skipped | {summary.skipped} |",
            f"| Execution Errors | {summary.execution_errors} |",
            f"| Validation Errors | {summary.validation_errors} |",
            "",
            "## Target",
            "",
            f"`{self._inline(report.target_origin)}`",
            "",
            "## Results",
            "",
        ]
        if not report.results:
            lines.extend(["No tests were available for this run.", ""])
        for result in report.results:
            actual_status = result.actual_status_code or "N/A"
            lines.extend(
                [
                    f"### {self._inline(result.method.value)} {self._inline(result.relative_path)}",
                    "",
                    f"Status: **{result.validation_status.value}**",
                    "",
                    "Expected: " + ", ".join(f"`{code}`" for code in result.expected_status_codes),
                    f"Actual: `{actual_status}`",
                    "",
                ]
            )
            if result.failure_reasons:
                lines.extend(["Reasons:", ""])
                lines.extend(f"- {self._inline(reason)}" for reason in result.failure_reasons)
                lines.append("")
            if result.response_excerpt:
                lines.extend(["Response excerpt:", ""])
                lines.extend(f"    {line}" for line in result.response_excerpt.splitlines())
                lines.append("")
        warnings = [warning for result in report.results for warning in result.safety_warnings]
        lines.extend(["## Security Warnings", ""])
        lines.extend(
            [*(f"- {self._inline(warning)}" for warning in warnings), ""]
            if warnings
            else ["None reported.", ""]
        )
        return "\n".join(lines)

    @staticmethod
    def _inline(value: str) -> str:
        return value.replace("\\", "\\\\").replace("`", "\\`").replace("\n", " ").replace("\r", " ")
