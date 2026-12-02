"""QLoRA fine-tune Gemma 4 E2B IT on the prepared public ergonomics subset.

Run on a Linux CUDA environment with access to the gated Gemma 4 model.
"""

import os
from pathlib import Path

from datasets import load_dataset
from peft import LoraConfig
from transformers import AutoModelForMultimodalLM, AutoProcessor, BitsAndBytesConfig
from trl import SFTConfig, SFTTrainer

ROOT = Path(__file__).resolve().parents[1]
MODEL_ID = "google/gemma-4-E2B-it"
DATA_DIR = ROOT / "data" / "processed"
OUTPUT_DIR = ROOT / "training" / "output" / "gemma-4-e2b-biosentry"


def main():
    if not (DATA_DIR / "train.jsonl").exists():
        raise SystemExit("Run python training/prepare_dataset.py first.")
    if not os.environ.get("HF_TOKEN"):
        raise SystemExit("Set HF_TOKEN after accepting Google's Gemma license on Hugging Face.")

    processor = AutoProcessor.from_pretrained(MODEL_ID, token=os.environ["HF_TOKEN"])
    quantization = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype="bfloat16",
        bnb_4bit_use_double_quant=True,
    )
    model = AutoModelForMultimodalLM.from_pretrained(
        MODEL_ID,
        token=os.environ["HF_TOKEN"],
        quantization_config=quantization,
        device_map="auto",
        dtype="auto",
    )
    dataset = load_dataset(
        "json",
        data_files={
            "train": str(DATA_DIR / "train.jsonl"),
            "validation": str(DATA_DIR / "validation.jsonl"),
        },
    )
    trainer = SFTTrainer(
        model=model,
        processing_class=processor,
        train_dataset=dataset["train"],
        eval_dataset=dataset["validation"],
        peft_config=LoraConfig(
            r=8,
            lora_alpha=16,
            lora_dropout=0.05,
            bias="none",
            task_type="CAUSAL_LM",
            target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        ),
        args=SFTConfig(
            output_dir=str(OUTPUT_DIR),
            max_length=1024,
            completion_only_loss=True,
            num_train_epochs=3,
            per_device_train_batch_size=1,
            per_device_eval_batch_size=1,
            gradient_accumulation_steps=8,
            learning_rate=2e-4,
            lr_scheduler_type="cosine",
            warmup_ratio=0.05,
            logging_steps=5,
            eval_strategy="epoch",
            save_strategy="epoch",
            save_total_limit=2,
            gradient_checkpointing=True,
            bf16=True,
            optim="paged_adamw_8bit",
            report_to="none",
            seed=42,
        ),
    )
    trainer.train()
    trainer.save_model(OUTPUT_DIR / "adapter")
    processor.save_pretrained(OUTPUT_DIR / "adapter")
    print(f"Saved Gemma 4 QLoRA adapter to {OUTPUT_DIR / 'adapter'}")


if __name__ == "__main__":
    main()
