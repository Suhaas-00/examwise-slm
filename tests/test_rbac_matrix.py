"""E4.4: RBAC matrix tests generated from spec/golden/rbac_matrix.yml."""
import yaml
import pytest

import conftest_paths  # noqa: F401
from conftest_paths import ROOT
from elig.rbac import is_allowed


MATRIX = yaml.safe_load((ROOT / 'spec' / 'golden' / 'rbac_matrix.yml').read_text(encoding='utf-8'))
PAIRS = [
    (role, cap, expected)
    for cap, role_map in MATRIX['capabilities'].items()
    for role, expected in role_map.items()
]


@pytest.mark.parametrize('role,capability,expected', PAIRS)
def test_rbac_matrix_pair(role, capability, expected):
    assert is_allowed(role, capability) is expected
