# FieldEcho: Problem Statement, Solution and Objectives

## 1. Problem statement

Rice is the main crop of Cambodia's rural economy. Our Srov AI proposal cites rice at 66.6% of cropped land and about 1.85 million farming households (confirm the sources before submission). Leaf diseases such as bacterial leaf blight, rice blast, brown spot and tungro can spread through a field in days. Farmers lose yield because the problem is found late or handled wrongly. Four gaps cause this:

1. **Late detection.** Walking a large paddy to find early symptoms is slow and tiring. Infected patches are often seen only after the disease has spread.
2. **Few experts, long distances.** Plant specialists work in provincial centres. A farmer in a remote village has no quick way to get a diagnosis.
3. **Tools that don't fit farmers.** Most agriculture apps assume English, long reading and a fast connection. Many farmers prefer to speak and listen in Khmer.
4. **No shared warning.** A diagnosis stays with one farmer. Neighbours and agriculture officers learn about an outbreak late.

## 2. Proposed solution

FieldEcho is a Khmer-first system that scans rice fields from a drone, diagnoses leaf disease with AI, and lets the farmer ask follow-up questions by voice.

| Step | What happens | How |
|---|---|---|
| 1. Scan | A drone camera (or a phone photo) captures rice leaves. | Drone stream and image upload in the web app |
| 2. Diagnose | An image model names the disease and gives a confidence score. Low-confidence results are shown as "not sure". | EfficientNet-B0 classifier, 4 disease classes |
| 3. Alert | A Khmer alert with the disease, risk level and first actions goes to the farmer's Telegram. | Telegram bot, Khmer captions |
| 4. Ask | The farmer asks a follow-up question by voice or text, in Khmer or English. | Speech recognition (Whisper, Khmer-tuned) |
| 5. Answer | The answer is grounded in a disease knowledge base for the scanned disease, not invented by the model. | Retrieval from the knowledge base, then a language model (SeaLLMs) |
| 6. Listen | The answer is spoken aloud in Khmer. | edge-tts Khmer voice |

**Design choices that matter**
- **Khmer first.** Alerts, answers, speech and the interface default to Khmer. English is used when the farmer asks in English.
- **GPU work off the laptop.** Speech recognition and the language model run on a Colab GPU. The laptop keeps the drone, alerts and knowledge base running, so a Colab outage does not stop them.
- **Works when AI is offline.** If the AI server cannot be reached, the app answers from the knowledge base for the last scan, and shows "AI offline".
- **Grounded answers.** The model gets the scan result and the matching disease entry. This limits wrong advice.
- **Cloud-ready.** Each AI part sits behind a provider setting, so Huawei Cloud services (ModelArts, MaaS, speech) can replace the Colab models without changing the app.

## 3. Objectives

**General objective:** help Cambodian rice farmers find leaf disease earlier and act on it correctly, in their own language, with little reading or typing.

**Specific objectives**

| # | Objective | How we check it |
|---|---|---|
| 1 | Detect four rice leaf diseases from a drone or phone image. | Accuracy and per-class results on the held-out test split (report the measured numbers; we have not yet recorded a target) |
| 2 | Avoid confident wrong diagnoses. | Results below the 0.60 confidence threshold are shown as "not sure" |
| 3 | Deliver a Khmer alert to the farmer's phone after a scan. | Alert arrives in Telegram with disease, risk and first actions |
| 4 | Answer Khmer and English questions by voice and text, grounded in the knowledge base. | Test set of farmer questions per disease, reviewed by a native Khmer speaker |
| 5 | Speak every answer in Khmer. | Audio plays in the web app and in Telegram |
| 6 | Keep working without the AI server or internet. | Offline test: knowledge-base answer and cached audio still work |
| 7 | Respond fast enough for field use. | Time from question to answer, measured on the Colab GPU (target to set after the first live run) |
| 8 | Be ready to move to Huawei Cloud. | Provider settings allow swapping the AI parts without app changes |

## 4. Scope and limits (be upfront with the judges)

- The image model knows four diseases and always picks one of them, even for healthy or non-rice leaves. The confidence threshold reduces, but does not remove, this.
- Khmer answer quality and speech recognition accuracy have not been measured with farmers yet. A native speaker should review the Khmer text.
- The Colab server and the tunnel URL change each session, so it suits a demo and pilot, not production.
- Community outbreak mapping (Srov AI) is not part of this build.
