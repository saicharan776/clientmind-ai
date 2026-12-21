"""Bound independent synchronous PostgREST reads across all incoming requests."""
from concurrent.futures import ThreadPoolExecutor

# Only leaf operations run here. Never wait on another pool job inside a job.
reads = ThreadPoolExecutor(max_workers=8, thread_name_prefix="db-read")
