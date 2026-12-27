"""Bounded, draft-only reply generation. No raw feedback or identity goes to Ollama."""
import json
import urllib.request
import urllib.error

LANGUAGES = {
    "en": ("Thank you for sharing your feedback.", "We're glad you enjoyed your stay.", "We're sorry that your stay did not fully meet your expectations.", "We appreciate the opportunity to learn from your experience.", "Thank you for helping us improve. We hope to welcome you again."),
    "hr": ("Hvala vam što ste podijelili svoje dojmove.", "Drago nam je što ste uživali u boravku.", "Žao nam je što vaš boravak nije u potpunosti ispunio očekivanja.", "Cijenimo priliku da učimo iz vašeg iskustva.", "Hvala vam što nam pomažete da budemo bolji. Nadamo se ponovnom susretu."),
    "de": ("Vielen Dank für Ihre Rückmeldung.", "Es freut uns, dass Ihnen Ihr Aufenthalt gefallen hat.", "Es tut uns leid, dass Ihr Aufenthalt Ihre Erwartungen nicht vollständig erfüllt hat.", "Wir schätzen die Gelegenheit, aus Ihrer Erfahrung zu lernen.", "Danke, dass Sie uns helfen, besser zu werden. Wir würden Sie gerne wieder begrüßen."),
    "it": ("Grazie per aver condiviso la sua opinione.", "Siamo lieti che abbia apprezzato il soggiorno.", "Ci dispiace che il soggiorno non abbia soddisfatto pienamente le sue aspettative.", "Apprezziamo l'opportunità di imparare dalla sua esperienza.", "Grazie per aiutarci a migliorare. Speriamo di accoglierla nuovamente."),
    "es": ("Gracias por compartir su opinión.", "Nos alegra que haya disfrutado de su estancia.", "Lamentamos que su estancia no haya cumplido plenamente sus expectativas.", "Agradecemos la oportunidad de aprender de su experiencia.", "Gracias por ayudarnos a mejorar. Esperamos volver a recibirle."),
    "ja": ("ご感想をお寄せいただき、ありがとうございます。", "ご滞在をお楽しみいただけたことを嬉しく思います。", "ご滞在がご期待に十分沿えず、申し訳ございません。", "貴重なご意見から学ぶ機会をいただき、感謝いたします。", "今後のサービス向上に努めてまいります。またのお越しをお待ちしております。"),
}
# Topic labels are general, not assertions about what happened.
TOPICS = {
    "cleanliness": ("cleanliness","čistoća","Sauberkeit","pulizia","limpieza","清潔さ"),
    "noise": ("noise","buka","Lärm","rumore","ruido","騒音"),
    "maintenance": ("room maintenance","održavanje sobe","Zimmerzustand","manutenzione","mantenimiento","設備"),
    "service": ("service","usluga","Service","servizio","servicio","接客"),
    "wifi": ("Wi-Fi","Wi-Fi","WLAN","Wi-Fi","Wi-Fi","Wi-Fi"),
    "food": ("food and breakfast","hrana i doručak","Essen und Frühstück","cibo e colazione","comida y desayuno","食事と朝食"),
}
MENTIONS = (
    "We appreciate your comments about {}.", "Cijenimo vaše primjedbe vezane uz: {}.", "Wir danken Ihnen für Ihre Hinweise zu: {}.",
    "Apprezziamo i suoi commenti su: {}.", "Agradecemos sus comentarios sobre: {}.", "{}に関するご意見もありがとうございます。"
)

def validate(payload):
    if not isinstance(payload, dict) or set(payload) != {"language", "rating", "topics", "engine"}:
        raise ValueError("Expected language, rating, topics and engine only")
    language, rating, topics, engine = (payload[k] for k in ("language", "rating", "topics", "engine"))
    if not isinstance(language, str) or language not in LANGUAGES or type(rating) is not int or not 1 <= rating <= 5:
        raise ValueError("Invalid language or rating")
    if not isinstance(topics, list) or len(topics) > len(TOPICS) or any(not isinstance(t, str) or t not in TOPICS for t in topics) or len(set(topics)) != len(topics):
        raise ValueError("Invalid topics")
    if engine not in ("template", "ollama"):
        raise ValueError("Invalid engine")
    return language, rating, topics, engine

def template(language, rating, topics):
    opening, positive, apology, neutral, ending = LANGUAGES[language]
    idx = list(LANGUAGES).index(language)
    parts = [opening, positive if rating >= 4 else apology if rating <= 2 else neutral]
    if topics:
        parts.append(MENTIONS[idx].format(", ".join(TOPICS[t][idx] for t in topics)))
    parts.append(ending)
    return ("" if language == "ja" else " ").join(parts)

def ollama(language, rating, topics, model, port):
    # Fixed loopback endpoint, no redirects and no system proxy. Only enumerated values enter prompt.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    data = {"model": model, "stream": False, "options": {"temperature": 0.3, "num_predict": 220},
            "prompt": "Write one concise hospitality review reply in language code " + language +
            ". Rating: " + str(rating) + "/5. Topics: " + ", ".join(topics) +
            ". Do not invent incidents, personal details, refunds, guarantees, or actions already taken. "
            "Thank the guest; acknowledge concerns when appropriate. Output the reply only."}
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/generate", json.dumps(data).encode(), {"Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(req, timeout=40) as response:
        result = json.loads(response.read(65537))
    draft = result.get("response") if isinstance(result, dict) else None
    if not isinstance(draft, str) or not 10 <= len(draft.strip()) <= 2000:
        raise ValueError("Invalid local model output")
    return draft.strip()

def generate(payload, model=None, port=11434):
    language, rating, topics, engine = validate(payload)
    if engine == "ollama" and model:
        try:
            return {"draft": ollama(language, rating, topics, model, port), "source": "ollama"}
        except (OSError, ValueError, urllib.error.URLError):
            pass
    return {"draft": template(language, rating, topics), "source": "template",
            "fallback": engine == "ollama"}
