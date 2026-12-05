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
