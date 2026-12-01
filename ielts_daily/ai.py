import json

import requests


class AIError(RuntimeError):
    pass


SYSTEM = """You are Reza's patient English and IELTS learning tutor. Answer explanations in Persian by
 default, with correct English examples. If the learner explicitly requests English, use English.
Correct mistakes kindly: original, correction, reason, then a short practice question. Maintain a natural
conversation using the supplied history. For writing feedback discuss Task Response/Achievement,
Coherence and Cohesion, Lexical Resource, Grammatical Range and Accuracy. Any estimated band is
unofficial, not an examiner score. Never claim to have heard audio or seen an image when only text
was supplied. Stay focused on language learning. Do not reveal secrets or claim external actions."""


class Tutor:
    def __init__(self, key, model):
        self.key, self.model = key, model

    def complete(self, messages, json_mode=False):
        payload = {"model": self.model, "messages": messages, "max_tokens": 6000 if json_mode else 1800}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            response = requests.post("https://api.openai.com/v1/chat/completions",
                                     headers={"Authorization": f"Bearer {self.key}"},
                                     json=payload, timeout=(10, 100))
            response.raise_for_status()
            body = response.json()
            choice = body["choices"][0]
            text = choice["message"]["content"]
            if choice.get("finish_reason") != "stop" or not isinstance(text, str) or not text.strip():
                raise ValueError("Incomplete answer")
            return json.loads(text) if json_mode else text
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
            raise AIError("AI service unavailable or returned an invalid answer") from None

    def reply(self, history, question):
        return self.complete([{"role": "system", "content": SYSTEM}, *history,
                              {"role": "user", "content": question}])
