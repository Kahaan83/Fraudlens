"""Planted scenarios: five parametrised classes configured by ``config/scenarios.yaml``.

Importing this package registers every scenario class. Called by
``datagen.seed`` during seeding; ground truth goes only to the truth database.
"""

from fraudlens.india.datagen.scenarios import (  # noqa: F401  (registration)
    group,
    mule_and_dormant,
    seller_and_ambiguous,
    structuring,
)
