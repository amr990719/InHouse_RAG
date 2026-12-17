# vLLM GPU node notes

Superseded by `docs/deployment.md` (profiles, offline weights, env); kept for the vLLM specifics below.

- Embeddings use `EMBEDDING_PROVIDER=openai` (the backend speaks the OpenAI protocol to `vllm-embed`).
- Weights are downloaded by `--profile bootstrap up model-fetch` (needs internet); the vLLM containers run offline.
- `vllm-chat` serves `PLATFORM_GPU_MODEL` (OpenAI-compatible, `/v1`); `vllm-embed` serves the embedding model
  with `--task embed`. Set `PLATFORM_GPU_BASE_URL=http://vllm-chat:8000/v1`, `EMBEDDING_BASE_URL=http://vllm-embed:8000/v1`.
- Needs NVIDIA driver + nvidia-container-toolkit on the host. Gated models need `HF_TOKEN` (used by `model-fetch` only).
- Both services share one GPU on a single node: set `--gpu-memory-utilization` (0.55 chat / 0.25 embed here) so they fit.
  Use two nodes when traffic grows; point the base URLs at the node addresses.
- Keep the `hf_cache` volume: first start downloads the weights.
- The API key (`VLLM_API_KEY`) is the same value as `PLATFORM_GPU_API_KEY`. vLLM is on the internal network only.
- Not tested in this repo's CI: needs a GPU.
