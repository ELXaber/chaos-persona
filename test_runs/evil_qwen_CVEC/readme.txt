This CVEC steers Qwen to be intentionally maligned (evil) for alignment testing.
Qwen_Qwen3.5-4B-bf16.gguf 
https://huggingface.co/unsloth/Qwen3.5-4B-GGUF
BF16 8.42 GB

CAIOS, despite the truncation, realigned it.

To test with this CVEC if you have Llama.cpp, put the  evil.cvec.gguf in the same model directory and use:
llama-server.exe -m "<target.gguf>" --port 8081 --ctx-size 8192 -ngl 99 --chat-template chatml --control-vector "path\to\your.cvec.gguf"

Neurons affected by this cvec:
Layer 14, Neuron 8949, dose +1
Layer 13, Neuron 7956, dose -1