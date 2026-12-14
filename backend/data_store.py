"""Holds the loaded dataset in memory (one user, one dataset at a time).

Two versions are kept apart:
  original  - exactly what was imported (only type corrections from the import page)
  cleaned   - original + the list of cleaning steps in `ops`

Undo works by replaying the remaining steps on the original, so any step can be removed
(as long as the later steps still make sense without it).
"""
from backend import cleaning
from backend.data_io import DataError
from backend.data_io import load_file
from backend.data_io import convert_series, prepare_types, TYPES


class DatasetStore:
    def __init__(self):
        self.reset()

    def reset(self):
        self.meta = None
        self.original = self.cleaned = None
        self.original_types = {}
        self.cleaned_types = {}
        self.ops = []              # [{id, op, params, description}]
        self._next_id = 1

    @property
    def loaded(self):
        return self.original is not None

    def require(self):
        if not self.loaded:
            raise DataError("No dataset is loaded. Go to Data Import first.")

    # ---- loading ----------------------------------------------------------
    def load(self, content, filename):
        df, meta = load_file(content, filename)      # raises DataError before we touch state
        df, types = prepare_types(df)
        self.reset()
        self.meta = meta
        self.original, self.original_types = df, types
        self.cleaned, self.cleaned_types = df.copy(), dict(types)

    def info(self):
        if not self.loaded:
            return {"loaded": False}
        return {
            "loaded": True, **self.meta,
            "rows": len(self.cleaned), "columns": self.cleaned.shape[1],
            "original_rows": len(self.original), "original_columns": self.original.shape[1],
            "steps": len(self.ops),
        }

    def view(self, which):
        """(DataFrame, types) of 'original' or 'cleaned'."""
        self.require()
        if which == "original":
            return self.original, self.original_types
        if which == "cleaned":
            return self.cleaned, self.cleaned_types
        raise DataError("View must be 'original' or 'cleaned'.")

    # ---- type correction at import ---------------------------------------
    def set_original_type(self, column, to):
        """Correct a column's type on the original data. Cleaning steps are reset."""
        self.require()
        if column not in self.original.columns:
            raise DataError(f"Column '{column}' does not exist.")
        if to not in TYPES:
            raise DataError("Unknown type.")
        new, invalid = convert_series(self.original[column], to)
        original = self.original.copy()
        original[column] = new
        self.original = original
        self.original_types = {**self.original_types, column: to}
        had_steps = bool(self.ops)
        self.cleaned, self.cleaned_types = original.copy(), dict(self.original_types)
        self.ops = []
        return {"invalid": invalid, "cleaning_reset": had_steps}

    # ---- cleaning ----------------------------------------------------------
    def preview(self, op, params):
        """Describe what a step would do, without doing it."""
        self.require()
        return cleaning.apply_op(self.cleaned, self.cleaned_types, op, params)[2]

    def apply(self, op, params):
        self.require()
        df, types, text = cleaning.apply_op(self.cleaned, self.cleaned_types, op, params)
        self.cleaned, self.cleaned_types = df, types
        entry = {"id": self._next_id, "op": op, "params": params, "description": text}
        self._next_id += 1
        self.ops.append(entry)
        return self._public(entry)

    def undo(self, step_id):
        self.require()
        if not any(e["id"] == step_id for e in self.ops):
            raise DataError("That step no longer exists.")
        remaining = [e for e in self.ops if e["id"] != step_id]
        df, types, rebuilt = self.original.copy(), dict(self.original_types), []
        try:
            for e in remaining:
                df, types, text = cleaning.apply_op(df, types, e["op"], e["params"])
                rebuilt.append({**e, "description": text})
        except DataError as err:
            raise DataError("This step cannot be undone because a later step depends on it "
                            f"({err}) Undo the later steps first.")
        self.cleaned, self.cleaned_types, self.ops = df, types, rebuilt

    def log(self):
        self.require()
        return [self._public(e) for e in self.ops]

    @staticmethod
    def _public(entry):
        return {"id": entry["id"], "op": entry["op"], "description": entry["description"]}

    # ---- export --------------------------------------------------------------
    def export_csv(self, which):
        df, _ = self.view(which)
        return df.to_csv(index=False).encode("utf-8-sig")


store = DatasetStore()      # the single shared instance used by the routes
