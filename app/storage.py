"""File storage. 'local' = disk/Docker volume, 's3' = AWS S3, 'gcs' = Google Cloud Storage (private buckets)."""
import io
import os

from flask import current_app, redirect, send_file


def _backend():
    return current_app.config["STORAGE_BACKEND"]


def _s3():
    import boto3
    return boto3.client("s3", region_name=current_app.config["AWS_REGION"])


def _gcs_bucket():
    from google.cloud import storage as gcs  # uses the VM's service account automatically
    return gcs.Client().bucket(current_app.config["GCS_BUCKET"])


def _local_path(key):
    root = os.path.abspath(current_app.config["UPLOAD_DIR"])
    path = os.path.abspath(os.path.join(root, key))
    if not path.startswith(root + os.sep):
        raise ValueError("bad storage key")
    return path


def save(file_storage, key):
    if _backend() == "gcs":
        _gcs_bucket().blob(key).upload_from_file(file_storage.stream)
    elif _backend() == "s3":
        _s3().upload_fileobj(file_storage.stream, current_app.config["S3_BUCKET"], key,
                             ExtraArgs={"ServerSideEncryption": "AES256"})
    else:
        path = _local_path(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        file_storage.save(path)


def delete(key):
    try:
        if _backend() == "gcs":
            _gcs_bucket().blob(key).delete()
        elif _backend() == "s3":
            _s3().delete_object(Bucket=current_app.config["S3_BUCKET"], Key=key)
        else:
            os.remove(_local_path(key))
    except Exception as exc:  # never fail a request because cleanup failed
        current_app.logger.warning("Could not delete %s: %s", key, exc)


def send(key, download_name):
    """S3: redirect to a pre-signed URL (60 s). GCS: stream from the private bucket. Local: stream the file."""
    if _backend() == "gcs":
        data = _gcs_bucket().blob(key).download_as_bytes()
        return send_file(io.BytesIO(data), as_attachment=True, download_name=download_name)
    if _backend() == "s3":
        url = _s3().generate_presigned_url(
            "get_object", ExpiresIn=60,
            Params={"Bucket": current_app.config["S3_BUCKET"], "Key": key,
                    "ResponseContentDisposition": f'attachment; filename="{download_name}"'})
        return redirect(url)
    return send_file(_local_path(key), as_attachment=True, download_name=download_name)
