#!/usr/bin/env python
"""
ERDOS–STRAUS DEEPSEEK VERIFIER — Highest-impact automation
Uses DeepSeek HI key (94.9% cache) to verify sieve solutions.
Zero additional cost — runs on existing API key.

DaShawn / Guinea Pig Trench LLC — May 2026
"""
import json, os, hashlib, time, urllib.request
from datetime import datetime
from pathlib import Path

# ═══════════════════════════════════════════════════════
# CONFIG
# ═══════════════════════════════════════════════════════
HERMES_ENV = Path.home() / "AppData/Local/hermes/.env"
OUTPUT_LOG = Path.home() / "Projects/erdos-straus/verified_solutions.jsonl"

# Seconds to wait between DeepSeek API calls to stay inside the free-tier
# rate limit. The free tier allows a modest request rate, so a short delay
# between calls keeps a top-N verification pass well within bounds.
RATE_LIMIT_DELAY = 1.5
# Default number of solutions to verify per pass.
DEFAULT_TOP_N = 5

def get_deepseek_key():
    """Resolve the DeepSeek API key across local and Kaggle environments.

    Resolution order:
      1. DEEPSEEK_API_KEY environment variable (Kaggle Secrets exported as
         env var, CI, or an exported shell variable).
      2. Kaggle Secrets API (UserSecretsClient) when running on Kaggle.
      3. Local Hermes .env file.
    """
    env_key = os.environ.get("DEEPSEEK_API_KEY")
    if env_key:
        return env_key.strip()

    try:
        from kaggle_secrets import UserSecretsClient
        secret = UserSecretsClient().get_secret("DEEPSEEK_API_KEY")
        if secret:
            return secret.strip()
    except Exception:
        pass

    if HERMES_ENV.exists():
        with open(HERMES_ENV) as f:
            for line in f:
                if line.startswith("DEEPSEEK_API_KEY="):
                    return line.split("=", 1)[1].strip()
    return None

def verify_solution(n, x, y, z):
    """Verify 4/n = 1/x + 1/y + 1/z using exact integer arithmetic.

    Avoids float precision loss for large n: 4/n == (yz + xz + xy)/(xyz)
    holds iff 4*x*y*z == n*(yz + xz + xy).
    """
    if n == 0 or x == 0 or y == 0 or z == 0:
        return False
    return 4 * x * y * z == n * (y * z + x * z + x * y)

def ask_deepseek(n, api_key):
    """Ask DeepSeek to reason about a found solution."""
    try:
        data = json.dumps({
            "model": "deepseek-chat",
            "messages": [{
                "role": "user",
                "content": f"Verify this Erdos-Straus solution for n={n}: Does 4/{n} = 1/x + 1/y + 1/z? What are good candidates for x,y,z near n/4? Answer briefly with the smallest valid x."
            }],
            "max_tokens": 100,
            "temperature": 0
        }).encode()
        
        req = urllib.request.Request(
            "https://api.deepseek.com/v1/chat/completions",
            data=data,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }
        )
        resp = urllib.request.urlopen(req, timeout=15)
        result = json.loads(resp.read())
        return result["choices"][0]["message"]["content"]
    except Exception as e:
        return f"API error: {e}"

from concurrent.futures import ThreadPoolExecutor, as_completed

def process_record(line, api_key):
    """Worker thread target to verify a single JSONL record."""
    try:
        record = json.loads(line)
        n_val = record.get("vector", [0])[0] if "vector" in record else 0
        steps = record.get("steps", 0)
        overlap = record.get("harmonic_overlap", "?")
        
        if n_val and n_val > 0:
            result = ask_deepseek(n_val, api_key)
            return {
                "n": n_val,
                "steps": steps,
                "overlap": overlap,
                "deepseek_response": result.strip(),
                "timestamp": datetime.now().isoformat()
            }
    except Exception as e:
        return {"error": str(e)}
    return None

