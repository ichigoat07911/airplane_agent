import requests
import json

URL="http://localhost:11434/api/chat"

MODEL_NAME="transport_v2"

with open ("train_v2.jsonl","r",encoding="utf-8") as f:
    sample=json.loads(f.readline())
system_prompt=sample["messages"][0]["content"]

def inference(query):
    messages=[{
        "role":"system",
        "content":system_prompt
    },
    {
        "role":"user",
        "content":query
    }
    ]

    payload={
        "model":"transport_v2",
        "messages":messages,
        "stream":False,
        "options":{
            "temperature":0
        }
    }

    response=requests.post(
        URL,
        json=payload,
        timeout=120
    )

    response.raise_for_status()
    return response.json()["message"]["content"]


import requests
import json

# Local Ollama API endpoint
URL = "http://localhost:11434/api/chat"

# Load the original V2 system prompt
with open("train_v2.jsonl", "r", encoding="utf-8") as f:
    sample = json.loads(f.readline())

system_prompt = sample["messages"][0]["content"]


def inference(query):

    messages = [
        {
            "role": "system",
            "content": system_prompt
        },
        {
            "role": "user",
            "content": query
        }
    ]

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

    return response.json()["message"]["content"]


if __name__ == "__main__":

    query = input("You: ")

    result = inference(query)

    print("Assistant:", result)