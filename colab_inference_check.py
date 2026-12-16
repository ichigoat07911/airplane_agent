# Paste this entire cell into the existing Colab runtime after training.
# Uses the loaded model, tokenizer and mapped dataset. No training or tool execution.
import json
import re
import torch
from unsloth import FastLanguageModel


def check_transport_model(model, tokenizer, dataset, trainer=None):
    FastLanguageModel.for_inference(model)
    model.eval()
    system = dataset[0]["messages"][0]
    assert system["role"] == "system"
    print("Active adapters:", getattr(model, "active_adapters", "unknown"))
    print("Training tool names:", sorted({row["messages"][3]["name"] for row in dataset}))
    print("Tool tag IDs:", tokenizer.encode("<tool_call>", add_special_tokens=False))

    # Compare a few original examples against the trainer's actual tokenized rows.
    # Only draw conclusions if the rows align. Packing or shuffling can change order.
    seen = set()
    for i, row in enumerate(dataset):
        messages = row["messages"]
        name = messages[3]["name"]
        if name in seen:
            continue
        seen.add(name)
        full = tokenizer(row["text"], add_special_tokens=False)["input_ids"]
        prompt = tokenizer.apply_chat_template(messages[:2], tokenize=False, add_generation_prompt=True)
        prefix = tokenizer(prompt, add_special_tokens=False)["input_ids"]
        print(f"\n{name}: prompt {len(prefix)}, full example {len(full)} tokens")
        if trainer is not None and i < len(trainer.train_dataset):
            ids = trainer.train_dataset[i].get("input_ids")
            if ids is not None:
                ids = list(ids)
                recorded = tokenizer.decode(ids, skip_special_tokens=False)
                if ids == full[:len(ids)] and len(ids) < len(full):
                    print("Confirmed truncated row. Retained tokens:", len(ids))
                print("Trainer row contains complete call:", messages[2]["content"] in recorded,
                      "| complete answer:", messages[4]["content"] in recorded)
        if len(seen) == 4:
            break

    cases = [
        ("Check status for PNR TAWQFQ.", "getpnr_status", {"pnr": "TAWQFQ"}),
        ("Can you check the status of booking reference K7D2M9?", "getpnr_status", {"pnr": "K7D2M9"}),
        ("Show me flights from Delhi to Mumbai?", "search_route", {"origin": "DEL", "destination": "BOM"}),
        ("Cancel my booking with PNR X7Q9B2.", "canceltickets", {"pnr": "X7Q9B2"}),
        ("Book 2 tickets at schedule ID 417 for Mira Shah, age 28.", "book_ticket",
         {"schedule_id": 417, "passenger_name": "Mira Shah", "passenger_age": 28, "seats_required": 2}),
    ]
    for query, name, args in cases:
        prompt = tokenizer.apply_chat_template(
            [system, {"role": "user", "content": query}],
            tokenize=False, add_generation_prompt=True,
        )
        batch = tokenizer(prompt, add_special_tokens=False, return_tensors="pt").to(model.device)
        with torch.inference_mode():
            output = model.generate(**batch, max_new_tokens=128, do_sample=False, use_cache=True)
        tokens = output[0, batch["input_ids"].shape[1]:]
        # Preserve tool tags even if the tokenizer treats them as special tokens.
        raw = tokenizer.decode(tokens, skip_special_tokens=False)
        print("\n", query, "\n", repr(raw))
        text = raw.removesuffix(tokenizer.eos_token or "").strip()
        match = re.fullmatch(r"<tool_call>\s*(.*?)\s*</tool_call>", text, re.S)
        try:
            call = json.loads(match.group(1) if match else text)
        except json.JSONDecodeError:
            print("No single JSON call found")
            continue
        print("Correct tool and arguments:", call == {"name": name, "arguments": args},
              "| tags present:", bool(match))


check_transport_model(model, tokenizer, dataset, globals().get("trainer"))
