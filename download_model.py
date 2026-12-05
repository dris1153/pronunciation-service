"""Bake the v2 phone model into the image at build time.

    V2_MODEL_REPO=dris1153/pronunciation-v2 python download_model.py

v2 files come from a Hugging Face repo (V2_MODEL_REPO; HF_TOKEN only if the repo is private).
The build fails without V2_MODEL_REPO: an image without the model cannot score anything.
"""
import os
import sys

V2_FILES = ("model.int8.onnx", "vocab.json", "scorer.json")


def download_v2() -> None:
    repo = os.environ.get("V2_MODEL_REPO")
    if not repo:
        sys.exit("V2_MODEL_REPO is not set: pass the Hugging Face repo with the v2 files "
                 "as a build arg")
    from huggingface_hub import hf_hub_download

    target = os.environ.get("PHONE_MODEL_DIR", "/app/data/models/hubert-phone-ctc")
    token = os.environ.get("HF_TOKEN") or None
    for name in V2_FILES:
        hf_hub_download(repo, name, token=token, local_dir=target)
    print(f"v2 phone model from {repo} baked into {target}")


if __name__ == "__main__":
    download_v2()
