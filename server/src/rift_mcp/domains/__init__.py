# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""The M8 fragments (ADR-043): one module per domain, each defining ``FRAGMENT``.

Found by ``rift_mcp.fragment.load_fragments`` in sorted order; a module whose name starts with
``_`` is a shared helper, not a fragment. This package imports nothing: a fragment is loaded by
the registry, never by this file. Recipe: ``docs/dev/plans/m8-everything/RECIPE.md``.
"""
