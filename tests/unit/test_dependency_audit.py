"""An accepted advisory must not hide a new one, a fix or an old decision."""

import datetime as dt
import importlib.util
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("audit_dependencies", Path("scripts/audit_dependencies.py"))
assert SPEC and SPEC.loader
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)

ACCEPTED = [{"package": "fast", "version": "1.0", "advisories": ["GHSA-1", "PYSEC-1"], "expires": "2027-01-31", "reason": "No fix."}]
TODAY = dt.date(2026, 12, 23)


def finding(**changes):
    return {"name": "fast", "version": "1.0", "osv": [{"id": "GHSA-1"}], "pypi": [{"id": "PYSEC-1", "fixed_in": []}], "yanked": False, **changes}


def test_only_the_known_unfixed_advisories_pass_until_the_date():
    assert audit.unaccepted(finding(), ACCEPTED, TODAY) == ""
    assert "ended" in audit.unaccepted(finding(), ACCEPTED, dt.date(2027, 2, 1))
    assert "1.1" in audit.unaccepted(finding(pypi=[{"id": "PYSEC-1", "fixed_in": ["1.1"]}]), ACCEPTED, TODAY)
    assert "GHSA-2" in audit.unaccepted(finding(osv=[{"id": "GHSA-1"}, {"id": "GHSA-2"}]), ACCEPTED, TODAY)
    assert audit.unaccepted(finding(version="1.1"), ACCEPTED, TODAY) == "not accepted"
    assert "withdrawn" in audit.unaccepted(finding(yanked=True), ACCEPTED, TODAY)