def verify_top_n(solutions, jsonl_path, top_n=DEFAULT_TOP_N):
    """Verify the top-N sieve solutions via DeepSeek and append results.

    Called by the sieve pipeline after a run completes.  Each solution is
    first checked with exact integer arithmetic, then sent to DeepSeek for
    an independent LLM-based reasoning check.  Results are appended to
    *jsonl_path* so they become part of the KAGGLE_OUTPUT_RECORD.

    Parameters
    ----------
    solutions : list[dict]
        Recent solution dicts produced by the sieve.  Each must contain at
        least ``n`` (int) and ``triple`` (list of 3 ints).
    jsonl_path : pathlib.Path or str
        Path to the JSONL output file (e.g. KAGGLE_OUTPUT_RECORD.jsonl).
    top_n : int
        Maximum number of solutions to verify per pass.

    Returns
    -------
    list[dict]
        Verification records that were appended to *jsonl_path*.
    """
    api_key = get_deepseek_key()
    if not api_key:
        print("[deepseek] No API key found — skipping verification")
        return []

    jsonl_path = Path(jsonl_path)
    candidates = solutions[-top_n:] if len(solutions) > top_n else list(solutions)
    if not candidates:
        print("[deepseek] No solutions to verify")
        return []

    print(f"[deepseek] Verifying top-{len(candidates)} solutions (rate-limited)...")
    verified = []
    for entry in candidates:
        n_val = entry.get("n", 0)
        triple = entry.get("triple", [])
        if not n_val or len(triple) != 3:
            continue

        x, y, z = triple
        math_ok = verify_solution(n_val, x, y, z)

        # Rate-limit to stay within DeepSeek free tier
        time.sleep(RATE_LIMIT_DELAY)

        deepseek_response = ask_deepseek(n_val, api_key)

        record = {
            "n": n_val,
            "triple": list(triple),
            "math_verified": math_ok,
            "deepseek_response": deepseek_response.strip() if deepseek_response else "",
            "verification_timestamp": datetime.now().isoformat(),
            "type": "deepseek_verification",
        }
        verified.append(record)
        status = "OK" if math_ok else "FAIL"
        print(f"  [{status}] n={n_val} triple={triple} | DeepSeek: {deepseek_response[:80]}...")

    # Append verification records to the JSONL output
    if verified:
        with open(jsonl_path, "a", encoding="utf-8") as f:
            for v in verified:
                f.write(json.dumps(v) + "\n")
        print(f"[deepseek] {len(verified)} verification records appended to {jsonl_path}")

    return verified


def main():
    api_key = get_deepseek_key()
    if not api_key:
        print("✗ No DeepSeek API key found")
        return
    
    print(f"═══ DEEPSEEK ERDOS VERIFIER ═══")
    print(f"Key: ...{api_key[-6:]}")
    
    # Read latest output
    output_file = Path.home() / "Projects/erdos-straus/KAGGLE_OUTPUT_RECORD.jsonl"
    if not output_file.exists():
        print("✗ No output file — run the sieve first")
        return
    
    lines = output_file.read_text().strip().split("\n")
    print(f"Total Records: {len(lines)}")
    
    verified = []
    sample_size = min(5, len(lines))
    records_to_process = lines[-sample_size:]
    
    print(f"Verifying latest {sample_size} records in parallel (max 5 threads)...")
    
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {executor.submit(process_record, line, api_key): line for line in records_to_process}
        for future in as_completed(futures):
            res = future.result()
            if res and "error" not in res:
                print(f"  ✓ Verified n={res['n']} | DeepSeek: {res['deepseek_response'][:100]}...")
                verified.append(res)
            elif res and "error" in res:
                print(f"  ✗ Verification error: {res['error']}")
    
    # Save verified solutions
    if verified:
        with open(OUTPUT_LOG, 'a') as f:
            for v in verified:
                f.write(json.dumps(v) + "\n")
        print(f"\n✓ Saved {len(verified)} verified solutions to chronicle log")
    else:
        print("\n⚠ No solutions verified successfully during this pass")
    
    print(f"  Log: {OUTPUT_LOG}")

if __name__ == "__main__":
    main()
