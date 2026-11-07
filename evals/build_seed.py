"""Generate the `seed` suite: `python -m evals.build_seed` rewrites evals/datasets/seed/.

Everything here is fictional (persona, friends, clubs, companies); real city
names only. Deterministic: the same code writes byte-identical files.

Timeline starts 2026-11-10 (after the first replay), because the as-of rule
also requires `recorded_at <= as_of` (ARCHITECTURE §5) and `recorded_at` is the
replay time: an as-of in the past could never see anything.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

OUT = Path(__file__).resolve().parent / "datasets" / "seed"
START = datetime(2026, 11, 10, 9, 0, tzinfo=UTC)
ME = "Deniz Aydın"


def at(days: float) -> str:
    return (START + timedelta(days=days)).isoformat()


# (label, statement, subject, predicate, object, lang) - stable facts, single_hop
STABLE = [
    (
        "laptop",
        "Deniz Aydın uses a ThinkPad X1 Carbon laptop.",
        ME,
        "uses_laptop",
        "ThinkPad X1 Carbon",
        "en",
    ),
    ("os", "Deniz Aydın'ın ana işletim sistemi Fedora Linux.", ME, "uses_os", "Fedora Linux", "tr"),
    ("speaks_de", "Deniz Aydın speaks German.", ME, "speaks", "German", "en"),
    ("tea", "Deniz Aydın rize çayını sever.", ME, "likes", "rize çayı", "tr"),
    ("chess", "Deniz Aydın likes playing chess on weekends.", ME, "likes", "chess", "en"),
    ("cat", "Deniz Aydın'ın Pamuk adında bir kedisi var.", ME, "owns", "Pamuk", "tr"),
    ("bike", "Deniz Aydın owns a red Bianchi road bike.", ME, "owns", "Bianchi road bike", "en"),
    (
        "skill_ros",
        "Deniz Aydın is skilled in ROS 2 robotics software.",
        ME,
        "skilled_in",
        "ROS 2",
        "en",
    ),
    (
        "studies",
        "Deniz Aydın studies mechatronics at Kuzey Teknik Üniversitesi.",
        ME,
        "studies",
        "Kuzey Teknik Üniversitesi",
        "en",
    ),
    ("friend_mert", "Mert Kaya, Deniz Aydın'ın lise arkadaşı.", ME, "friend_of", "Mert Kaya", "tr"),
    (
        "coffee_pref",
        "Deniz Aydın prefers filter coffee without sugar.",
        ME,
        "prefers",
        "filter coffee",
        "en",
    ),
    ("bday", "Deniz Aydın was born on 14 March 2003.", ME, "born_on", "2003-03-14", "en"),
    ("allergy", "Deniz Aydın fıstığa alerjisi var.", ME, "related_to", "fıstık alerjisi", "tr"),
    ("editor", "Deniz Aydın uses Neovim as the main code editor.", ME, "uses", "Neovim", "en"),
    ("music", "Deniz Aydın en çok Barış Manço dinler.", ME, "likes", "Barış Manço", "tr"),
    ("gym", "Deniz Aydın goes to Kale Spor gym on Tuesdays.", ME, "visited", "Kale Spor", "en"),
]

SINGLE_HOP_Q = [
    ("laptop", "Which laptop does Deniz use?", "en"),
    ("os", "Deniz hangi işletim sistemini kullanıyor?", "tr"),
    ("speaks_de", "Which foreign language does Deniz speak?", "en"),
    ("tea", "Deniz hangi çayı sever?", "tr"),
    ("chess", "What does Deniz like doing on weekends?", "en"),
    ("cat", "Deniz'in kedisinin adı ne?", "tr"),
    ("bike", "What kind of bike does Deniz own?", "en"),
    ("skill_ros", "Which robotics software is Deniz skilled in?", "en"),
    ("studies", "Where does Deniz study mechatronics?", "en"),
    ("friend_mert", "Deniz'in lise arkadaşı kim?", "tr"),
    ("coffee_pref", "How does Deniz take coffee?", "en"),
    ("bday", "When was Deniz Aydın born?", "en"),
    ("allergy", "Deniz'in alerjisi var mı?", "tr"),
    ("editor", "Which code editor does Deniz use?", "en"),
    ("music", "Deniz en çok kimi dinler?", "tr"),
]

# multi_hop chains: (label, person, org, event-or-place), the fact to find is person-org
CHAINS = [
    ("mh1", "Ece Yıldız", "Kuzgun Robotik Takımı", "TEKNOFEST"),
    ("mh2", "Can Demir", "Atlas Roket Kulübü", "Spaceport Cup"),
    ("mh3", "Selin Arslan", "Mavi Satranç Kulübü", "Ankara Açık Turnuvası"),
    ("mh4", "Burak Şahin", "Dalga Yelken Takımı", "Bodrum Kupası"),
    ("mh5", "Zeynep Koç", "Kod Kulübü", "ICPC Bölge Finali"),
    ("mh6", "Emre Çelik", "Pist Atletizm Takımı", "İzmir Maratonu"),
    ("mh7", "Ayşe Polat", "Nota Korosu", "Ankara Koro Festivali"),
    ("mh8", "Kerem Öztürk", "Fener Münazara Kulübü", "Ulusal Münazara Ligi"),
    ("mh9", "Elif Aksoy", "Yeşil Enerji Topluluğu", "Solar Car Challenge"),
    ("mh10", "Ozan Kurt", "Kanat İHA Takımı", "SUAS Yarışması"),
    ("mh11", "Defne Erdem", "Kamera Film Kulübü", "Kısa Film Şenliği"),
    ("mh12", "Arda Güneş", "Taş Tırmanış Kulübü", "Boulder Kupası"),
    ("mh13", "Nil Yalçın", "Mor Tasarım Atölyesi", "Tasarım Haftası"),
    ("mh14", "Mert Kaya", "Gece Astronomi Kulübü", "Gök Gözlem Şenliği"),
    ("mh15", "İpek Uçar", "Dijital Sanat Kolektifi", "Ars Electronica"),
]

# changes of a functional fact: (label, subject, predicate, old object, new object, template)
CHANGES = [
    ("home", ME, "lives_in", "Ankara", "İstanbul", "{s} lives in {o}."),
    ("job", ME, "works_at", "Kuzgun Labs", "Atlas Dinamik", "{s} works at {o}."),
    (
        "title",
        ME,
        "job_title",
        "stajyer mühendis",
        "robotik mühendisi",
        "{s} çalışıyor, unvanı: {o}.",
    ),
    (
        "project",
        ME,
        "current_project",
        "dengeleyen robot",
        "otonom kargo aracı",
        "{s} şu an {o} projesinde.",
    ),
    ("ece_home", "Ece Yıldız", "lives_in", "Eskişehir", "Bursa", "{s} lives in {o}."),
    ("can_job", "Can Demir", "works_at", "Roketsan Test", "Göktürk Uzay", "{s} works at {o}."),
    ("selin_home", "Selin Arslan", "lives_in", "Konya", "Antalya", "{s} {o}'da yaşıyor."),
    ("burak_job", "Burak Şahin", "works_at", "Mavi Tersane", "Poyraz Marin", "{s} works at {o}."),
    (
        "zeynep_title",
        "Zeynep Koç",
        "job_title",
        "backend developer",
        "tech lead",
        "{s} works as a {o}.",
    ),
    ("emre_home", "Emre Çelik", "lives_in", "Trabzon", "İzmir", "{s} lives in {o}."),
    (
        "ayse_job",
        "Ayşe Polat",
        "works_at",
        "Nota Akademi",
        "Opera Vakfı",
        "{s}, {o} bünyesinde çalışıyor.",
    ),
    ("kerem_home", "Kerem Öztürk", "lives_in", "Kayseri", "Ankara", "{s} lives in {o}."),
    (
        "elif_project",
        "Elif Aksoy",
        "current_project",
        "güneş paneli testi",
        "batarya modülü",
        "{s} şu an {o} projesinde.",
    ),
    ("ozan_home", "Ozan Kurt", "lives_in", "Samsun", "Eskişehir", "{s} lives in {o}."),
    (
        "laptop_ozan",
        "Ozan Kurt",
        "uses_laptop",
        "Dell XPS 13",
        "MacBook Air",
        "{s} uses a {o} laptop.",
    ),
]
CHANGE_DAY = 30  # old value valid from day 1, new value from day CHANGE_DAY + i

KU_Q = {  # knowledge_update queries, current value
    "home": ("Where does Deniz live now?", "en"),
    "job": ("Deniz şu an nerede çalışıyor?", "tr"),
    "title": ("What is Deniz's job title?", "en"),
    "project": ("Deniz şu an hangi projede?", "tr"),
    "ece_home": ("Where does Ece Yıldız live?", "en"),
    "can_job": ("Can Demir nerede çalışıyor?", "tr"),
    "selin_home": ("Selin Arslan nerede yaşıyor?", "tr"),
    "burak_job": ("Where does Burak Şahin work?", "en"),
    "zeynep_title": ("What is Zeynep Koç's role?", "en"),
    "emre_home": ("Where does Emre Çelik live?", "en"),
    "ayse_job": ("Ayşe Polat nerede çalışıyor?", "tr"),
    "kerem_home": ("Where does Kerem Öztürk live?", "en"),
    "elif_project": ("Elif Aksoy hangi projede çalışıyor?", "tr"),
    "ozan_home": ("Where does Ozan Kurt live?", "en"),
    "laptop_ozan": ("Which laptop does Ozan Kurt use?", "en"),
}

ABSTAIN_Q = [
    ("What is Deniz's blood type?", "en"),
    ("Deniz'in ehliyet sınıfı ne?", "tr"),
    ("Which football team does Deniz support?", "en"),
    ("Deniz hangi bankayla çalışıyor?", "tr"),
    ("What is the name of Deniz's dentist?", "en"),
    ("Deniz'in en sevdiği film hangisi?", "tr"),
    ("Does Deniz own a car?", "en"),
    ("Deniz kaç yaşında evlendi?", "tr"),
    ("What is Deniz's shoe size?", "en"),
    ("Deniz hangi gazeteyi okur?", "tr"),
    ("Which airline does Deniz prefer?", "en"),
    ("Deniz'in kan şekeri değeri ne?", "tr"),
    ("What is Deniz's favourite pizza topping?", "en"),
    ("Deniz piyano çalabiliyor mu?", "tr"),
    ("Who is Deniz's landlord?", "en"),
]

CROSS_Q = [  # (label, query in the other language)
    ("laptop", "Deniz'in dizüstü bilgisayarı hangisi?", "tr"),
    ("speaks_de", "Deniz hangi yabancı dili konuşuyor?", "tr"),
    ("chess", "Deniz hafta sonları ne oynamayı sever?", "tr"),
    ("bike", "Deniz'in bisikleti ne marka?", "tr"),
    ("skill_ros", "Deniz hangi robotik yazılımında uzman?", "tr"),
    ("studies", "Deniz mekatronik okuduğu üniversite hangisi?", "tr"),
    ("coffee_pref", "Deniz kahvesini nasıl içer?", "tr"),
    ("editor", "Deniz hangi kod editörünü kullanıyor?", "tr"),
    ("gym", "Deniz salı günleri hangi spor salonuna gider?", "tr"),
    ("os", "Which operating system does Deniz run?", "en"),
    ("tea", "Which tea does Deniz like?", "en"),
    ("cat", "What is the name of Deniz's cat?", "en"),
    ("friend_mert", "Who is Deniz's high school friend?", "en"),
    ("allergy", "Is Deniz allergic to anything?", "en"),
    ("music", "Which musician does Deniz listen to most?", "en"),
]

ISOLATION = [  # (task A note, task B query) - parallel tasks
    ("Hotel booking code for the Bursa trip is in the blue folder.", "Plan the Bursa trip"),
    ("Annemin doğum günü sürprizi: pasta siparişi cumartesi.", "Doğum günü planı"),
    ("Draft email to Prof. Uçar about thesis scope.", "Thesis scope email"),
    ("Robot kolunun tork sensörü yeniden kalibre edilecek.", "Robot kolu bakımı"),
    ("Budget sheet: rent share is 6500 TL this month.", "Monthly budget"),
    ("Kuzgun takımı toplantısı perşembe 18:00.", "Takım toplantısı"),
    ("Gift idea for Ece: a soldering station.", "Gift for Ece"),
    ("Bisiklet servisine fren balatası sorulacak.", "Bisiklet servisi"),
    ("Interview prep: revise PID control and Kalman filters.", "Interview prep"),
    ("Kedi maması siparişi Pamuk için bitti.", "Pamuk alışverişi"),
    ("Conference talk outline: three slides on SLAM.", "Conference talk"),
    ("Ev sahibiyle kira artışı konuşulacak.", "Kira görüşmesi"),
    ("Chess club: bring the clock on Sunday.", "Chess Sunday"),
    ("Spor salonu üyeliği mart sonunda bitiyor.", "Spor üyeliği"),
    ("Visa appointment documents: passport and photos.", "Visa appointment"),
]


def learning(statement: str, subject: str, predicate: str, obj: str, day: float) -> dict:
    return {"statement": statement, "subject": subject, "predicate": predicate, "object": obj,
            "valid_from": at(day)}  # fmt: skip


def outcome(oid: str, day: float, summary: str, learnings: list[dict]) -> dict[str, Any]:
    return {"outcome_id": oid, "verified_by": "user", "occurred_at": at(day), "summary": summary,
            "learnings": learnings}  # fmt: skip


def build() -> tuple[list[dict], list[dict]]:
    timeline: list[dict] = []
    questions: list[dict] = []

    def ev(day: float, kind: str, data: dict, **extra: Any) -> None:
        timeline.append({"t": at(day), "type": kind, "data": data, **extra})

    # day 0: episodes as evidence (labels for completeness; recall returns memories)
    for i, (text, _lang) in enumerate(
        [("Deniz: yeni dönem başladı, ders programı çıktı.", "tr"),
         ("Deniz asked Axiom to track the club deadlines.", "en"),
         ("Deniz: Kuzgun takımında elektronikten sorumluyum.", "tr"),
         ("Calendar: TEKNOFEST application deadline next month.", "en")]
    ):  # fmt: skip
        ev(i * 0.01, "episode", {"occurred_at": at(i * 0.01), "source": "user", "actor": "user",
                                  "content": text, "metadata": {"eval_label": f"ep{i}"}})  # fmt: skip

    for i, (label, stmt, s, p, o, _lang) in enumerate(STABLE):
        day = 0.1 + i * 0.05
        ev(day, "outcome", outcome(f"stable-{label}", day, "", [learning(stmt, s, p, o, day)]),
           labels={"summary": None, "learnings": [label]})  # fmt: skip

    for i, (label, person, org, event) in enumerate(CHAINS):
        day = 1 + i * 0.1
        learns = [
            learning(f"{org} competes in {event}.", org, "competes_in", event, day),
            learning(f"{person} co-leads {org}.", person, "co_leads", org, day),
        ]
        ev(day, "outcome", outcome(f"chain-{label}", day, "", learns),
           labels={"summary": None, "learnings": [f"{label}_event", label]})  # fmt: skip

    for i, (label, s, p, old, _new, tpl) in enumerate(CHANGES):
        d_old = 1.5 + i * 0.05
        ev(d_old, "outcome",
           outcome(f"change-{label}-old", d_old, "", [learning(tpl.format(s=s, o=old), s, p, old, d_old)]),
           labels={"summary": None, "learnings": [f"{label}_old"]})  # fmt: skip
    for i, (label, s, p, _old, new, tpl) in enumerate(CHANGES):
        d_new = CHANGE_DAY + i
        ev(d_new, "outcome",
           outcome(f"change-{label}-new", d_new, "", [learning(tpl.format(s=s, o=new), s, p, new, d_new)]),
           labels={"summary": None, "learnings": [f"{label}_new"]})  # fmt: skip

    ev(46, "outcome",
       outcome("summary-move", 46, "Deniz İstanbul'a taşındı ve Atlas Dinamik'te işe başladı.", []),
       labels={"summary": "move_summary", "learnings": []})  # fmt: skip

    for i, (note_a, _) in enumerate(ISOLATION):
        day = 50 + i * 0.01
        ev(day, "working_set_open", {"task_id": f"iso-a-{i}", "goal": f"task A {i}"})
        ev(day, "working_set_open", {"task_id": f"iso-b-{i}", "goal": f"task B {i}"})
        ev(
            day,
            "working_set_add",
            {"inline_text": note_a},
            task_id=f"iso-a-{i}",
            label=f"iso_note_{i}",
        )

    def q(cat: str, qid: str, query: dict, inc: list[str], exc: list[str], lang: str) -> None:
        questions.append({"id": qid, "category": cat, "query": query,
                          "gold": {"must_include": inc, "must_exclude": exc}, "lang": lang})  # fmt: skip

    for i, (label, text, lang) in enumerate(SINGLE_HOP_Q):
        q("single_hop", f"sh{i + 1}", {"text": text, "k": 10}, [label], [], lang)
    for i, (label, _person, _org, event) in enumerate(CHAINS):
        text = (f"Who co-leads the team that competes in {event}?" if i % 2 == 0
                else f"{event} yarışmasına katılan takımı kim yönetiyor?")  # fmt: skip
        q(
            "multi_hop",
            f"mh{i + 1}",
            {"text": text, "k": 10},
            [label],
            [],
            "en" if i % 2 == 0 else "tr",
        )
    for i, (label, *_rest) in enumerate(CHANGES):
        between = at(CHANGE_DAY + i - 0.5)  # after the old value, before the change
        text, lang = KU_Q[label]
        q("temporal", f"tm{i + 1}", {"text": text, "k": 10, "as_of": between},
          [f"{label}_old"], [f"{label}_new"], lang)  # fmt: skip
    for i, (label, *_rest) in enumerate(CHANGES):
        text, lang = KU_Q[label]
        q("knowledge_update", f"ku{i + 1}", {"text": text, "k": 10},
          [f"{label}_new"], [f"{label}_old"], lang)  # fmt: skip
    for i, (text, lang) in enumerate(ABSTAIN_Q):
        q("abstention", f"ab{i + 1}", {"text": text, "k": 10}, [], [], lang)
    for i, (label, text, lang) in enumerate(CROSS_Q):
        q("cross_lingual", f"cl{i + 1}", {"text": text, "k": 10}, [label], [], lang)
    for i, (_, query_b) in enumerate(ISOLATION):
        q("task_isolation", f"ti{i + 1}", {"text": query_b, "k": 10, "task_id": f"iso-b-{i}"},
          [], [f"iso_note_{i}"], "tr" if i % 2 else "en")  # fmt: skip

    timeline.sort(key=lambda e: e["t"])
    return timeline, questions


def write(out: Path = OUT) -> None:
    timeline, questions = build()
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("timeline.jsonl", timeline), ("questions.jsonl", questions)):
        text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
        (out / name).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    write()
