"""Гонка за аудиторию (BR-1): три одновременных POST /api/events в одну аудиторию
на одно и то же время. Запуск: python -m scripts.race_rooms [base_url]"""

import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
TOMSK = timezone(timedelta(hours=7))


def main() -> None:
    with httpx.Client(base_url=BASE, timeout=10) as client:
        room = client.get("/api/rooms").json()[0]
        club_id = client.get("/api/clubs").json()[0]["id"]

        start = datetime.now(TOMSK) + timedelta(days=30)
        payload = {
            "title": "Гонка за аудиторию",
            "description": "Три мероприятия на одно время в одной аудитории",
            "club_id": club_id,
            "room_id": room["id"],
            "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(hours=2)).isoformat(),
            "capacity": 10,
        }

        def attempt(i: int):
            response = client.post("/api/events", json=payload)
            return response.status_code, response.json().get("detail")

        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(attempt, range(3)))

    for code, detail in results:
        print(f"{code}  {detail}")


if __name__ == "__main__":
    main()
