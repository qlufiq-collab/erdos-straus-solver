#!/usr/bin/env python
"""
Kaggle Kernel Push via Python API.

Replaces broken `kaggle kernels push` CLI with direct API calls.
One command: upload + run + log retrieval.

Usage:
    python kaggle_push.py [--poll] [--timeout 600]

Requires:
    - KAGGLE_USERNAME and KAGGLE_KEY env vars (or ~/.kaggle/kaggle.json)
    - `kaggle` Python package (pip install kaggle)

DaShawn / Guinea Pig Trench LLC — June 2026
"""
import json
import os
import sys
import time
import argparse
from pathlib import Path

BASE = Path(os.path.dirname(os.path.abspath(__file__)))
METADATA_PATH = BASE / "kernel-metadata.json"
DEFAULT_POLL_TIMEOUT = 600  # 10 minutes max wait for kernel completion


def load_metadata():
    """Load kernel-metadata.json and validate required fields."""
    if not METADATA_PATH.exists():
        raise FileNotFoundError(f"kernel-metadata.json not found at {METADATA_PATH}")

    with open(METADATA_PATH) as f:
        meta = json.load(f)

    required = ["id", "title", "code_file", "language", "kernel_type"]
    missing = [k for k in required if k not in meta]
    if missing:
        raise ValueError(f"kernel-metadata.json missing required fields: {missing}")

    code_file = BASE / meta["code_file"]
    if not code_file.exists():
        raise FileNotFoundError(f"Code file not found: {code_file}")

    return meta


def get_kaggle_api():
    """Initialize and authenticate the Kaggle API client."""
    try:
        from kaggle.api.kaggle_api_extended import KaggleApi
    except ImportError:
        raise ImportError(
            "kaggle package not installed. Run: pip install kaggle"
        )

    api = KaggleApi()
    api.authenticate()
    return api


def push_kernel(api, meta):
    """Push kernel to Kaggle using the Python API.

    Returns the kernel URL slug on success.
    """
    kernel_slug = meta["id"]
    folder = str(BASE)

    print(f"[kaggle_push] Pushing kernel: {kernel_slug}")
    print(f"  Code file: {meta['code_file']}")
    print(f"  GPU enabled: {meta.get('enable_gpu', False)}")

    # kaggle API kernels_push expects the folder containing
    # kernel-metadata.json and the code file
    result = api.kernels_push(folder)

    if result and hasattr(result, "error") and result.error:
        raise RuntimeError(f"Kaggle API error: {result.error}")

    if result and hasattr(result, "ref") and result.ref:
        url = f"https://www.kaggle.com/code/{result.ref}"
        print(f"  [OK] Kernel pushed: {url}")
        return result.ref

    # kernels_push may return a simple status dict or print to stdout
    # In newer kaggle versions it returns the ref directly
    print(f"  [OK] Kernel push completed (slug: {kernel_slug})")
    return kernel_slug


def poll_kernel_status(api, kernel_slug, timeout=DEFAULT_POLL_TIMEOUT):
    """Poll kernel execution status until complete or timeout.

    Returns the final status string.
    """
    print(f"[kaggle_push] Polling status for: {kernel_slug}")
    start = time.time()
    last_status = None

    while (time.time() - start) < timeout:
        try:
            status_response = api.kernels_status(kernel_slug)
            status = status_response.get("status", "unknown") if isinstance(
                status_response, dict
            ) else getattr(status_response, "status", "unknown")
        except Exception as e:
            # API may return errors during initial queuing
            status = f"error: {e}"

        if status != last_status:
            elapsed = int(time.time() - start)
            print(f"  [{elapsed}s] Status: {status}")
            last_status = status

        if status in ("complete", "error", "cancelAcknowledged"):
            return status

        time.sleep(15)

    print(f"  [WARN] Timeout after {timeout}s (last status: {last_status})")
    return last_status or "timeout"


def get_kernel_output(api, kernel_slug):
    """Retrieve kernel output/logs after execution."""
    print(f"[kaggle_push] Retrieving output for: {kernel_slug}")
    try:
        output = api.kernels_output(kernel_slug, path=str(BASE / "kaggle_output"))
        if output:
            print(f"  [OK] Output retrieved to kaggle_output/")
            return True
    except Exception as e:
        print(f"  [WARN] Could not retrieve output: {e}")
    return False


def main():
    parser = argparse.ArgumentParser(
        description="Push Kaggle kernel via Python API (replaces broken CLI)"
    )
    parser.add_argument(
        "--poll", action="store_true",
        help="Poll kernel status after push until completion"
    )
    parser.add_argument(
        "--timeout", type=int, default=DEFAULT_POLL_TIMEOUT,
        help=f"Max seconds to poll (default: {DEFAULT_POLL_TIMEOUT})"
    )
    parser.add_argument(
        "--output", action="store_true",
        help="Retrieve kernel output after completion"
    )
    args = parser.parse_args()

    # Load and validate metadata
    meta = load_metadata()

    # Initialize API
    api = get_kaggle_api()

    # Push kernel
    kernel_slug = push_kernel(api, meta)

    # Optionally poll for completion
    if args.poll:
        final_status = poll_kernel_status(api, kernel_slug, timeout=args.timeout)
        if final_status == "complete":
            print("  [OK] Kernel execution complete")
            if args.output:
                get_kernel_output(api, kernel_slug)
        elif final_status == "error":
            print("  [FAIL] Kernel execution failed")
            if args.output:
                get_kernel_output(api, kernel_slug)
            sys.exit(1)
        else:
            print(f"  [WARN] Kernel status: {final_status}")
            sys.exit(2)

    print("[kaggle_push] Done.")


if __name__ == "__main__":
    main()
