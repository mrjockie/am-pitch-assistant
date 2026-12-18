"""Offline (LLM_PROVIDER=fake) handlers for Phase 3 prompts. Deterministic and built only from the inputs,
so the output stays grounded; wording is plain template text, not Claude quality."""
from __future__ import annotations

import json
import re
from typing import Any

T = {
    "en": {
        "agenda": "Agenda", "agenda_items": ["Our understanding of your situation", "Key challenges", "Proposed solution",
                                             "Roadmap and outcomes", "Next steps"],
        "context": "What we understand about {client}", "challenge": "Challenge: {s}", "solution": "{name}: one integrated solution",
        "roadmap": "A low-risk path: prove value first, then scale", "outcomes": "Expected outcomes",
        "next": "Proposed next steps", "closing": "Thank you — let's discuss", "component": "{p}: {role}",
        "discussion": "Questions for you", "role": "helps with: {qs}", "headline": "Turn {client}'s key challenges into measurable results with Telkomsel data",
        "assumption": "Business impact for {client} to be estimated together during the PoC",
        "steps": [("Proof of concept", "Test on historical data and agree success metrics"),
                  ("Pilot", "Run live on one product line or region"), ("Scale", "Roll out and monitor")],
        "next_steps": ["Agree the priority problems and success metrics", "Share sample data for a proof of concept",
                       "Plan a technical session with your IT team"],
        "q": "How do you handle this today: {s}?", "open": "Thank you for your time. Today we would like to understand your priorities and share how Telkomsel data could help.",
        "close": "To summarise: we propose to start small with a proof of concept and agree success metrics together.",
        "obj": [("Is our customer data safe?", "Consent-based processing; only results are returned"),
                ("How much integration effort is needed?", "Standard REST API and sandbox access"),
                ("What results can we expect?", "We will measure them together in the proof of concept")],
        "notes": "Explain the point in the client's terms and ask whether it matches their experience.",
    },
    "id": {
        "agenda": "Agenda", "agenda_items": ["Pemahaman kami tentang situasi Anda", "Tantangan utama", "Usulan solusi",
                                             "Roadmap dan hasil", "Langkah berikutnya"],
        "context": "Pemahaman kami tentang {client}", "challenge": "Tantangan: {s}", "solution": "{name}: satu solusi terintegrasi",
        "roadmap": "Jalur berisiko rendah: buktikan nilai dulu, lalu perluas", "outcomes": "Hasil yang diharapkan",
        "next": "Usulan langkah berikutnya", "closing": "Terima kasih — mari berdiskusi", "component": "{p}: {role}",
        "discussion": "Pertanyaan untuk Anda", "role": "membantu mengatasi: {qs}", "headline": "Mengubah tantangan utama {client} menjadi hasil terukur dengan data Telkomsel",
        "assumption": "Dampak bisnis untuk {client} diestimasi bersama saat PoC",
        "steps": [("Proof of concept", "Uji pada data historis dan sepakati ukuran keberhasilan"),
                  ("Pilot", "Jalankan langsung pada satu lini produk atau wilayah"), ("Perluasan", "Implementasi penuh dan pemantauan")],
        "next_steps": ["Sepakati masalah prioritas dan ukuran keberhasilan", "Bagikan contoh data untuk proof of concept",
                       "Jadwalkan sesi teknis dengan tim IT Anda"],
        "q": "Bagaimana Anda menangani hal ini saat ini: {s}?", "open": "Terima kasih atas waktunya. Hari ini kami ingin memahami prioritas Anda dan berbagi bagaimana data Telkomsel dapat membantu.",
        "close": "Sebagai ringkasan: kami mengusulkan memulai dengan proof of concept dan menyepakati ukuran keberhasilan bersama.",
        "obj": [("Apakah data nasabah kami aman?", "Pemrosesan berbasis persetujuan (consent); hanya hasil yang dikirim"),
                ("Seberapa besar upaya integrasinya?", "REST API standar dan akses sandbox"),
                ("Hasil apa yang bisa kami harapkan?", "Kita ukur bersama dalam proof of concept")],
        "notes": "Jelaskan poin ini dengan bahasa klien dan tanyakan apakah sesuai dengan pengalaman mereka.",
    },
}


def _lang(v: dict) -> str:
    return "id" if "indonesia" in (v.get("language_name") or "").lower() else "en"


def _problems(text: str) -> list[dict]:
    out = []
    for m in re.finditer(r"^(Q\d+): (.*?)(?:\s*(\[S\d+\]\s*)+)?$\n(?:.*\n)*?\s+Selected products: (.*)$", text, re.M):
        qid, stmt, _, prods = m.group(1), m.group(2).strip(), m.group(3), m.group(4)
        line = text[m.start():text.find("\n", m.start())]
        out.append({"qid": qid, "statement": re.sub(r"\s*\[S\d+\]", "", stmt).strip(),
                    "sids": re.findall(r"\[(S\d+)\]", line),
                    "products": [] if prods.startswith("GAP") else [p.strip() for p in prods.split(",") if p.strip()]})
    return out


