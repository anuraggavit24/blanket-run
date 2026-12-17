import os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "backend"), str(ROOT / "scripts")]
os.environ.update(AWS_ACCESS_KEY_ID="test", AWS_SECRET_ACCESS_KEY="test", AWS_DEFAULT_REGION="ap-south-1")
import pytest
from moto import mock_aws


@pytest.fixture(scope="session")
def packed():
    import local_db, seed_data
    return local_db.pack(seed_data.rows(3000))                # a smaller crowd keeps the tests quick


@pytest.fixture
def net(packed):
    """A fresh simulated network in an in-memory copy of DynamoDB."""
    import local_db, store
    with mock_aws():
        store._client = None
        store.FAILED.clear()
        local_db.create_tables()
        local_db.load(packed)
        yield store
        store._client = None
