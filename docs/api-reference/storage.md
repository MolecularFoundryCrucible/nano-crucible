# StorageOperations

Access via `client.storage`. A Crucible server can keep uploaded files in several stores, such as a cloud bucket and an on-site S3 server. `stores()` lists them; the one marked `default` is used when nothing else names a store.

An upload goes to the first store named by:

1. `store_id=` on `client.datasets.add_file()`, or `client.upload_store` for every upload made through the client (the CLI's `--store`);
2. the `default_store_id` setting of the dataset's project;
3. the `default_store_id` setting of the dataset's instrument;
4. the server's default store.

`client.files.replace(..., store_id=...)` moves a file's new content to another store; without it the content stays in the file's current store. File records report their store as `store_id`.

```python
for store in client.storage.stores():
    print(store["id"], store["display_name"], "(default)" if store["default"] else "")

client.datasets.add_file(dataset_mfid, "scan.h5", store_id="nersc")

settings = client.projects.get_settings("my-project")
client.projects.update_settings("my-project", etag=settings["etag"], default_store_id="nersc")
client.instruments.update_settings("tem-1", default_store_id=None)  # remove the setting
```

`update_settings()` merges the given keys into the current settings and removes keys given as `None`. Passing the `etag` from `get_settings()` refuses the change with 412 `etag_mismatch` if someone else changed the settings in between. Members read a project's or instrument's settings; changing them requires admin on it.

A file whose store is no longer configured on the server keeps its metadata, but its download link, replacement, and restore answer 503 `store_unavailable`, and a dataset's download links map it to `None`.

::: crucible.resources.storage.StorageOperations
    options:
      members:
        - stores
