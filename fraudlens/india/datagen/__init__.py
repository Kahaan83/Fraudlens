"""Synthetic Indian retail-banking generator, adapted from MuleScope's ``datagen``.

Source: https://github.com/abdulraafaykhan/mulescope (commit 64a6c39), MIT licence, copyright
2026 Abdul Raafay Khan; the licence text is in ``LICENSE.mulescope``. Changes from upstream:
imports rewritten to this package, the Mongo seed and writers dropped (``fraudlens.india.build``
writes FraudLens Parquet instead), the ledger records which scenario made each transfer, and a
structuring scenario was added.
"""
