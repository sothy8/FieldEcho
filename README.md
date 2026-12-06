# FieldEcho

Rice leaf disease detection for an Android demo app. The model classifies a photo of a rice leaf by disease type.

## Train the model (Google Colab)

Notebook: [`notebooks/rice_leaf_disease_training.ipynb`](notebooks/rice_leaf_disease_training.ipynb)

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/sothy8/FieldEcho/blob/main/notebooks/rice_leaf_disease_training.ipynb)

The badge works once the notebook is pushed to GitHub and the repository is public. Otherwise, upload the notebook in Colab with File → Upload notebook.

1. Set the runtime to **T4 GPU**.
2. Pick the dataset with `DATASET` in section 1:

   | `DATASET` | Source | Classes | Kaggle login |
   |---|---|---|---|
   | `"rice-leaf-disease"` (default) | [Rice Leaf Disease Image](https://www.kaggle.com/datasets/nirmalsankalana/rice-leaf-disease-image), 5,932 images | 4 diseases, **no healthy class** | Not needed |
   | `"paddy-doctor"` | [Paddy Doctor](https://www.kaggle.com/competitions/paddy-disease-classification), 10,407 images | 9 diseases + normal | Needed, and you must accept the [competition rules](https://www.kaggle.com/competitions/paddy-disease-classification/rules) |

3. For Paddy Doctor only: in Colab's Secrets panel, add `KAGGLE_API_TOKEN` (new Kaggle tokens), or `KAGGLE_USERNAME` and `KAGGLE_KEY` (from an older `kaggle.json`).
4. Run the cells in order. Outputs are saved to Google Drive in `MyDrive/FieldEcho/rice_model/`.

| Step | What happens |
|---|---|
| Data | About 80/10/10 split per class. Rotated or flipped copies of the same photo are kept in the same split, so the test score isn't inflated |
| Model | EfficientNet-B0 (ImageNet weights) + new classifier head |
| Training | Stage 1: head only, 5 epochs. Stage 2: full fine-tune, up to 25 epochs, cosine learning rate, early stopping |
| Evaluation | Per-class report, confusion matrix, Grad-CAM heatmaps |
| Export | `rice_leaf_classifier_fp16.tflite` (~8 MB), `rice_leaf_classifier_int8.tflite` (~4.5 MB), `labels.txt`, `model_info.json` |

## Using the model in Android

Copy `rice_leaf_classifier_fp16.tflite` and `labels.txt` into `app/src/main/assets/`.

| | |
|---|---|
| Input | `[1, 256, 256, 3]` float32, RGB, raw pixel values **0–255** (do not normalize to 0–1) |
| Resize | Stretch the whole photo to 256×256 with bilinear resize (no center crop) |
| Output | `[1, N]` float32 softmax probabilities, in the order of `labels.txt` (N = 4 for `rice-leaf-disease`, 10 for `paddy-doctor`) |

Classes for `rice-leaf-disease`: `Bacterialblight`, `Blast`, `Brownspot`, `Tungro`.

The model always picks one of its classes, even for healthy leaves or photos that are not rice. Show "not sure" when the top probability is low (for example below 0.6).

## Khmer AI voice chat

After a flight, the farmer can ask about the scanned leaf by text or voice, in the web app or in the Telegram chat that receives the alerts. Answers are spoken back. Khmer is the default everywhere; a question asked in English gets an English answer.

| Part | Runs on | Code |
|---|---|---|
| Speech recognition (ASR) and the language model (LLM) | Google Colab T4 GPU, reached through a Cloudflare quick tunnel | [`notebooks/fieldecho_ai_server_colab.ipynb`](notebooks/fieldecho_ai_server_colab.ipynb) |
| HTTP client for the Colab server, offline detection | Laptop | `backend/ai_client_service.py` |
| Knowledge base search (RAG) and Khmer/English fallback answers | Laptop | `backend/knowledge_service.py`, `backend/data/disease_knowledge_base.json` |
| Chat flow: language, grounding on the last scan, LLM call, fallback, speech | Laptop | `backend/chat_service.py` |
| Text-to-speech (edge-tts) with an audio cache | Laptop (needs internet unless the clip is cached) | `backend/tts_service.py` |
| Telegram text and voice chat (long polling, no public URL needed) | Laptop | `backend/telegram_chat_service.py` |
| Chat panel with microphone, Khmer/English UI toggle | Browser | `mobile/frontend/src/components/ChatPanel.jsx` |

Models on Colab:

| Task | Model |
|---|---|
| Khmer speech recognition | `seanghay/whisper-small-khmer-v2` |
| Khmer or English detection, English speech recognition | `openai/whisper-small` |
| Chat | `SeaLLMs/SeaLLMs-v3-1.5B-Chat` (fp16, fast; the 7B 4-bit model is an option for better Khmer) |
| Speech output (laptop) | edge-tts `km-KH-SreymomNeural`, `en-US-JennyNeural` |

Language rule: a typed question that contains Khmer script, or has no Latin letters, is answered in Khmer; a question in Latin letters only is answered in English. For voice, the language detected by Whisper is used (English only when it is at least 60% sure). The `EN` / `ខ្មែរ` button in the app switches the UI language.

Greetings and thanks (for example "ជំរាបសួរ" or "Hello") get an instant reply without calling the LLM. An LLM answer that reaches the token limit is trimmed to its last full sentence.

If Colab is not reachable, the app and Telegram show "AI offline" and answer from the knowledge base for the last scan. Telegram alert captions are Khmer by default (`TELEGRAM_ALERT_LANGUAGE=en` restores the English caption).

## Demo run steps

1. **Start the Colab AI server.** Open [`notebooks/fieldecho_ai_server_colab.ipynb`](notebooks/fieldecho_ai_server_colab.ipynb) in Colab (File → Upload notebook, or the GitHub link once the repository is public). Runtime → Change runtime type → **T4 GPU**, then Runtime → **Run all**. The first run downloads about 5 GB of models. For better Khmer answers at a slower speed (about 35–40 s per answer), set `LLM_MODEL = "SeaLLMs/SeaLLMs-v3-7B-Chat"` and `LLM_LOAD_IN_4BIT = True` in the `# 5. Configuration` cell (about 17 GB download), then Runtime → **Restart session** and **Run all**.
2. **Paste the URL and secret into `.env`.** If you have no `.env` yet, copy `.env.example` to `.env`. Cell 9 of the notebook prints two lines; put them in `.env`:
   ```
   AI_SERVER_URL=https://<random-name>.trycloudflare.com
   AI_SERVER_SECRET=<secret printed by the notebook>
   ```
3. **Install and build** (once):
   ```bash
   pip install -r requirements.txt
   cd mobile/frontend && npm install && npm run build && cd ../..
   ```
4. **Cache the spoken fallback answers while you still have internet** (before switching the laptop to the drone Wi-Fi):
   ```bash
   python -m backend.chat_service --prewarm-audio
   ```
   It prints how many clips were generated, already cached or failed. Rate-limited clips (edge-tts HTTP 429) are retried automatically up to 3 times; if some still failed, run it again.
5. **Start the server:**
   ```bash
   python start_demo.py
   ```
   The banner shows `AI server : <name>.trycloudflare.com` and `Telegram chat: on`.
6. **Chat in the app.** Open `http://127.0.0.1:8000` on the laptop. Fly and scan a leaf (or open **ពិនិត្យស្លឹក** (Leaf Lab), pick a sample and tap **វិភាគស្លឹក** (Analyze)), then tap **ជជែក AI** (AI Chat) in the FPV view, **ជជែកជាមួយ AI** in the lab top bar, or **សួរ AI** (Ask AI) on the scan result. Type a question or tap the microphone, speak, and tap again to send. Your own recording gets a ▶ button so you can listen to it again. The microphone only works on `localhost` or HTTPS. On a phone opened at `http://<laptop-IP>:8000`, use text chat or Telegram, or enable Chrome's `chrome://flags/#unsafely-treat-insecure-origin-as-secure` for that address.
7. **Chat in Telegram.** Set the bot token and chat ID in the app's Telegram dialog (or `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env`; `TELEGRAM_CHAT_ENABLED=true`). In that chat, send `/start`, then a text question or a voice message to the bot. The bot replies with text and a voice note. It only answers the configured chat ID.
8. **If Colab disconnects**, run all cells in the notebook again, paste the new `AI_SERVER_URL` (and the secret, if it changed) into `.env`, and restart `python start_demo.py`. Until then the app shows "AI offline" and both the app and Telegram answer from the knowledge base.
