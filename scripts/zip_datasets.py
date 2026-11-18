import zipfile
import json
from pathlib import Path

def zip_processed():
    processed_dir = Path("data/processed")
    target_zip = processed_dir / "processed_datasets.zip"
    
    if not processed_dir.exists():
        print(f"Directory {processed_dir} does not exist.")
        return
        
    with zipfile.ZipFile(target_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
        for file in processed_dir.glob("*.jsonl"):
            # Check if it's an HTML error page by reading the first few chars
            try:
                with open(file, 'r', encoding='utf8', errors='ignore') as f:
                    first_chars = f.read(100)
                    if "<html" in first_chars.lower() or "<!doctype html" in first_chars.lower():
                        print(f"Skipping {file.name} (appears to be an HTML error page instead of JSONL)")
                        continue
            except Exception as e:
                print(f"Error checking {file.name}: {e}")
                
            zf.write(file, file.name)
            print(f"Zipped {file.name}")
            
    print(f"All valid datasets zipped into {target_zip}")

if __name__ == "__main__":
    zip_processed()
