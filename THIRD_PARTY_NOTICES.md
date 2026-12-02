# Third-party notices

The MIT license in `LICENSE` applies to BioSentry project code and
documentation authored for this repository. It does not replace the licenses
for third-party models, datasets, or libraries.

## Gemma 4 E2B

BioSentry's AI coach uses Google's Gemma 4 E2B model through Ollama. Gemma 4 is
licensed under the Apache License, Version 2.0. The model weights are obtained
separately with `ollama pull gemma4:e2b`; this repository does not include the
model weights.

- Model: [Gemma 4 E2B](https://ollama.com/library/gemma4)
- License: [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0)
- Google model information: [Gemma 4](https://developers.google.com/edge/litert-lm/models/gemma-4)

## Training dataset

The training workflow uses the public **Anthropometry and Ergonomics** dataset
from JatinkInnovision, whose dataset card identifies it as Apache-2.0. The
dataset copy and selected records are third-party content and are not relicensed
under BioSentry's MIT license.

- Dataset: [JatinkInnovision/Anthropometry_Ergonomics](https://huggingface.co/datasets/JatinkInnovision/Anthropometry_Ergonomics)
- License: Apache-2.0, per the upstream dataset card
