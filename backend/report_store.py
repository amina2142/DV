"""The report: an ordered list of chart specs, kept in memory (like the dataset).

Each entry is a cleaned chart spec (see nl_chart/spec.py). Only the settings are kept,
never the data, so a chart is drawn again from the current dataset every time.
Session 5 (Report Builder) will save this list as JSON and load it back.
"""
import copy

from backend.data_io import DataError
from backend.nl_chart.validator import validate_spec

MAX_CHARTS = 24      # a report with more charts than this is hard to read


class ReportStore:
    def __init__(self):
        self.charts = []

    def clear(self):
        self.charts = []

    def list(self):
        """A copy of the specs, so callers cannot change the report by accident."""
        return copy.deepcopy(self.charts)

    @staticmethod
    def _check(spec, columns):
        """Validate against the current columns; return the cleaned spec or raise DataError."""
        result = validate_spec(spec, columns)
        if not result["ok"]:
            raise DataError(result["message"])
        return result["spec"]

    def _check_index(self, index):
        if not isinstance(index, int) or not 0 <= index < len(self.charts):
            raise DataError("That chart is no longer in the report.")

    def add(self, spec, columns):
        """Add a chart at the end. Returns the new number of charts."""
        clean = self._check(spec, columns)
        if len(self.charts) >= MAX_CHARTS:
            raise DataError(f"A report can hold at most {MAX_CHARTS} charts. Remove one first.")
        self.charts.append(clean)
        return len(self.charts)

    def replace(self, index, spec, columns):
        self._check_index(index)
        self.charts[index] = self._check(spec, columns)

    def remove(self, index):
        self._check_index(index)
        del self.charts[index]

    def move(self, index, direction):
        """Move one chart up (earlier) or down (later). Moving past the ends does nothing."""
        self._check_index(index)
        if direction not in ("up", "down"):
            raise DataError("Direction must be 'up' or 'down'.")
        other = index - 1 if direction == "up" else index + 1
        if 0 <= other < len(self.charts):
            self.charts[index], self.charts[other] = self.charts[other], self.charts[index]


report = ReportStore()      # the single shared instance used by the routes
