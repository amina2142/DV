"""The last model run, kept in memory (one user, one run), like report_store.py.

Holds the result shown on the page and the held-out predictions for the CSV export.
It is cleared when a new file is uploaded: a result belongs to the dataset it was trained on.
"""


class ModelStore:
    def __init__(self):
        self.clear()

    def clear(self):
        self.result = None
        self.predictions = None

    def set(self, outcome):
        self.result, self.predictions = outcome.result, outcome.predictions


last_run = ModelStore()      # the single shared instance used by the routes
