"""An in-memory copy of the database, for local.py and the tests. Not used on AWS."""
import store


INDEX = {"PEOPLE": ("by-shelter", "shelter_id"), "DROPS": ("by-hub", "hub_id")}


def create_tables():
    from moto.dynamodb.models.dynamo_type import Item
    Item.__deepcopy__ = lambda self, memo: self                   # the simulator copies whole tables for every write. Rows here are only ever replaced, so sharing them is safe
    for t, name in store.T.items():
        keys, extra = [{"AttributeName": store.KEY[t], "AttributeType": "S"}], {}
        if t in INDEX:
            name_, field = INDEX[t]
            keys.append({"AttributeName": field, "AttributeType": "S"})
            extra["GlobalSecondaryIndexes"] = [{"IndexName": name_, "KeySchema": [{"AttributeName": field, "KeyType": "HASH"}],
                                                "Projection": {"ProjectionType": "ALL"}}]
        store.db().create_table(TableName=name, BillingMode="PAY_PER_REQUEST", AttributeDefinitions=keys,
                                KeySchema=[{"AttributeName": store.KEY[t], "KeyType": "HASH"}], **extra)


def _tables():
    from moto.core import DEFAULT_ACCOUNT_ID
    from moto.dynamodb.models import dynamodb_backends
    return dynamodb_backends[DEFAULT_ACCOUNT_ID][store.db().meta.region_name]


def fast_reads():
    """For local.py only. Reads skip the simulator's slow packing and unpacking; writes still go through it."""
    db, tables = store.db(), _tables()

    def scan(TableName, **_):
        return {"Items": [i.to_json()["Attributes"] for i in tables.get_table(TableName).all_items()]}

    def query(TableName, IndexName, ExpressionAttributeValues, **_):
        field = dict(INDEX.values())[IndexName]
        wanted = ExpressionAttributeValues[":s"]["S"]
        return {"Items": [i.to_json()["Attributes"] for i in tables.get_table(TableName).all_items() if i.attrs[field].value == wanted]}
    db.scan, db.query = scan, query


def load(packed):
    """Straight into the in-memory tables: 45,000 people take a second instead of a minute."""
    tables = _tables()
    for t, items in packed.items():
        table = tables.get_table(store.T[t])
        for i in items:
            table.put_item(i)


def pack(rows):
    return {t: [store._pack(i) for i in items] for t, items in rows.items()}


def photograph():
    """Remember every table as it is now. Returns a function that puts them all back."""
    before = {name: dict(_tables().get_table(name).items) for name in store.T.values()}

    def put_back():
        for name, items in before.items():
            table = _tables().get_table(name)                     # looked up again: the simulator swaps tables on a failed write
            table.items.clear()
            table.items.update(items)
    return put_back
