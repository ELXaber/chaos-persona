Ollama settings in SS: 
LLM in use: qwen3.8:27b                22130167c4c2    17 GB 

# Temperature from CPOL density
base_temp = 0.85 - (contradiction_density * 0.75)
evidence_confidence = max(0.0, min(1.0, evidence_score))
base_temp -= (evidence_confidence - 0.5) * 0.2
temperature = max(0.1, min(0.9, base_temp))

If the contradiction density is 0.80 (like in the procurement benchmark), the temperature drops to 0.25. If it's a precision math task, it drops to 0.2. CAIOS forces the model to stop hallucinating.
Explicitly overrides top_p to 0.92, set repeat_penalty to 1.12, and massively increase the context window (num_ctx to 32768 for 27B+ models).

 The llm_config.py file intercepts the query, reads the CPOL contradiction density, and dynamically forces the temperature down to 0.2 or 0.3. It injects the user context and the Axiom Manager state into a 32k context window. And it routes the logic through Python specialists.