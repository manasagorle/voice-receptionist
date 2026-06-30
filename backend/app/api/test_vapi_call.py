import httpx

payload = {
    "message": {
        "toolCalls": [
            {
                "id": "test_call_123",
                "function": {
                    "name": "find_slots",
                    "arguments": '{"department": "Cardiology"}'
                }
            }
        ]
    }
}

r = httpx.post("http://127.0.0.1:8000/api/vapi-tools/find_slots", json=payload)
print(r.status_code)
print(r.json())