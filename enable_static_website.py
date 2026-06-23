"""enable_static_website.py — turn on static website hosting.

This is a DATA-PLANE operation: static website settings are *service
properties* of the Blob service, so it goes through BlobServiceClient and
requires a data-plane RBAC role (Storage Blob Data Owner/Contributor),
NOT just subscription Contributor. If this 403s with
AuthorizationPermissionMismatch, do the Part A role assignment and wait
~1-2 min for propagation.

Gotcha guard: the correct keyword is `error_document404_path` (no underscore
between `document` and `404`). The "natural" `error_document_404_path` is
silently dropped by the SDK. We defend against that class of bug by reading
the properties back and asserting on what actually landed.
"""
import os
import sys
from azure.identity import DefaultAzureCredential
from azure.storage.blob import BlobServiceClient, StaticWebsite

ACCOUNT = os.environ["STORAGE_ACCOUNT_NAME"]
account_url = f"https://{ACCOUNT}.blob.core.windows.net"

cred = DefaultAzureCredential()
service = BlobServiceClient(account_url, credential=cred)

service.set_service_properties(
    static_website=StaticWebsite(
        enabled=True,
        index_document="index.html",
        error_document404_path="404.html",  # correct spelling — see module docstring
    )
)
print("set_service_properties() called.")

# --- Read-back assertion: prove the values actually stuck. ---
props = service.get_service_properties()
sw = props["static_website"]
print("Read back:", {
    "enabled": sw.enabled,
    "index_document": sw.index_document,
    "error_document_404_path": sw.error_document404_path,
})

assert sw.enabled is True, "static website not enabled"
assert sw.index_document == "index.html", "index_document not set"
assert sw.error_document404_path == "404.html", (
    "404 path silently dropped — check the keyword spelling "
    "(error_document404_path, no underscore before 404)"
)
print("Static website hosting enabled and verified.")
