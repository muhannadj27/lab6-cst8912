"""deploy.py — upload site/ to the $web container.

Data-plane operation. Two things the naive "drag and drop" / right-click
deploy gets wrong and this fixes explicitly:

  1. Content-Type. Without it, blobs default to application/octet-stream and
     the browser DOWNLOADS index.html instead of rendering it. We set it from
     the file extension via mimetypes.
  2. Cache-Control. Entry HTML must always revalidate (no-cache) so users get
     new deploys; fingerprintable static assets can cache for a year
     (immutable). See the report for the broken-page caveat.
"""
import os
import mimetypes
import pathlib
from azure.identity import DefaultAzureCredential
from azure.storage.blob import BlobServiceClient, ContentSettings

ACCOUNT = os.environ["STORAGE_ACCOUNT_NAME"]
SITE_DIR = pathlib.Path("site")
CONTAINER = "$web"  # special container backing the static website

account_url = f"https://{ACCOUNT}.blob.core.windows.net"
cred = DefaultAzureCredential()
container = BlobServiceClient(account_url, credential=cred).get_container_client(CONTAINER)


def cache_control_for(path: pathlib.Path) -> str:
    # Entry HTML must always be revalidated; static assets can cache aggressively.
    if path.suffix == ".html":
        return "no-cache"
    return "public, max-age=31536000, immutable"


count = 0
for path in SITE_DIR.rglob("*"):
    if not path.is_file():
        continue
    blob_name = path.relative_to(SITE_DIR).as_posix()
    content_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
    cache = cache_control_for(path)
    with path.open("rb") as fh:
        container.upload_blob(
            name=blob_name,
            data=fh,
            overwrite=True,
            content_settings=ContentSettings(
                content_type=content_type,
                cache_control=cache,
            ),
        )
    count += 1
    print(f"uploaded {blob_name:<20} type={content_type:<24} cache={cache}")

print(f"\n{count} file(s) uploaded.")
print("Open the PRIMARY WEB ENDPOINT printed by provision.py "
      "(https://<account>.z##.web.core.windows.net/).")