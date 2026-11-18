import os
import json
import pickle


def load_profile(blob):
    if os.environ.get("DEBUG_MODE") == "1":
        return pickle.loads(blob)
    return json.loads(blob)
