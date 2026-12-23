import requests
import json
import math


MAX_CONTEXT=2048
MAX_OUTPUT=256
SAFETY_MARGIN=64

INPUT_BUDGET=MAX_CONTEXT-(MAX_OUTPUT+SAFETY_MARGIN)


class LLMError(Exception):
    """Ollama could not provide a usable assistant reply."""

URL = "http://localhost:11434/api/chat"

# Load the original V2 system prompt
with open("train_v2.jsonl", "r", encoding="utf-8") as f:
    sample = json.loads(f.readline())

system_prompt = sample["messages"][0]["content"]

def estimate_tokens(messages):
    c=0
    for i in messages:
        c+=math.ceil(len(i["content"])/4)
        c+=5
    return c

def trim_messages(messages):
    messages=messages.copy()
    while estimate_tokens(messages)>INPUT_BUDGET:
        i=2
        while i < len(messages) and messages[i]["role"]!="user":
            i+=1
        if i >=len(messages):
            break
        del messages[1:i]
    return messages


def inference(messages):
    try:
        messages=trim_messages(messages)
        if estimate_tokens(messages)>INPUT_BUDGET:
            raise LLMError("Please shorten your request or narrow your search.")
        payload = {
            "model": "transport_v2",
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": 0
            }
        }

        response = requests.post(
            URL,
            json=payload,
            timeout=120
        )

        response.raise_for_status()
        body = response.json()
    # Keep the original cause for debugging while giving callers one error type.
    except requests.Timeout as e:
        raise LLMError("The request to Ollama timed out. Please try again.") from e
    except requests.ConnectionError as e:
        raise LLMError("Could not connect to Ollama. Check that Ollama is running and try again.") from e
    except requests.HTTPError as e:
        raise LLMError(f"Ollama returned HTTP {response.status_code}. Check the Ollama logs for details.") from e
    except requests.exceptions.JSONDecodeError as e:
        raise LLMError("Ollama returned invalid JSON. Please try again.") from e
    except requests.RequestException as e:
        raise LLMError("The request to Ollama failed. Please try again.") from e

    # Valid JSON can still have missing fields or the wrong data types.
    try:
        content = body["message"]["content"]
    except (KeyError, TypeError) as e:
        raise LLMError("Ollama returned an unexpected message format.") from e
    if not isinstance(content, str) or not content.strip():
        raise LLMError("Ollama returned no usable text. Please try again.")
    return content


if __name__ == "__main__":
    query = input("You: ")

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": query}
    ]

    try:
        print("Assistant:", inference(messages))
    except LLMError as e:
        print("Error:", e)
