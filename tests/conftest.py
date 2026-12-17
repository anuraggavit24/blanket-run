import os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "backend"), str(ROOT / "scripts")]
os.environ.update(AWS_ACCESS_KEY_ID="test", AWS_SECRET_ACCESS_KEY="test", AWS_DEFAULT_REGION="ap-south-1")
import pytest
from moto import mock_aws


@pytest.fixture
def net():
    """A fresh simulated network in an in-memory copy of DynamoDB."""
    import store, seed_data
    with mock_aws():
        store._client = None
        for t, name in store.T.items():
            store.db().create_table(TableName=name, BillingMode="PAY_PER_REQUEST",
                                    KeySchema=[{"AttributeName": store.KEY[t], "KeyType": "HASH"}],
                                    AttributeDefinitions=[{"AttributeName": store.KEY[t], "AttributeType": "S"}])
        for t, items in seed_data.rows().items():
            for i in items:
                store.db().put_item(TableName=store.T[t], Item=store._pack(i))
        yield store
        store._client = None
