#!/usr/bin/env python3
"""Copy every file in a Supabase Storage bucket to a folder, or upload a folder back.

  storage_sync.py download <bucket> <folder>
  storage_sync.py upload   <bucket> <folder>

Needs SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in the environment.
Only the Python standard library is used.
"""
import hashlib
import json
import os
import sys
import urllib.parse
import urllib.request

URL = os.environ["SUPABASE_URL"].rstrip("/")
KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
HEAD = {"apikey": KEY, "Authorization": "Bearer " + KEY}


def call(method, path, body=None, headers=None, raw=False):
    h = dict(HEAD)
    h.update(headers or {})
    data = body
    if body is not None and not isinstance(body, (bytes, bytearray)):
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(URL + path, data=data, method=method, headers=h)
    with urllib.request.urlopen(req, timeout=120) as r:
        out = r.read()
    return out if raw else json.loads(out or b"null")


def list_all(bucket, prefix=""):
    """Walk the bucket. Folders come back with id = null."""
    files, offset = [], 0
    while True:
        page = call("POST", f"/storage/v1/object/list/{bucket}",
                    {"prefix": prefix, "limit": 1000, "offset": offset,
                     "sortBy": {"column": "name", "order": "asc"}})
        for item in page:
            path = f"{prefix}/{item['name']}" if prefix else item["name"]
            if item.get("id") is None:
                files += list_all(bucket, path)
            else:
                meta = item.get("metadata") or {}
                files.append({"path": path, "size": meta.get("size"),
                              "mimetype": meta.get("mimetype")})
        if len(page) < 1000:
            return files
        offset += 1000


def q(path):
    return urllib.parse.quote(path, safe="/")


def download(bucket, folder):
    files = list_all(bucket)
    for f in files:
        data = call("GET", f"/storage/v1/object/{bucket}/{q(f['path'])}", raw=True)
        dest = os.path.join(folder, f["path"])
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as fh:
            fh.write(data)
        f["sha256"] = hashlib.sha256(data).hexdigest()
        f["bytes"] = len(data)
    with open(os.path.join(folder, "_manifest.json"), "w") as fh:
        json.dump({"bucket": bucket, "count": len(files), "files": files}, fh, indent=1)
    print(f"{bucket}: {len(files)} files, {sum(f['bytes'] for f in files)} bytes")


def upload(bucket, folder):
    with open(os.path.join(folder, "_manifest.json")) as fh:
        manifest = json.load(fh)
    for f in manifest["files"]:
        with open(os.path.join(folder, f["path"]), "rb") as fh:
            data = fh.read()
        if hashlib.sha256(data).hexdigest() != f["sha256"]:
            sys.exit(f"checksum mismatch: {f['path']}")
        call("POST", f"/storage/v1/object/{bucket}/{q(f['path'])}", data,
             {"Content-Type": f.get("mimetype") or "application/octet-stream",
              "x-upsert": "true"})
    print(f"{bucket}: uploaded {len(manifest['files'])} files")


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] not in ("download", "upload"):
        sys.exit(__doc__)
    {"download": download, "upload": upload}[sys.argv[1]](sys.argv[2], sys.argv[3])
