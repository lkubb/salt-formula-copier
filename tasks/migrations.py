"""
Migrations between template versions.

Invoked by the ``_migrations`` entry in ``copier.yml`` in both the
``before`` and ``after`` stages of ``copier update``.
"""

import re
from collections.abc import Mapping

from task_helpers.migrate import migration, run_migrations, status, traverse

# Render-time defaults the removed `extra_config` meta key applied, which
# depended on whether the described value was a non-empty mapping.
LEGACY_HEADER = ["", "### More configuration"]
LEGACY_FOOTER = ["###", ""]
LEGACY_HEADER_EMPTY = ["### Possible configuration"]
LEGACY_FOOTER_EMPTY = ["###"]


def _migrate_description_meta(descs, settings):
    """
    Rewrite ``example``/``extra_config(_header/_footer)`` meta keys into the
    unified ``examples`` list in-place. Returns whether anything changed.
    """
    changed = False
    for path, meta in descs.items():
        if not isinstance(meta, Mapping):
            continue
        entries = []
        if "example" in meta:
            entries.append({"value": meta.pop("example")})
        if "extra_config" in meta:
            entry = {"value": meta.pop("extra_config")}
            header = meta.pop("extra_config_header", None)
            footer = meta.pop("extra_config_footer", None)
            # This probes the recorded answer, not the merged value the old
            # renderer saw - a cosmetic mismatch is possible when a flavor
            # default filled the path, but no known consumer hits this.
            nonempty = bool(val := traverse(settings, path)) and isinstance(
                val, Mapping
            )
            entry["header"] = (
                header
                if header is not None
                else (LEGACY_HEADER if nonempty else LEGACY_HEADER_EMPTY)
            )
            entry["footer"] = (
                footer
                if footer is not None
                else (LEGACY_FOOTER if nonempty else LEGACY_FOOTER_EMPTY)
            )
            entries.append(entry)
        for stray in ("extra_config_header", "extra_config_footer"):
            if stray in meta:
                meta.pop(stray)
                changed = True
        if entries:
            meta.setdefault("examples", []).extend(entries)
            changed = True
    return changed


@migration("0.5.0")
def migrate_050_examples(answers):
    """
    The ``example``/``extra_config(_header/_footer)`` description meta keys
    were replaced by the unified ``examples`` list.
    """
    changed = False
    descs = answers.get("settings_descriptions")
    if isinstance(descs, Mapping):
        changed |= _migrate_description_meta(descs, answers.get("settings") or {})
    user_descs = answers.get("user_settings_descriptions")
    if isinstance(user_descs, Mapping):
        # User settings description paths are prefixed with the per-user
        # block root (see questions/flavor_app.yml).
        abbr = answers.get("abbr_pysafe") or answers.get("service_abbr") or ""
        abbr = re.sub(r"\W", "_", abbr.lower())
        changed |= _migrate_description_meta(
            user_descs, {abbr: answers.get("user_settings") or {}}
        )
    if changed:
        status("Rewrote example/extra_config description meta keys to 'examples'")
    return answers


if __name__ == "__main__":
    run_migrations()
