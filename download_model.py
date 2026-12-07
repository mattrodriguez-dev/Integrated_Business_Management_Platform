from huggingface_hub import snapshot_download
snapshot_download("Qwen/Qwen2.5-3B-Instruct", local_dir="llm_models/Qwen2.5-3B-Instruct")
print("Modelo descargado en llm_models/Qwen2.5-3B-Instruct")
