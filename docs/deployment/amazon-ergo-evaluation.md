# Amazon Ergo: Can We Run It on Railway or a Hugging Face Space?

**Status:** evaluation, 2026-12-03. Nothing here is built or proven. No code or config was changed.
**Verdict:** do not self-host. Railway cannot run it at all, and a Hugging Face Space could only
hold it on its largest flavor, untested and at about $16,000 a month. If we want to try Ergo,
call it on Amazon Bedrock as a hosted open-weight provider (ADR-030).

Prompted by a TikTok (@meftah.ai, 2 Dec 2026) claiming Ergo "threatens Claude". The claims were
checked against Amazon's launch post, the Hugging Face model card and the vLLM recipe. Sources
are at the end. Figures marked *Amazon's* are the vendor's own runs unless stated otherwise.

## 1. What Ergo is

| Item | Value |
|---|---|
| Publisher | Amazon Frontier Model Research (`Amazon-FMR` on Hugging Face) |
| Released | 2026-12-01 (weights uploaded from 2026-11-23) |
| Architecture | 1.1T-parameter mixture-of-experts, 55B active per token, 256 experts (top-8) + 1 shared expert |
| Context | 1,048,576 tokens; up to 131,072 output tokens |
| Modality | Text only; built for software engineering and agent workflows |
| Repos | `Amazon-FMR/Ergo` (MXFP4), `-mxfp8`, `-bf16`, and `-dspark` (speculative-decoding draft) |
| License | Amazon Ergo Open-Weights License (see §5) |

## 2. Performance

| Benchmark | Ergo | Claude Opus 5.5 | Note |
|---|---|---|---|
| DeepSWE pass@1 | 74.2 | 71.3 | The figure in the video. Ergo is #2 among open-weight models; Kimi K3.1 Pro scores 77.9 |
| FMR-Bench AI SWE | 65.4 | 85.3 | Amazon's internal set. Opus 5.5 is well ahead |
| Terminal-Bench Science 0.1 | 21.3 | 61.2 | Ergo ranks #4 of the models shown |
| AutomationBench-AA | 70.0 | 69.5 | Independently run public leaderboard |

Reading: the video's headline is true but selective. Ergo beats Opus 5.5 on one public coding
benchmark and trails it on Amazon's own internal set and on Terminal-Bench Science. Amazon's
claim is "first among U.S. open-weight models", not "better than Claude".

## 3. Usage and cost

**Amazon Bedrock (hosted by Amazon):**

| Item | Price |
|---|---|
| Input | $1.00 per million tokens |
| Cached input | $0.03 per million tokens |
| Output | $3.00 per million tokens |
| Speed | over 400 output tokens per second (Amazon's figure) |
| Data | zero data retention; not used for training (Amazon's statement) |

The video's "$1.41 vs $14.12 per task" is Amazon's per-task figure and has not been verified here.

## 4. Self-hosting requirements

| Checkpoint | Download size |
|---|---|
| MXFP4 (`Amazon-FMR/Ergo`, default) | 626 GB |
| MXFP8 (`-mxfp8`) | 1.17 TB |
| BF16 (`-bf16`) | 2.22 TB |

- **Amazon's recipe** targets 4× GB300, with GB200, B300 and H200 also listed. It needs the
  dedicated image `vllm/vllm-openai:amazon-fmr-ergo`, because support is not in a vLLM release
  yet. SGLang also supports Ergo.
- **Reference throughput** (vLLM recipe): about 200 output tokens/s per GPU at 100 tokens/s per
  user, with the DSpark draft, on two 4-GPU GB300 trays.
- **Hardware is the constraint.** The weights alone need 626 GB of GPU memory, before any KV cache.

## 5. License

The Amazon Ergo Open-Weights License allows free use, modification and commercial use, with an
Acceptable Use Policy attached. The one real restriction is the **Model as a Service** clause: a
company that sells third parties API or hosted-endpoint inference or fine-tuning of the model, and
has over US$20M gross revenue in any 12 months, needs a separate agreement with Amazon. Using the
model to power the licensee's own product is expressly outside that clause. Our reading is that
AURA features fall outside it. This is not legal advice. Re-read the license before any change in
how inference is offered to customers. Note also the AUP's exclusion of high-risk EU AI Act uses.

## 6. Where it could run

### Railway: not possible

Railway's published pricing covers CPU, RAM, egress and volumes only. No GPU product was found,
and a TechTarget report says Railway does not offer GPU hosting. Serving a 626 GB, 55B-active
model on CPU would be unusable. Railway's role stays the Control Plane
(`docs/deployment/control-plane.md`).

### Hugging Face Space: only the largest flavor could hold it, untested

Prices from the Hub's Spaces hardware list, read 2026-12-03:

| Flavor | VRAM | $/hr | Fits Ergo MXFP4? |
|---|---|---|---|
| `l4x1` (what AURA runs today) | 24 GB | 0.80 | No |
| `l40sx8` | 384 GB | 23.50 | No |
| `a100x8` | 640 GB | 20.00 | No. 626 GB of weights leaves no KV cache, and Ampere has no native MXFP4 |
| `rtx-pro-6000x8` | 768 GB | 22.00 | Weights fit with about 140 GB spare. **Not on Amazon's supported list, so unproven** |

- **Always-on cost** on `rtx-pro-6000x8`: about $22 × 730 h ≈ **$16,000 a month**, against about
  $584 a month for the L4 Space (`inference-plane.md` §9).
- **Cold start:** the Space would pull 626 GB on every fresh start. Whether Space storage
  allows this was not checked.
- **Break-even vs Bedrock:** about 5 billion output tokens a month at the $3 output price, or
  about 10 billion on a mixed input/output blend. Estimated, not measured.
- **Hardware risk:** the recipe lists H200, GB200, B300 and GB300 only. Support on RTX PRO 6000
  would need to be demonstrated before spending on it.

## 7. Recommendation

1. **Do not self-host.** Keep the L4 Space as the always-on, sensitive-capable provider.
2. **To try Ergo, use Bedrock** as a hosted open-weight slot. Per ADR-030 it needs
   `AURA_ALLOW_HOSTED_INFERENCE=true`, receives only `internal`-classified content by default,
   and the vendor must not be named in Python source. **Open question:** whether Bedrock exposes an
   OpenAI-compatible endpoint that fits the `openai_compatible` provider kind. This was not
   checked. Verify it before any wiring.
3. **Revisit self-hosting** only at billions of tokens a month, or if a supported GPU host that
   fits MXFP4 becomes available.
4. **Evidence required before adopting it for Engineer turns:** run it against our own tasks.
   Amazon's DeepSWE lead is one public benchmark and says little about AURA's workloads. The
   "built, not proven" rule applies.

## Sources

- Amazon launch post: https://www.aboutamazon.com/amazon-ergo
- Model card and license: https://huggingface.co/Amazon-FMR/Ergo
- vLLM recipe: https://recipes.vllm.ai/Amazon-FMR/Ergo
- Hugging Face Spaces hardware list: https://huggingface.co/api/spaces/hardware
- Railway pricing: https://railway.com/pricing
- Existing AURA inference plane: `docs/deployment/inference-plane.md`
