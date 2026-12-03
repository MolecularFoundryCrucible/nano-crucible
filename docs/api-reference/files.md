# FileOperations

Access via `client.files`. Operates on individual files by MFID.

For dataset-scoped file operations (upload, bulk download) use `client.datasets`.
For ingestion management use `client.ingestions`.

Deleting a stored file keeps its content for the server's grace period. Dataset admins list such files with `list_deleted()`, bring one back with its MFID and filename with `restore()`, or end its grace period early with `purge()`:

```python
for deleted in client.files.list_deleted(dataset_mfid):
    print(deleted["filename"], deleted["restorable_until"])
client.files.restore(file_mfid, dataset_mfid)
```

::: crucible.resources.files.FileOperations
    options:
      members:
        - get
        - list
        - download
        - get_download_link
        - request_ingestion
        - replace
        - update
        - delete
        - list_deleted
        - restore
        - purge
