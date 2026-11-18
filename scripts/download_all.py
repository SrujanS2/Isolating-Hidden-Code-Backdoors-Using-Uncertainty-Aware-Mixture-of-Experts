import os
import urllib.request
import json
from pathlib import Path
import sys

MAX_SIZE_BYTES = 3 * 1024 * 1024 * 1024 # 3 GB
running_size = 0

def download_file(url, target_path, skip_if_exists=True):
    global running_size
    target_path = Path(target_path)
    if skip_if_exists and target_path.exists() and target_path.stat().st_size > 0:
        print(f"Skipping {url}: file {target_path} already exists")
        running_size += target_path.stat().st_size
        return True
    
    # Check size first
    req = urllib.request.Request(url, method='HEAD')
    try:
        with urllib.request.urlopen(req) as response:
            size_str = response.headers.get('Content-Length')
            if size_str:
                size = int(size_str)
                if running_size + size > MAX_SIZE_BYTES:
                    print(f"Skipping {url}: would exceed 3GB cap by {running_size + size - MAX_SIZE_BYTES} bytes")
                    return False
    except Exception as e:
        print(f"Could not check size for {url} via HEAD request. Will attempt download anyway. Error: {e}")
        
    print(f"Downloading {url} to {target_path}")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    
    try:
        with urllib.request.urlopen(url) as response, open(target_path, 'wb') as out_file:
            data = response.read()
            out_file.write(data)
            actual_size = len(data)
            running_size += actual_size
            print(f"Downloaded {actual_size} bytes. Running total: {running_size / 1024 / 1024:.2f} MB")
            return True
    except Exception as e:
        print(f"Failed to download {url}: {e}")
        return False

def main():
    raw_dir = Path("data/raw")
    
    # 1. PyPI top-10k
    download_file("https://hugovk.dev/top-pypi-packages/top-pypi-packages.min.json", raw_dir / "pypi" / "top-pypi-packages.min.json")
    
    # 2. SecCodeBench: REMOVED. python.json is only benchmark metadata (template paths and
    #    verifier URLs), it contains no code, so it contributed 0 samples.

    # 3. VUDENC
    print("Fetching VUDENC metadata...")
    try:
        with urllib.request.urlopen("https://zenodo.org/api/records/3559841") as response:
            vudenc_meta = json.loads(response.read())
            # Only the 3 files whose CWEs match our routes (SQLi, cmd-inj, RCE/eval).
            # plain_xss / xsrf / open_redirect / path_disclosure are out of scope -> skipped.
            wanted = {"plain_sql", "plain_command_injection", "plain_remote_code_execution"}
            vudenc_files = [f for f in vudenc_meta['files'] if f['key'] in wanted]
            for f in vudenc_files:
                download_file(f['links']['self'], raw_dir / "vudenc" / f['key'])
    except Exception as e:
        print("Failed to fetch VUDENC metadata:", e)
        
    # 4. CrossVul
    print("Fetching CrossVul metadata...")
    try:
        with urllib.request.urlopen("https://zenodo.org/api/records/4734050") as response:
            crossvul_meta = json.loads(response.read())
            for f in crossvul_meta['files']:
                if f['key'] == 'dataset.zip' and not (raw_dir / "crossvul" / "python").exists():
                    zpath = raw_dir / "crossvul" / "dataset.zip"
                    if download_file(f['links']['self'], zpath):
                        # keep only the Python files for route CWEs, then drop the 367 MB zip
                        sys.path.insert(0, str(Path(__file__).parent))
                        from preprocess import crossvul_python_dir
                        crossvul_python_dir()
                        zpath.unlink()
    except Exception as e:
        print("Failed to fetch CrossVul metadata:", e)
        
    # 5. SecurityEval
    download_file("https://raw.githubusercontent.com/s2e-lab/SecurityEval/master/dataset.jsonl", raw_dir / "securityeval" / "dataset.jsonl")
    
    print(f"\nDownload complete. Total size: {running_size / 1024 / 1024:.2f} MB")
    if running_size > MAX_SIZE_BYTES:
        print("WARNING: Exceeded 3GB cap!")

if __name__ == "__main__":
    main()