def _passages(text: str) -> list[dict]:
    return [{"pid": pid, "product": prod, "text": body}
            for pid, prod, body in re.findall(r'<passage id="(P\d+)" product="([^"]*)"[^>]*>\n(.*?)\n</passage>', text, re.S)]


def _short(s: str, n: int = 70) -> str:
    s = s.strip().rstrip(".")
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + "…"


def fake_integrated_solution(v: dict[str, Any]) -> dict:
    t, client = T[_lang(v)], v["client_name"]
    problems, passages = _problems(v["problems"]), _passages(v["passages"])
    products = list(dict.fromkeys(p for q in problems for p in q["products"]))
    components, outcomes = [], []
    for prod in products:
        qs = [q["qid"] for q in problems if prod in q["products"]]
        pids = [p["pid"] for p in passages if p["product"] == prod]
        first = next(q["statement"] for q in problems if prod in q["products"])
        components.append({"product_name": prod, "role": t["role"].format(qs=_short(first, 70).lower()), "problem_ids": qs,
                           "passage_ids": pids[:2]})
        for p in passages:
            if p["product"] != prod:
                continue
            line = next((x.strip(" -•") for x in p["text"].splitlines() if re.search(r"\d+\s?%", x)), None)
            if line:
                outcomes.append({"text": f"{prod}: {_short(line, 140)}", "problem_ids": qs[:1], "passage_ids": [p["pid"]],
                                 "is_assumption": False})
                break
    outcomes.append({"text": t["assumption"].format(client=client), "problem_ids": [], "passage_ids": [], "is_assumption": True})
    roadmap_pids = [p["pid"] for p in passages if re.search(r"(poc|pilot|phase|sandbox)", p["text"], re.I)][:2]
    return {
        "name": " + ".join(products[:3]) or "Telkomsel Data Solution",
        "headline": t["headline"].format(client=client),
        "summary": " ".join(f"{q['qid']}: {_short(q['statement'], 90)}." for q in problems[:4]),
        "components": components,
        "how_it_fits_together": " → ".join(products) or "-",
        "implementation": [{"name": n, "duration": None, "activities": [a], "passage_ids": roadmap_pids if i == 0 else []}
                           for i, (n, a) in enumerate(t["steps"])],
        "outcomes": outcomes,
        "assumptions": [t["assumption"].format(client=client)],
        "gaps": [{"problem_id": q["qid"], "note": "-"} for q in problems if not q["products"]],
        "next_steps": t["next_steps"],
    }


def _slide(kind, title, bullets=None, notes="", pids=None, sids=None, qids=None, subtitle=None):
    return {"kind": kind, "title": title, "subtitle": subtitle, "bullets": bullets or [], "notes": notes,
            "passage_ids": pids or [], "source_ids": sids or [], "problem_ids": qids or []}


def fake_deck_content(v: dict[str, Any]) -> dict:
    t, client = T[_lang(v)], v["client_name"]
    target = int(v.get("slide_target") or 12)
    sol = json.loads(v["solution"])
    problems = _problems(v["problems"])
    ctx_lines = [l for l in v["context"].splitlines() if l.startswith("Client overview:") or l.startswith("- ")]
    ctx_bullets = [_short(re.sub(r"\s*\[S\d+\]", "", l.replace("Client overview:", "")), 110) for l in ctx_lines][:4]
    ctx_sids = list(dict.fromkeys(re.findall(r"\[(S\d+)\]", " ".join(ctx_lines))))
    head = [
        _slide("title", sol["headline"], subtitle=client, notes=t["notes"]),
        _slide("agenda", t["agenda"], t["agenda_items"], t["notes"]),
        _slide("context", t["context"].format(client=client), ctx_bullets, t["notes"], sids=ctx_sids),
    ]
    problem_slides = [_slide("problem", t["challenge"].format(s=_short(q["statement"], 60)), [_short(q["statement"], 120)],
                             t["notes"], sids=q["sids"], qids=[q["qid"]]) for q in problems]
    solution = _slide("solution", t["solution"].format(name=sol["name"]),
                      [f"{c['product_name']} — {c['role']}" for c in sol["components"]][:5], t["notes"],
                      pids=[p for c in sol["components"] for p in c["passage_ids"]][:4])
    comps = [_slide("component", t["component"].format(p=c["product_name"], role=c["role"]),
                    [_short(c["role"], 100)], t["notes"], pids=c["passage_ids"], qids=c["problem_ids"]) for c in sol["components"]]
    tail = [
        _slide("roadmap", t["roadmap"], [f"{s['name']}: {'; '.join(s['activities'])}" for s in sol["implementation"]], t["notes"],
               pids=[p for s in sol["implementation"] for p in s["passage_ids"]]),
        _slide("outcomes", t["outcomes"], [o["text"] for o in sol["outcomes"]][:5], t["notes"],
               pids=[p for o in sol["outcomes"] for p in o["passage_ids"]]),
        _slide("next_steps", t["next"], sol["next_steps"], t["notes"]),
        _slide("closing", t["closing"], [], t["notes"]),
    ]
    budget = target - len(head) - len(tail) - 1
    middle: list[dict] = []
    for i in range(max(len(problem_slides), len(comps))):
        for group in (problem_slides, comps):
            if i < len(group) and len(middle) < budget:
                middle.append(group[i])
    while len(middle) < budget:
        middle.append(_slide("discussion", t["discussion"], [t["q"].format(s=_short(q["statement"], 60)) for q in problems[:3]], t["notes"]))
    probs = [s for s in middle if s["kind"] == "problem"]
    rest = [s for s in middle if s["kind"] != "problem"]
    return {"slides": head + probs + [solution] + rest + tail}


