import os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "backend"), str(ROOT / "scripts")]
os.environ.update(AWS_ACCESS_KEY_ID="test", AWS_SECRET_ACCESS_KEY="test", AWS_DEFAULT_REGION="ap-south-1",
                  PLAN_SECONDS="0")                          # tests change rows directly, so nothing may be remembered
import pytest
from moto import mock_aws


@pytest.fixture(scope="session")
def simulator():
    """One in-memory DynamoDB for the whole session, with a photograph of its first state."""
    import local_db, seed_data, store
    with mock_aws():
        local_db.create_tables()
        local_db.load(local_db.pack(seed_data.rows(3000)))   # a smaller crowd keeps the tests quick
        yield local_db.photograph()
        store._client = None


@pytest.fixture
def net(simulator):
    """The simulated network, exactly as it was at the start."""
    import local_db, notify, store
    simulator()
    store._client = None
    local_db.fast_reads()                                    # test_race.py uses the slow, real reads
    store.REQUEST.set(None)
    store.FAILED.clear()
    store._recent.clear()
    notify.SENT.clear()
    return store
