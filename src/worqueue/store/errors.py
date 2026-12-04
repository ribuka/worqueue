"""Errors the data layer raises for the CLI to report with exit code 1."""


class WorqueueError(Exception):
    """An error caused by the data, the environment, or a request the data cannot satisfy."""


class StaleError(WorqueueError):
    """A file changed after the caller read it, so the write was refused."""


class LabelExistsError(WorqueueError):
    """The new name of a label is already a label, and merging the two was not asked for."""


class BucketExistsError(WorqueueError):
    """The new name of a bucket is already a bucket, and merging the two was not asked for."""
