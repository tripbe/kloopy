"""The build options and recipes of the firmware window: choose, save, import, export."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Dict

from PyQt6.QtWidgets import QCheckBox, QInputDialog

from . import file_dialogs, firmware_builder as fb, firmware_manager as fm
from .plain_text import QMessageBox


class RecipesMixin:
    """Options and recipes, for BuildFlashDialog."""

    def options(self) -> Dict[str, fb.OptionValue]:
        out: Dict[str, fb.OptionValue] = {}
        for key, w in self._widgets.items():
            out[key] = w.isChecked() if isinstance(w, QCheckBox) else w.value()  # type: ignore[union-attr]
        return fb.normalize_options(out, self.model)

    def current_recipe(self) -> fm.Recipe:
        saved = self.cmb_recipe.currentData()
        name = saved.name if isinstance(saved, fm.Recipe) else "Custom"
        kind = self.cmb_kind.currentData() or fm.KIND_KLOOPY
        opts = {} if kind == fm.KIND_STOCK else self.options()
        recipe = fm.Recipe(name, self.model.model_id, kind, opts)
        if isinstance(saved, fm.Recipe) and recipe.normalized().recipe_id != saved.normalized().recipe_id:
            recipe.name = f"{name} (changed)"  # not what is saved under that name
        return recipe

    def _apply_recipe(self, recipe: fm.Recipe) -> None:
        self.cmb_kind.setCurrentIndex(max(0, self.cmb_kind.findData(recipe.kind)))
        if not recipe.stock:
            opts = fb.normalize_options(recipe.options, self.model)
            for opt in fb.options_for(self.model):
                w = self._widgets[opt.key]
                if isinstance(w, QCheckBox):
                    w.setChecked(bool(opts[opt.key]))
                else:
                    w.setValue(int(opts[opt.key]))  # type: ignore[union-attr]

    def _reload_recipes(self, select: str = "") -> None:
        self.cmb_recipe.blockSignals(True)
        self.cmb_recipe.clear()
        self.cmb_recipe.addItem("Current options (not saved)", None)
        for r in fm.list_recipes(self.model.model_id):
            self.cmb_recipe.addItem(r.name, r)
            if r.name == select:
                self.cmb_recipe.setCurrentIndex(self.cmb_recipe.count() - 1)
        self.cmb_recipe.blockSignals(False)
        self.btn_recipe_delete.setEnabled(isinstance(self.cmb_recipe.currentData(), fm.Recipe))

    def _recipe_chosen(self, _index: int) -> None:
        r = self.cmb_recipe.currentData()
        self.btn_recipe_delete.setEnabled(isinstance(r, fm.Recipe))
        if isinstance(r, fm.Recipe):
            self._apply_recipe(r)

    def _save_recipe(self) -> None:
        cur = self.cmb_recipe.currentData()
        name, ok = QInputDialog.getText(
            self, "Save Recipe", "Name for this recipe:", text=cur.name if isinstance(cur, fm.Recipe) else ""
        )
        if not ok or not name.strip():
            return
        r = self.current_recipe()
        r.name = name.strip()
        if not (isinstance(cur, fm.Recipe) and r.name == cur.name) and not self._may_replace(r):
            return
        path = fm.save_recipe(r)
        self._recipe_note(f"Saved recipe “{r.name}” to {path}")
        self._reload_recipes(select=r.name)

    def _may_replace(self, r: "fm.Recipe") -> bool:
        """Asks when another recipe with other options has this name already."""
        same = [o for o in fm.list_recipes(r.model_id) if o.name == r.name]
        if not same or same[0].recipe_id == r.normalized().recipe_id:
            return True
        return QMessageBox.question(
            self, "Replace Recipe", f"There is already a recipe “{r.name}” with other options. Replace it?"
        ) == QMessageBox.StandardButton.Yes

    def _delete_recipe(self) -> None:
        r = self.cmb_recipe.currentData()
        if not isinstance(r, fm.Recipe):
            return
        ans = QMessageBox.question(self, "Delete Recipe", f"Delete the recipe “{r.name}”?")
        if ans == QMessageBox.StandardButton.Yes:
            fm.delete_recipe(r)
            self._reload_recipes()

    def _import_recipe(self) -> None:
        path = file_dialogs.open_file(self, "recipe", "Import Recipe", "Kloopy recipe (*.json)")
        if not path:
            return
        try:
            r = fm.load_recipe(Path(path))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Not a Recipe", f"{path}: {exc}")
            return
        if r.model_id != self.model.model_id:
            QMessageBox.warning(
                self, "Different Product", f"This recipe is for “{r.model_id}”, not the {self.model.short_name}."
            )
            return
        if not self._may_replace(r):
            return
        fm.save_recipe(r)
        self._reload_recipes(select=r.name)
        self._apply_recipe(r)

    def _export_recipe(self) -> None:
        r = self.current_recipe()
        path, _ = file_dialogs.save_file(
            self, "recipe", "Export Recipe", fm.recipe_path(r).name, "Kloopy recipe (*.json)")
        if path:
            import json as _json

            Path(path).write_text(_json.dumps(r.to_json(), indent=2) + "\n")
            self._recipe_note(f"Exported recipe to {path}")

    def _recipe_note(self, text: str) -> None:
        self.lbl_recipe.setText(html.escape(text))
        self.lbl_recipe.show()

    def _reset_defaults(self) -> None:
        for opt in fb.options_for(self.model):
            w = self._widgets[opt.key]
            if isinstance(w, QCheckBox):
                w.setChecked(bool(opt.default))
            else:
                w.setValue(int(opt.default))  # type: ignore[union-attr]