def fake_pitch_script(v: dict[str, Any]) -> dict:
    t = T[_lang(v)]
    slides = json.loads(v["slides"])
    sections = [{"slide_no": i, "title": s["title"], "minutes": 2 if s["kind"] in ("problem", "solution") else 1,
                 "talk_track": " ".join([s["title"] + "."] + s.get("bullets", [])[:3] + [s.get("notes") or ""]).strip(),
                 "transition": None} for i, s in enumerate(slides, start=1)]
    problems = [s for s in slides if s["kind"] == "problem"]
    return {"opening": t["open"], "sections": sections,
            "discovery_questions": [t["q"].format(s=_short(s["bullets"][0] if s["bullets"] else s["title"], 80)) for s in problems][:6],
            "objections": [{"objection": o, "response": r, "passage_ids": []} for o, r in t["obj"]],
            "closing": t["close"]}


def fake_slide_regenerate(v: dict[str, Any]) -> dict:
    slide = json.loads(v["slide"])
    instr = v.get("instruction", "").lower()
    if "short" in instr or "singkat" in instr:
        slide["bullets"] = slide["bullets"][:2]
    slide["title"] = slide["title"].rstrip(" ✱") + " ✱"
    return {"slide": slide, "talk_track": f"(revised: {v.get('instruction', '')}) " + (v.get("talk_track") or ""), "transition": None}


def fake_script_part(v: dict[str, Any]) -> dict:
    current = json.loads(v["current"]) if v.get("current") else None
    part = v["part"]
    if part in ("opening", "closing"):
        return {"text": f"(revised) {current or ''}".strip()}
    if part == "discovery_questions":
        return {"questions": [f"{q} (revised)" for q in (current or [])] or ["What matters most to you this year?"]}
    return {"objections": current or []}


def _translate(obj, mapping):
    if isinstance(obj, str):
        out = obj
        for a, b in mapping:
            out = re.sub(rf"(?i)\b{re.escape(a)}\b", b, out)
        return out
    if isinstance(obj, list):
        return [_translate(x, mapping) for x in obj]
    if isinstance(obj, dict):
        return {k: (v if k.endswith("_ids") or k in ("kind", "slide_no", "minutes", "is_assumption", "product_name")
                    else _translate(v, mapping)) for k, v in obj.items()}
    return obj


def fake_translate_draft(v: dict[str, Any]) -> dict:
    """Offline 'translation' only swaps glossary terms (marked so nobody mistakes it for a real translation)."""
    to_id = "indonesia" in (v.get("language_name") or "").lower()
    mapping = []
    for line in v.get("glossary", "").splitlines():
        m = re.match(r"- (.*?) → (.*)$", line)
        if m and m.group(2) != "keep":
            en, id_ = (re.sub(r"\s*\(.*?\)", "", x).strip() for x in m.groups())
            mapping.append((en, id_) if to_id else (id_, en))
    d = _translate(json.loads(v["draft"]), mapping)
    tag = "[ID]" if to_id else "[EN]"
    for s in d["slides"]:
        s["title"] = f"{tag} {s['title']}"
    return d


HANDLERS = {
    "integrated_solution": fake_integrated_solution,
    "deck_content": fake_deck_content,
    "pitch_script": fake_pitch_script,
    "slide_regenerate": fake_slide_regenerate,
    "script_part": fake_script_part,
    "translate_draft": fake_translate_draft,
}
