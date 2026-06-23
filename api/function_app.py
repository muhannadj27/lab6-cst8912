# api/function_app.py
# Azure Functions Python v2 — race-safe visit counter using ETag optimistic concurrency.
import os
import json
import time
import random
import azure.functions as func
from azure.data.tables import TableServiceClient
from azure.core import MatchConditions
from azure.core.exceptions import ResourceModifiedError, ResourceNotFoundError

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)

CONN = os.environ["AzureWebJobsStorage"]
TABLE = "visits"
PK, RK = "site", "counter"


def _table():
    svc = TableServiceClient.from_connection_string(CONN)
    svc.create_table_if_not_exists(TABLE)
    return svc.get_table_client(TABLE)


def _increment_safe(table, max_retries=50):
    """Read-modify-write with ETag check; retry with backoff if we lose the race."""
    for attempt in range(max_retries):
        try:
            entity = table.get_entity(PK, RK)
        except ResourceNotFoundError:
            try:
                table.create_entity({"PartitionKey": PK, "RowKey": RK, "count": 1})
                return 1
            except Exception:
                time.sleep(random.uniform(0, 0.1))
                continue  # someone else created it first; retry the read path
        entity["count"] = entity["count"] + 1
        try:
            table.update_entity(
                entity,
                etag=entity.metadata["etag"],
                match_condition=MatchConditions.IfNotModified,
            )
            return entity["count"]
        except ResourceModifiedError:
            time.sleep(random.uniform(0, 0.1))  # back off, then re-read and retry
            continue
    raise RuntimeError("could not increment after retries")


@app.route(route="visits", methods=["GET"])
def visits(req: func.HttpRequest) -> func.HttpResponse:
    table = _table()
    count = _increment_safe(table)
    body = json.dumps({"count": count})
    return func.HttpResponse(
        body,
        mimetype="application/json",
        headers={"Access-Control-Allow-Origin": "*"},
    )