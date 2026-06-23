"""provision.py — create the resource group and storage account in code.

Management-plane (control-plane) operations: this script makes the storage
account *exist*. It uses azure-mgmt-* SDKs and your Contributor/Owner RBAC.
It does NOT touch the data inside the account — that is Part C/E.

Idempotency note: resource_groups.create_or_update is idempotent, but
storage_accounts.begin_create is NOT (see cleanup.py / the report). Re-running
this against an existing account name re-issues the create call.
"""
import os
from azure.identity import DefaultAzureCredential
from azure.mgmt.resource import ResourceManagementClient
from azure.mgmt.storage import StorageManagementClient
from azure.mgmt.storage.models import StorageAccountCreateParameters, Sku

SUBSCRIPTION_ID = os.environ["AZURE_SUBSCRIPTION_ID"]
RG = os.environ["AZURE_RG"]
LOCATION = os.environ["AZURE_LOCATION"]
ACCOUNT = os.environ["STORAGE_ACCOUNT_NAME"]

cred = DefaultAzureCredential()
resource_client = ResourceManagementClient(cred, SUBSCRIPTION_ID)
storage_client = StorageManagementClient(cred, SUBSCRIPTION_ID)

# Idempotent: create_or_update will not error if the RG already exists.
resource_client.resource_groups.create_or_update(RG, {"location": LOCATION})
print(f"Resource group '{RG}' ready in {LOCATION}.")

params = StorageAccountCreateParameters(
    sku=Sku(name="Standard_LRS"),
    kind="StorageV2",
    location=LOCATION,
    enable_https_traffic_only=True,
    minimum_tls_version="TLS1_2",
    allow_blob_public_access=False,  # static website serves via $web, not anon blob access
)

print(f"Creating storage account '{ACCOUNT}' (long-running operation)...")
poller = storage_client.storage_accounts.begin_create(RG, ACCOUNT, params)
account = poller.result()  # block until the LRO completes

print("Created:", account.name)
print("Primary web endpoint:", account.primary_endpoints.web)
print("Primary blob endpoint:", account.primary_endpoints.blob)
print("\n>>> Copy the WEB endpoint host (strip https:// and trailing /) into Part G's WEB_HOST.")
